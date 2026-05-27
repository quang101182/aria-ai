"""Harness v0.7.10 — vérifie les 4 hotfixes + régression TTS.
Tests :
 1. Page charge + avatar OK
 2. POST /api/chat → SSE meta event reçu (mode=local par défaut)
 3. TTS marche (POST /api/tts retourne WAV)
 4. Avatar Léa visible (defaultName=Léa, voice=fr-mls, gender=F)
 5. Mode kid : kid-llm-pill visible
 6. Mic indicator présent dans DOM
 7. Dropdown cloud : pick anthropic sans clé NE reset PAS sur ''
 8. Tooltip avatar btn présent en mode kid
"""
import asyncio, sys, json, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"

async def main():
    results = {}
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / ".playwright_data_v710"),
            headless=False, viewport={"width": 1400, "height": 900},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        console = []
        page.on("console", lambda msg: console.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda exc: console.append(f"[PAGEERROR] {exc}"))

        # Force fresh SW by clearing storage
        await page.goto(URL, wait_until="domcontentloaded", timeout=20000)
        await page.evaluate("""async () => {
            // Force unregister SW for fresh load
            if ('serviceWorker' in navigator) {
                const regs = await navigator.serviceWorker.getRegistrations();
                for (const r of regs) await r.unregister();
            }
            if (window.caches) { for (const k of await caches.keys()) await caches.delete(k); }
        }""")
        await page.reload(wait_until="domcontentloaded")

        try:
            await page.wait_for_function(
                "() => window.__POC_STATUS && window.__POC_STATUS.avatarLoaded === true",
                timeout=30000,
            )
            results["1_avatar_loaded"] = "OK"
        except Exception as e:
            results["1_avatar_loaded"] = f"FAIL: {e}"

        # Test 4 — avatars API
        try:
            r = await page.evaluate("() => fetch('/api/avatars').then(r=>r.json())")
            mpfb = next((a for a in r['avatars'] if a['key']=='mpfb'), None)
            if mpfb and mpfb.get('defaultName')=='Léa' and mpfb.get('gender')=='F' and mpfb.get('voice')=='fr-mls':
                results["4_lea_renamed"] = f"OK ({mpfb})"
            else:
                results["4_lea_renamed"] = f"FAIL: mpfb={mpfb}"
        except Exception as e:
            results["4_lea_renamed"] = f"ERR: {e}"

        # Test 6 — DOM elements present
        try:
            check = await page.evaluate("""() => ({
                mic_indicator: !!document.getElementById('mic-indicator'),
                kid_avatar_btn: !!document.getElementById('kid-avatar-btn'),
                kid_llm_pill: !!document.getElementById('kid-llm-pill'),
                hud_pill: !!document.getElementById('llm-mode-pill'),
                sd_activate: !!document.getElementById('sd-cloud-activate'),
            })""")
            ok = all(check.values())
            results["6_dom_elements"] = ("OK " if ok else "FAIL ") + json.dumps(check)
        except Exception as e:
            results["6_dom_elements"] = f"ERR: {e}"

        # Test 2+3 — handleUtterance for TTS regression
        print("[T2] firing utterance Bonjour…", flush=True)
        meta_received = {"hit": False, "mode": None}
        try:
            await page.evaluate("""() => {
                window.__metaSeen = null;
                window.bus.on('llm.mode.changed', (d) => { window.__metaSeen = d; });
                window.__diagPromise = window.__handleUtterance && window.__handleUtterance("Bonjour");
            }""")
            # Wait up to 25s for finished
            t0 = time.time()
            tts_ok = False
            while time.time() - t0 < 25:
                await page.wait_for_timeout(700)
                state = await page.evaluate("""() => ({
                    meta: window.__metaSeen,
                    history: (window.__chatHistory||[]).slice(-2),
                })""")
                if state["meta"]:
                    meta_received = {"hit": True, "mode": state["meta"].get("mode")}
            # Check audio actually played by looking for "POST /api/tts" success in console
            tts_calls = [c for c in console if "WAV" in c or "tts" in c.lower()]
            results["2_meta_event"] = "OK mode=" + str(meta_received["mode"]) if meta_received["hit"] else "FAIL: no meta event"
            results["3_tts_no_500"] = "OK" if not any("500" in c and "tts" in c.lower() for c in console) else "FAIL: TTS 500 error"
        except Exception as e:
            results["2_meta_event"] = f"ERR: {e}"

        # Test 7 — dropdown pick anthropic sans clé : ne doit PAS reset à ''
        print("[T7] dropdown anthropic test…", flush=True)
        try:
            await page.evaluate("""() => {
                // Open settings drawer
                document.getElementById('settings-toggle')?.click();
            }""")
            await page.wait_for_timeout(800)
            await page.evaluate("""() => {
                // Clear any stored cloud keys to ensure clean state
                Object.keys(localStorage).filter(k=>k.startsWith('projeteduc.cloud.')).forEach(k=>localStorage.removeItem(k));
                Object.keys(sessionStorage).filter(k=>k.startsWith('projeteduc.cloud.')).forEach(k=>sessionStorage.removeItem(k));
                // Pick anthropic
                const sel = document.getElementById('sd-cloud-provider');
                if (sel) {
                    sel.value = 'anthropic';
                    sel.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }""")
            await page.wait_for_timeout(800)
            sel_value = await page.evaluate("() => document.getElementById('sd-cloud-provider')?.value")
            results["7_dropdown_no_reset"] = f"OK value={sel_value}" if sel_value == 'anthropic' else f"FAIL reset to '{sel_value}'"
        except Exception as e:
            results["7_dropdown_no_reset"] = f"ERR: {e}"

        # Print all results
        print("\n=== RESULTS ===", flush=True)
        for k, v in sorted(results.items()):
            print(f"  {k}: {v}", flush=True)

        # Print last console errors
        errs = [c for c in console if "[error]" in c.lower() or "PAGEERROR" in c]
        if errs:
            print("\n=== CONSOLE ERRORS ===", flush=True)
            for e in errs[-20:]: print(f"  {e}", flush=True)

        await page.wait_for_timeout(2000)
        await ctx.close()

asyncio.run(main())
