"""
Test AUTONOME reproduction bug author : mdp redemandé après migration.

Stratégie :
1. Lance Edge sur le BACKUP de son user-data-dir (.local/browser-profile-debug-*)
2. Inspect état actuel (post sa migration "✅ persist forcé")
3. Vérifie si persist est là ou pas
4. Si pas là → setItem échoue silencieusement
5. Si là → bug dans restorePersistedKeys ou check migration

Aucune action user requise. 100% autonome.
"""
from __future__ import annotations
import asyncio, json, sys, time, subprocess, os, glob
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
# Cherche le backup le plus récent
DEBUG_PROFILES = sorted(glob.glob(str(ROOT / ".local" / "browser-profile-debug-*")))
PROFILE = Path(DEBUG_PROFILES[-1]) if DEBUG_PROFILES else None
DEBUG_PORT = 9228
SHOT = ROOT / "tests" / "screenshots" / "v086_bug_repro"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

console_logs = []


async def main():
    if not PROFILE or not PROFILE.exists():
        print(f"❌ Backup user-data-dir introuvable. Cherché : {DEBUG_PROFILES}")
        return 1
    print(f"[repro] backup : {PROFILE}")
    print(f"[repro] state actuel attendu : cipher OUI + persist ?")

    args = [EDGE, f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={PROFILE}", f"--app={URL}?nocache={int(time.time()*1000)}",
            "--no-first-run", "--no-default-browser-check"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[repro] Edge PID {proc.pid}")
    await asyncio.sleep(3.0)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
            page.on("pageerror", lambda exc: console_logs.append(f"[ERR] {exc}"))

            await asyncio.sleep(7.0)  # wait migration timer + render
            await page.screenshot(path=str(SHOT / "01_after_boot.png"))

            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              debug: window.__cloudDebugState ? window.__cloudDebugState() : null,
              prompt_visible: !!document.getElementById('cmp-pwd'),
              kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
              // Dump localStorage cloud keys raw
              ls_keys: Object.keys(localStorage).filter(k => k.includes('cloud') || k.includes('parent')).sort(),
              ss_keys: Object.keys(sessionStorage).filter(k => k.includes('cloud')).sort(),
            })""")

            print()
            print("=" * 60)
            print(f"VERSION : v{state['version']}")
            print(f"Prompt visible : {state['prompt_visible']}")
            print(f"Kid pill : {state['kid_pill']}")
            print()
            print("=== State debug ===")
            print(json.dumps(state['debug'], indent=2, ensure_ascii=False))
            print()
            print("=== LocalStorage keys (cloud/parent) ===")
            for k in state['ls_keys']:
                print(f"  {k}")
            print()
            print("=== SessionStorage keys (cloud) ===")
            for k in state['ss_keys']:
                print(f"  {k}")
            print()
            print("=== Console logs (migrate filtered) ===")
            for l in console_logs:
                if 'migrate' in l.lower() or 'cloud' in l.lower():
                    print(f"  {l}")
            print("=" * 60)

            # Analyse
            d = state['debug']
            print()
            print("ANALYSE :")
            if d['anthropic']['persist']:
                print("  ✅ persist EST présent → la migration setItem a réussi.")
                if state['prompt_visible']:
                    print("  ❌ MAIS prompt visible quand même → BUG dans check migration")
                if not d['anthropic']['session']:
                    print("  ❌ MAIS session vide → restorePersistedKeys ne tourne pas au boot")
                if d['active'] != 'anthropic':
                    print("  ❌ MAIS active=null → bug getActiveProvider")
            else:
                print("  ❌ persist ABSENT → la migration setItem échoue silencieusement")
                print("     ou alors quelque chose efface entre les sessions")
            print()

            await browser.close()
    finally:
        try:
            proc.terminate()
            await asyncio.sleep(0.5)
            if proc.poll() is None: proc.kill()
        except Exception: pass

    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
