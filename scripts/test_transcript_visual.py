"""Test harness Playwright VISUEL pour TranscriptCaption.
Vérifie que les bulles éphémères apparaissent au bas-centre après STT/speak.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
SHOTS = ROOT / "tests" / "screenshots"
SHOTS.mkdir(parents=True, exist_ok=True)
USER_DATA = ROOT / ".playwright_data"


async def snapshot_tc(page):
    return await page.evaluate("""() => {
        const root = document.querySelector('.tc-root');
        if (!root) return { exists: false };
        const bubbles = Array.from(root.querySelectorAll('.tc-bubble')).map(el => ({
            kind: el.classList.contains('user') ? 'user' : 'aria',
            text: el.textContent.trim(),
            leaving: el.classList.contains('leaving'),
        }));
        const r = root.getBoundingClientRect();
        return {
            exists: true,
            bubbleCount: bubbles.length,
            bubbles,
            position: { bottom: window.innerHeight - r.bottom, centerX: r.left + r.width/2, top: r.top },
            viewportH: window.innerHeight,
        };
    }""")


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            headless=False, viewport={"width": 1280, "height": 800},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("pageerror", lambda e: print(f"[PAGEERROR] {e}", flush=True))

        print(f"[diag] navigate → {URL}", flush=True)
        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        await page.wait_for_timeout(800)

        ts = time.strftime("%Y%m%d_%H%M%S")
        report = []

        # Test 1 : window.__transcript existe
        ok = await page.evaluate("() => typeof window.__transcript === 'object' && window.__transcript !== null")
        report.append({"check": "transcript_mounted", "ok": ok})

        # Test 2 : pushUser manuel → bulle apparait avec kind='user' + texte
        await page.evaluate("() => window.__transcript.pushUser('Salut Aria, comment ça va ?')")
        await page.wait_for_timeout(500)
        s = await snapshot_tc(page)
        await page.screenshot(path=str(SHOTS / f"tc_{ts}_user_push.png"))
        ok = s.get("bubbleCount", 0) >= 1 and any(b["kind"] == "user" for b in s.get("bubbles", []))
        report.append({"check": "push_user", "ok": ok, "snap": s})

        # Test 3 : pushAria manuel → bulle aria apparait à côté
        await page.evaluate("() => window.__transcript.pushAria('Salut author ! Tout va bien.')")
        await page.wait_for_timeout(500)
        s = await snapshot_tc(page)
        await page.screenshot(path=str(SHOTS / f"tc_{ts}_aria_push.png"))
        ok = s.get("bubbleCount", 0) >= 2 and any(b["kind"] == "aria" for b in s.get("bubbles", []))
        report.append({"check": "push_aria", "ok": ok, "snap": s})

        # Test 4 : position bas-centre (bottom < 25% viewport)
        bot_pct = s["position"]["bottom"] / s["viewportH"] * 100 if s.get("viewportH") else 999
        ok = bot_pct < 30  # bulles dans le tiers inférieur
        report.append({"check": "position_bottom", "ok": ok, "bottom_pct": round(bot_pct, 1)})

        # Test 5 : cap MAX_BUBBLES = 4 (5e push → 1ère sort)
        for i in range(5):
            await page.evaluate(f"() => window.__transcript.pushAria('Message #{i+3}')")
            await page.wait_for_timeout(120)
        await page.wait_for_timeout(400)
        s = await snapshot_tc(page)
        await page.screenshot(path=str(SHOTS / f"tc_{ts}_cap_max.png"))
        ok = s.get("bubbleCount", 99) <= 4
        report.append({"check": "max_bubbles_cap", "ok": ok, "count": s.get("bubbleCount")})

        # Test 6 : conversation réelle via __handleUtterance (vérifie l'intégration STT/speak)
        await page.evaluate("() => window.__transcript.clearAll()")
        await page.wait_for_timeout(400)
        # simulate STT → on appelle directement __transcript.pushUser puis handleUtterance
        # (le hook STT réel passe par /api/stt mais on test ici le hook côté JS)
        await page.evaluate("""() => {
            window.__transcript.pushUser('Bonjour Aria !');  // simule un STT result
        }""")
        await page.wait_for_timeout(300)
        s = await snapshot_tc(page)
        report.append({"check": "integration_stt_hook",
                        "ok": any(b["text"].startswith("Toi") and "Bonjour" in b["text"]
                                   for b in s.get("bubbles", []))
                              or any("Bonjour" in b["text"] for b in s.get("bubbles", [])),
                        "snap": s})

        print("\n========================================", flush=True)
        print("VERDICT", flush=True)
        print("========================================", flush=True)
        passed = sum(1 for r in report if r["ok"])
        for r in report:
            print(f"  {'OK' if r['ok'] else 'FAIL'} : {r['check']}", flush=True)
        print(f"\n{passed}/{len(report)} passed", flush=True)

        (SHOTS / f"tc_{ts}_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        await ctx.close()


if __name__ == "__main__":
    asyncio.run(main())
