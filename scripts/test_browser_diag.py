"""Diag minimal : nav + send 1 message + poll history toutes les 2s + dump console errors."""
import asyncio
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


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data"),
            headless=False, viewport={"width": 1280, "height": 800},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        console: list[str] = []
        page.on("console", lambda msg: console.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda exc: console.append(f"[PAGEERROR] {exc}"))

        print(f"[diag] navigate → {URL}", flush=True)
        await page.goto(URL, wait_until="domcontentloaded", timeout=15000)
        print("[diag] wait avatar…", flush=True)
        try:
            await page.wait_for_function(
                "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
                timeout=30000,
            )
            print("[diag] avatar OK", flush=True)
        except Exception as e:
            print(f"[diag] avatar timeout: {e}", flush=True)

        await page.wait_for_timeout(1500)

        # Fire-and-forget the utterance — do NOT await its promise (we'll poll history)
        print("[diag] firing __handleUtterance (fire-and-forget)…", flush=True)
        await page.evaluate("""() => {
            window.__resetChatHistory && window.__resetChatHistory();
            // Lance sans await — la Promise tourne en arrière-plan
            window.__diagPromise = window.__handleUtterance("Bonjour");
            window.__diagPromise.then(
                () => { window.__diagDone = 'OK'; },
                (e) => { window.__diagDone = 'ERR:' + (e && e.message); }
            );
        }""")

        for i in range(45):  # 90s max polling
            await page.wait_for_timeout(2000)
            state = await page.evaluate("""() => ({
                histLen: window.__getChatHistory ? window.__getChatHistory().length : -1,
                done: window.__diagDone || null,
                lastMsg: (() => {
                    const h = window.__getChatHistory ? window.__getChatHistory() : [];
                    const last = h.length ? h[h.length-1] : null;
                    return last ? `${last.role}:${(last.content||'').slice(0,80)}` : null;
                })(),
                fetchActive: typeof window.__diagPromise === 'object',
            })""")
            print(f"[diag t={2*(i+1)}s] hist={state['histLen']} done={state['done']!r} last={state['lastMsg']!r}", flush=True)
            if state['done']:
                break

        print("\n--- CONSOLE LOGS (derniers 30) ---", flush=True)
        for l in console[-30:]:
            print(" ", l, flush=True)
        log_path = ROOT / "tests" / "screenshots" / f"diag_{time.strftime('%Y%m%d_%H%M%S')}_console.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("\n".join(console), encoding="utf-8")
        print(f"[diag] full log → {log_path}", flush=True)
        await ctx.close()


if __name__ == "__main__":
    asyncio.run(main())
