"""Test : kid-llm-pill affiche le bon état AU BOOT, sans attendre le 1er chat."""
import asyncio, sys
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data_pill"),
            headless=False, viewport={"width": 1400, "height": 900},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        # Force kid mode + simulate active cloud key
        await page.evaluate("""async () => {
            // Clear everything
            localStorage.clear(); sessionStorage.clear();
            if (window.caches) for (const k of await caches.keys()) await caches.delete(k);
            if ('serviceWorker' in navigator) {
                for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
            }
            // Simulate cloud key active (sessionStorage cache must have it)
            sessionStorage.setItem('projeteduc.cloud.session.anthropic', 'sk-ant-fake-test-key-12345');
            localStorage.setItem('projeteduc.uiMode', 'kid');
        }""")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        await page.wait_for_timeout(2000)  # Let init run

        result = await page.evaluate("""() => {
            const k = document.getElementById('kid-llm-pill');
            const h = document.getElementById('llm-mode-pill');
            return {
                kid_visible: k ? getComputedStyle(k).display !== 'none' : false,
                kid_text: k?.querySelector('.klp-text')?.textContent,
                kid_icon: k?.querySelector('.klp-icon')?.textContent,
                kid_has_cloud_class: k?.classList.contains('cloud'),
                hud_text: h?.textContent,
                body_classes: document.body.className,
            };
        }""")
        print("\n=== TEST 1 — Cloud key active + mode kid ===", flush=True)
        for k, v in result.items(): print(f"  {k}: {v}", flush=True)
        ok1 = result['kid_text'] == 'Mode magique' and result['kid_icon'] == '✨' and result['kid_has_cloud_class']
        print(f"  VERDICT: {'OK — pill montre Mode magique au boot' if ok1 else 'FAIL — pill incorrect'}", flush=True)

        # Test 2 : Clear cloud key → should switch back to Normal
        print("\n=== TEST 2 — Clear cloud key dynamically ===", flush=True)
        await page.evaluate("""() => {
            sessionStorage.removeItem('projeteduc.cloud.session.anthropic');
            // Dispatch the hint event so pill refreshes
            window.dispatchEvent(new CustomEvent('llm-mode-hint', { detail: { mode: 'local' } }));
        }""")
        await page.wait_for_timeout(800)
        result2 = await page.evaluate("""() => {
            const k = document.getElementById('kid-llm-pill');
            return {
                kid_text: k?.querySelector('.klp-text')?.textContent,
                kid_icon: k?.querySelector('.klp-icon')?.textContent,
                kid_has_cloud_class: k?.classList.contains('cloud'),
            };
        }""")
        for k, v in result2.items(): print(f"  {k}: {v}", flush=True)
        ok2 = result2['kid_text'] == 'Normal' and result2['kid_icon'] == '🌿' and not result2['kid_has_cloud_class']
        print(f"  VERDICT: {'OK — pill bascule sur Normal' if ok2 else 'FAIL'}", flush=True)

        # Test 3 : Re-add cloud key, verify pill flips back
        print("\n=== TEST 3 — Re-active cloud ===", flush=True)
        await page.evaluate("""() => {
            sessionStorage.setItem('projeteduc.cloud.session.anthropic', 'sk-ant-test-2');
            window.dispatchEvent(new CustomEvent('llm-mode-hint', { detail: { mode: 'cloud:anthropic' } }));
        }""")
        await page.wait_for_timeout(800)
        result3 = await page.evaluate("""() => {
            const k = document.getElementById('kid-llm-pill');
            return {
                kid_text: k?.querySelector('.klp-text')?.textContent,
                kid_icon: k?.querySelector('.klp-icon')?.textContent,
            };
        }""")
        for k, v in result3.items(): print(f"  {k}: {v}", flush=True)
        ok3 = result3['kid_text'] == 'Mode magique' and result3['kid_icon'] == '✨'
        print(f"  VERDICT: {'OK — pill re-bascule sur Mode magique' if ok3 else 'FAIL'}", flush=True)

        print(f"\n=== GLOBAL: {'ALL PASS' if ok1 and ok2 and ok3 else 'SOME FAIL'} ===", flush=True)

        await page.wait_for_timeout(2000)
        await ctx.close()

asyncio.run(main())
