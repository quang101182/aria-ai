"""
Harness CDP autonome pour EduProjet POC.
Lance Chromium via Playwright, navigue vers http://127.0.0.1:9100/src/index.html,
attend que l'avatar charge, screenshot, capture les logs console et l'état JS.

Usage :
    python scripts/poc_dev.py screenshot       # 1 screenshot après load complet
    python scripts/poc_dev.py speak            # déclenche speakAudio() + screenshot avant/après
    python scripts/poc_dev.py diag             # dump complet : logs + state + screenshots série

Isolation :
- venv dédié .venv/ eduprojet
- user-data-dir Playwright chromium séparé (.playwright_data/)
- aucun port partagé avec Jarvis/Halo/Cadence
"""
import asyncio
import json
import sys
import time
from pathlib import Path

# Forcer UTF-8 stdout/stderr (Windows cp1252 par defaut)
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
URL = URL_BASE  # overridé via CLI
SCREENSHOTS_DIR = ROOT / "tests" / "screenshots"
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
USER_DATA = ROOT / ".playwright_data"
USER_DATA.mkdir(exist_ok=True)


async def boot_and_capture(action: str = "screenshot"):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            headless=False,  # headed pour voir le rendu WebGL ; headless=new aussi possible
            viewport={"width": 1280, "height": 800},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        console_logs: list[str] = []
        page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda exc: console_logs.append(f"[PAGEERROR] {exc}"))

        print(f"[harness] navigate → {URL}")
        try:
            await page.goto(URL, wait_until="domcontentloaded", timeout=15000)
        except Exception as e:
            print(f"[harness] goto error: {e}")
            await ctx.close()
            return

        # Attendre que l'avatar charge (max 30s)
        print("[harness] wait for __POC_STATUS.avatarLoaded …")
        try:
            await page.wait_for_function(
                "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
                timeout=30000,
            )
            print("[harness] avatar loaded OK")
        except Exception as e:
            print(f"[harness] avatar load TIMEOUT or error: {e}")

        # Attendre que l'audio soit prêt (max 10s)
        try:
            await page.wait_for_function(
                "() => window.__POC_STATUS && window.__POC_STATUS.audioReady === true",
                timeout=10000,
            )
            print("[harness] audio ready OK")
        except Exception as e:
            print(f"[harness] audio ready TIMEOUT: {e}")

        ts = time.strftime("%Y%m%d_%H%M%S")

        # Screenshot avant éventuel speak
        before_path = SCREENSHOTS_DIR / f"poc_{ts}_before.png"
        await page.screenshot(path=str(before_path), full_page=False)
        print(f"[harness] screenshot before → {before_path}")

        # Dump status
        status = await page.evaluate("() => window.__POC_STATUS")
        print(f"[harness] __POC_STATUS = {json.dumps(status, indent=2, ensure_ascii=False)}")

        if action == "speak":
            print("[harness] triggering __POC_SPEAK()")
            await page.evaluate("() => window.__POC_SPEAK()")
            await page.wait_for_timeout(2500)
            mid_path = SCREENSHOTS_DIR / f"poc_{ts}_speak_mid.png"
            await page.screenshot(path=str(mid_path), full_page=False)
            print(f"[harness] screenshot mid speak → {mid_path}")
            await page.wait_for_timeout(4000)
            after_path = SCREENSHOTS_DIR / f"poc_{ts}_speak_end.png"
            await page.screenshot(path=str(after_path), full_page=False)
            print(f"[harness] screenshot after → {after_path}")

        elif action == "diag":
            for i, t in enumerate([500, 1500, 3000, 5000]):
                await page.wait_for_timeout(t - (sum([500, 1500, 3000, 5000][:i]) if i else 0))
                p_ = SCREENSHOTS_DIR / f"poc_{ts}_serie_{i}.png"
                await page.screenshot(path=str(p_))
                print(f"[harness] serie {i} → {p_}")

        # Logs console
        log_path = SCREENSHOTS_DIR / f"poc_{ts}_console.log"
        log_path.write_text("\n".join(console_logs), encoding="utf-8")
        print(f"[harness] console logs ({len(console_logs)} lignes) → {log_path}")
        print("--- DERNIERS LOGS ---")
        for l in console_logs[-40:]:
            print(" ", l)

        await ctx.close()


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "screenshot"
    if len(sys.argv) > 2:
        URL = URL_BASE + "?avatar=" + sys.argv[2]
        print(f"[harness] avatar override → {sys.argv[2]}")
    asyncio.run(boot_and_capture(action))
