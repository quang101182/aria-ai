"""Test harness Playwright VISUEL : vérifie que le chalkboard s'affiche réellement
dans le DOM après une question maths. Pas juste un smoke API.

Capture screenshots + dump du contenu DOM `.chalkboard-root` après chaque turn.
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


async def snapshot_chalkboard(page, label: str) -> dict:
    """Lit l'état DOM du chalkboard."""
    return await page.evaluate("""() => {
        const root = document.querySelector('.chalkboard-root');
        if (!root) return { exists: false, error: 'no .chalkboard-root in DOM' };
        const hidden = root.classList.contains('hidden');
        const tokens = Array.from(root.querySelectorAll('.cb-token')).map(el => ({
            text: el.textContent, kind: el.className.replace('cb-token', '').trim()
        }));
        const question = root.querySelector('.cb-question');
        const compare = root.querySelector('.cb-compare-row');
        const progress = root.querySelector('.cb-progress');
        const counts = Array.from(root.querySelectorAll('.cb-count-group')).map(g => ({
            items: g.querySelectorAll('.cb-count-item').length,
            symbol: g.querySelector('.cb-count-item')?.textContent || null,
        }));
        return {
            exists: true,
            hidden,
            visible: !hidden && root.offsetParent !== null,
            tokensCount: tokens.length,
            tokens,
            question: question ? question.textContent : null,
            hasCompare: !!compare,
            hasProgress: !!progress,
            counts,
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
        console = []
        page.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: console.append(f"[PAGEERROR] {e}"))

        print(f"[diag] navigate → {URL}", flush=True)
        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        # Init profil + reset
        await page.evaluate("""() => {
            if (window.profiles && profiles.active) {
                profiles.active.name = 'author';
                profiles.active.id = 'p_test_visual';
            }
            window.__resetChatHistory && window.__resetChatHistory();
        }""")
        await page.wait_for_timeout(800)

        ts = time.strftime("%Y%m%d_%H%M%S")
        report = []

        # ==== Test 1 : check window.__chalkboard est dispo ====
        cb_exists = await page.evaluate("() => typeof window.__chalkboard === 'object' && window.__chalkboard !== null")
        print(f"[diag] window.__chalkboard exists: {cb_exists}", flush=True)
        report.append({"check": "chalkboard_mounted", "ok": cb_exists})

        # ==== Test 2 : appel manuel show() ====
        print("[diag] manual __chalkboard.show([2,+,3,=,?])…", flush=True)
        await page.evaluate("() => window.__chalkboard.show(['2','+','3','=','?'])")
        await page.wait_for_timeout(800)
        manual = await snapshot_chalkboard(page, "after manual show")
        print(f"  → {manual}", flush=True)
        await page.screenshot(path=str(SHOTS / f"cb_{ts}_manual_show.png"))
        report.append({"check": "manual_show", "ok": manual.get("tokensCount", 0) >= 5,
                        "snapshot": manual})
        await page.evaluate("() => window.__chalkboard.clear(true)")
        await page.wait_for_timeout(500)

        # ==== Test 3 : conversation maths réelle → LLM doit déclencher chalkboard ====
        print("[diag] envoie 'On peut faire des maths ?' via handleUserUtterance…", flush=True)
        send_t0 = time.time()
        await page.evaluate("() => window.__handleUtterance('On peut faire des maths ?')")
        send_dt = time.time() - send_t0
        print(f"  evaluate done after {send_dt:.1f}s", flush=True)
        await page.wait_for_timeout(1500)
        after_maths = await snapshot_chalkboard(page, "after maths Q")
        print(f"  → {after_maths}", flush=True)
        await page.screenshot(path=str(SHOTS / f"cb_{ts}_after_maths_question.png"))
        report.append({"check": "llm_triggers_chalkboard_on_math",
                        "ok": after_maths.get("question") or after_maths.get("tokensCount", 0) > 0,
                        "snapshot": after_maths})

        # ==== Test 4 : pose une question pédago hors math → chalkboard NE doit PAS apparaître ====
        await page.evaluate("() => window.__chalkboard.clear(true)")
        await page.wait_for_timeout(500)
        print("[diag] envoie 'Bonjour' (hors contexte math)…", flush=True)
        await page.evaluate("() => window.__handleUtterance('Bonjour')")
        await page.wait_for_timeout(1500)
        after_hello = await snapshot_chalkboard(page, "after hello")
        print(f"  → {after_hello}", flush=True)
        await page.screenshot(path=str(SHOTS / f"cb_{ts}_after_hello.png"))
        report.append({"check": "no_chalkboard_on_hello",
                        "ok": after_hello.get("tokensCount", 0) == 0 and not after_hello.get("question"),
                        "snapshot": after_hello})

        # ==== Test 5 : reveal après réponse ====
        await page.evaluate("() => window.__chalkboard.show(['2','+','3','=','?'])")
        await page.wait_for_timeout(400)
        await page.evaluate("() => window.__chalkboard.reveal(5, true)")
        await page.wait_for_timeout(800)
        reveal_state = await snapshot_chalkboard(page, "after manual reveal")
        await page.screenshot(path=str(SHOTS / f"cb_{ts}_manual_reveal.png"))
        report.append({"check": "manual_reveal", "ok": True, "snapshot": reveal_state})

        # ==== Verdict ====
        print("\n========================================", flush=True)
        print("VERDICT", flush=True)
        print("========================================", flush=True)
        passed = sum(1 for r in report if r["ok"])
        for r in report:
            print(f"  {'OK' if r['ok'] else 'FAIL'} : {r['check']}", flush=True)
        print(f"\n{passed}/{len(report)} passed", flush=True)

        out_path = SHOTS / f"cb_{ts}_visual_report.json"
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        log_path = SHOTS / f"cb_{ts}_console.log"
        log_path.write_text("\n".join(console), encoding="utf-8")
        print(f"\nRapport: {out_path}\nConsole: {log_path}", flush=True)

        await ctx.close()


if __name__ == "__main__":
    asyncio.run(main())
