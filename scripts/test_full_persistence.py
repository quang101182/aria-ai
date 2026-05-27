"""Audit complet persistance de TOUS les choix user."""
import asyncio, sys, json
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"

# Liste des localStorage keys pertinents
EXPECTED_KEYS = [
    "projeteduc.profiles",
    "projeteduc.profiles.active",
    "projeteduc.volume.tts",
    "projeteduc.a11yMode",       # dyslexie/TSA
    "projeteduc.uiMode",          # kid/dev
    "projeteduc.parentLock.hash", # mdp parent
    "projeteduc.permissions",     # permissions enfant
    "projeteduc.micConfig",       # hold/toggle
    "projeteduc.onboarding.done",
    "projeteduc.locale",
]

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data_full"),
            headless=False, viewport={"width": 1400, "height": 900},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.evaluate("""async () => {
            localStorage.clear(); sessionStorage.clear();
            if (window.caches) for (const k of await caches.keys()) await caches.delete(k);
            if ('serviceWorker' in navigator) {
                for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
            }
        }""")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        await page.wait_for_timeout(800)

        # SET phase — manipulate every option
        print("\n[PHASE 1] SET all options…", flush=True)
        await page.evaluate("""() => {
            // Volume TTS
            localStorage.setItem('projeteduc.volume.tts', '0.7');
            // a11y dyslexie
            const m = window.__settings || window.settings;
            if (m?.setA11yMode) m.setA11yMode('dyslexia');
            // UI mode kid
            if (m?.setUIMode) m.setUIMode('kid');
            // Profile budget + screen time + dob
            const pm = window.__profiles;
            if (pm) {
                if (!pm.active) pm.create({ name: 'TestKid', dob: '2015-03-20' });
                pm.update(pm.activeId, {
                    cloudBudget: { amount_usd: 5, period: 'month', on_exceeded: 'fallback_local' },
                    screenTimeLimit: 30,
                    voiceSpeeds: { brunette: 1.2 },
                    volumeDefault: 0.8,
                });
            }
            // Parent lock - simulate set
            if (window.__parentLock?.setPassword) {
                window.__parentLock.setPassword('test123');
            }
            // Permissions
            if (window.__permissions?.set) {
                window.__permissions.set('change-avatar', false);
                window.__permissions.set('create-profile', false);
            }
        }""")
        await page.wait_for_timeout(1500)

        ls_before = await page.evaluate("""() => {
            const out = {};
            for (let i = 0; i < localStorage.length; i++) {
                const k = localStorage.key(i);
                out[k] = localStorage.getItem(k).slice(0, 200);
            }
            return out;
        }""")
        print(f"[before reload] localStorage keys: {list(ls_before.keys())}", flush=True)

        # Reload
        print("\n[PHASE 2] RELOAD…", flush=True)
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_function(
            "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
            timeout=30000,
        )
        await page.wait_for_timeout(1200)

        # VERIFY phase — check every option re-hydrated
        results = await page.evaluate("""() => {
            const out = {};
            // Volume
            out.volume_ls = localStorage.getItem('projeteduc.volume.tts');
            out.volume_slider = document.getElementById('vol-slider')?.value;
            out.volume_kid = document.getElementById('kid-volume-slider')?.value;
            // a11y
            out.a11y_body_class = document.body.classList.contains('ui-dyslexia');
            out.a11y_ls = localStorage.getItem('projeteduc.a11yMode');
            // UI mode kid
            out.uimode_body = document.body.classList.contains('ui-kid');
            out.uimode_ls = localStorage.getItem('projeteduc.uiMode');
            // Profile budget
            out.profile = window.__profiles?.active;
            // Parent lock hash exists
            const lsKeys = Object.keys(localStorage);
            out.parent_lock_set = lsKeys.some(k => k.includes('parentLock') || k.includes('parent_lock'));
            // Permissions
            out.permission_change_avatar = window.__permissions?.can?.('change-avatar');
            out.permission_create_profile = window.__permissions?.can?.('create-profile');
            return out;
        }""")
        print("\n[after reload] state:", flush=True)
        for k, v in results.items():
            print(f"  {k}: {v}", flush=True)

        # Verdicts
        print("\n=== VERDICTS ===", flush=True)
        checks = {
            "volume_persisted": results.get("volume_ls") == "0.7" and results.get("volume_slider") in ("70", 70),
            "a11y_dyslexia_persisted": results.get("a11y_body_class") == True,
            "uimode_kid_persisted": results.get("uimode_body") == True,
            "budget_persisted": (results.get("profile") or {}).get("cloudBudget", {}).get("amount_usd") == 5,
            "screen_time_persisted": (results.get("profile") or {}).get("screenTimeLimit") == 30,
            "voice_speed_persisted": (results.get("profile") or {}).get("voiceSpeeds", {}).get("brunette") == 1.2,
            "parent_lock_persisted": results.get("parent_lock_set") == True,
            "perm_change_avatar_denied": results.get("permission_change_avatar") == False,
        }
        for k, ok in checks.items():
            print(f"  {'OK  ' if ok else 'FAIL'} {k}", flush=True)

        await ctx.close()

asyncio.run(main())
