"""Test persistance config user (budget + autres choix drawer)."""
import asyncio, sys, json
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data_persist"),
            headless=False, viewport={"width": 1400, "height": 900},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.evaluate("""async () => {
            // Clear all storage for clean test
            localStorage.clear(); sessionStorage.clear();
            if (window.caches) for (const k of await caches.keys()) await caches.delete(k);
            if ('serviceWorker' in navigator) {
                const regs = await navigator.serviceWorker.getRegistrations();
                for (const r of regs) await r.unregister();
            }
        }""")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )

        # Get/create profile
        active = await page.evaluate("""() => {
            const m = window.__profiles;
            if (!m.active) {
                m.create({ name: 'TestKid', dob: '2015-01-01' });
            }
            return m.active;
        }""")
        print("[before] active profile:", json.dumps(active, indent=2, ensure_ascii=False), flush=True)

        # Set a budget via update API
        await page.evaluate("""() => {
            const m = window.__profiles;
            m.update(m.activeId, { cloudBudget: { amount_usd: 5.0, period: 'month', on_exceeded: 'fallback_local' } });
        }""")
        after_set = await page.evaluate("() => window.__profiles.active.cloudBudget")
        print("[after_set] cloudBudget:", after_set, flush=True)

        # Read localStorage to confirm persistence
        ls_raw = await page.evaluate("() => localStorage.getItem('projeteduc.profiles')")
        print("[localStorage] projeteduc.profiles:", ls_raw[:300] if ls_raw else "NULL", flush=True)

        # Reload page
        print("[RELOAD]", flush=True)
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        after_reload = await page.evaluate("() => window.__profiles?.active?.cloudBudget")
        print("[after_reload] cloudBudget:", after_reload, flush=True)
        ok_budget = after_reload and after_reload.get('amount_usd') == 5.0
        print(f"\n  BUDGET_PERSIST: {'OK' if ok_budget else 'FAIL'}", flush=True)

        # Test budget UI shows it after reload
        # Open drawer + verify "💰 Limite : $5" in budget-status
        await page.evaluate("() => document.getElementById('settings-toggle')?.click()")
        await page.wait_for_timeout(1000)
        budget_ui = await page.evaluate("() => document.getElementById('sd-budget-status')?.textContent")
        print("[budget UI after reload]:", budget_ui, flush=True)
        ok_ui = budget_ui and '5' in budget_ui
        print(f"  BUDGET_UI_REHYDRATE: {'OK' if ok_ui else 'FAIL'}", flush=True)

        await page.wait_for_timeout(1500)
        await ctx.close()

asyncio.run(main())
