"""Test rapide des animations via harness CDP : screenshot pour chaque état visuel."""
import asyncio
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
OUT = ROOT / "tests" / "screenshots" / "anims"
OUT.mkdir(parents=True, exist_ok=True)
USER_DATA = ROOT / ".playwright_data"


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA),
            headless=False,
            viewport={"width": 1280, "height": 800},
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=20000,
        )
        ts = time.strftime("%Y%m%d_%H%M%S")

        anims = [
            ("idle", None, 500),
            ("thinking", "window.__bus.emit('avatar.thinking.start', {duration: 5000})", 800),
            ("searching", "window.__bus.emit('avatar.searching.start')", 700),
            ("amazed", "window.__bus.emit('avatar.amazed', {duration: 1500})", 600),
            ("confused", "window.__bus.emit('avatar.confused')", 600),
            ("celebrating", "window.__bus.emit('avatar.celebrating')", 800),
        ]

        for name, code, wait_ms in anims:
            print(f"[anim] testing {name}")
            if code:
                await page.evaluate(code)
            await page.wait_for_timeout(wait_ms)
            path = OUT / f"anim_{ts}_{name}.png"
            await page.screenshot(path=str(path))
            print(f"  → {path.name}")
            # Cleanup pour next iter
            await page.evaluate("""
                window.__bus.emit('avatar.thinking.stop');
                window.__bus.emit('avatar.searching.stop');
            """)
            await page.wait_for_timeout(300)

        print(f"\n[anim] all done in {OUT}")
        await ctx.close()


if __name__ == "__main__":
    asyncio.run(main())
