"""Debug — capture le drawer ouvert + dump les classes/CSS du tab actif."""
import asyncio, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOT = ROOT / "tests" / "screenshots" / "debug_drawer_tab.png"

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_debug"), headless=True,
            viewport={'width':1280,'height':900})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}&skip_onboarding=1",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n", timeout=15000)
        await asyncio.sleep(3)
        await page.click("#settings-toggle", timeout=2000)
        await asyncio.sleep(0.5)

        info = await page.evaluate("""() => {
          const tab = document.querySelector('.sd-tab.active');
          if (!tab) return null;
          const cs = window.getComputedStyle(tab);
          return {
            text: tab.textContent,
            innerHTML: tab.innerHTML,
            classList: Array.from(tab.classList),
            outerHTML: tab.outerHTML.slice(0, 300),
            cs: {
              color: cs.color, background: cs.backgroundColor, padding: cs.padding,
              width: cs.width, fontSize: cs.fontSize, borderRadius: cs.borderRadius,
              display: cs.display, visibility: cs.visibility,
            },
            childrenCount: tab.children.length,
            children: Array.from(tab.children).map(c => c.outerHTML.slice(0, 200)),
          };
        }""")
        import json
        print(json.dumps(info, indent=2, ensure_ascii=False))

        await page.screenshot(path=str(SHOT))
        print(f"Screenshot: {SHOT}")
        await ctx.close()

asyncio.run(main())
