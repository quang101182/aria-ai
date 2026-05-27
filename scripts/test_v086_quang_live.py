"""
Test v0.8.6 LIVE avec user-data-dir author :
1. Lance Edge avec son profile
2. Attend 8s (SW activate + migration timer 5s)
3. Capture console logs + screenshot
4. Vérifie le prompt visible
5. Liste les logs [migrate] pour identifier où ça bloque
"""
from __future__ import annotations
import asyncio, json, sys, time, subprocess, os
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE = ROOT / ".local" / "browser-profile"
DEBUG_PORT = 9227
SHOT = ROOT / "tests" / "screenshots" / "v086_quang_live"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

console_logs = []


async def main():
    args = [EDGE, f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={PROFILE}", f"--app={URL}?nocache={int(time.time()*1000)}",
            "--no-first-run", "--no-default-browser-check"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[live] Edge PID {proc.pid}")
    await asyncio.sleep(3.0)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]

            # Capture les console.log AVANT que le timer 2.5/5s expire
            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
            page.on("pageerror", lambda exc: console_logs.append(f"[ERR] {exc}"))

            print("[live] attendre 7s pour timers migrate 2.5s + 5s…")
            await asyncio.sleep(7.0)
            await page.screenshot(path=str(SHOT / "01_after_7s.png"))

            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              prompt_visible: !!document.getElementById('cmp-pwd'),
              cloud_methods: window.__cloudKeys ? Object.keys(window.__cloudKeys) : [],
              has_migrate_api: typeof window.__migrateCloudKey === 'function',
              has_debug_api: typeof window.__cloudDebugState === 'function',
              debug: window.__cloudDebugState ? window.__cloudDebugState() : null,
            })""")
            print()
            print("=== ÉTAT après 7s ===")
            print(json.dumps(state, indent=2, ensure_ascii=False))
            print()

            print("=== LOGS CONSOLE filtrés [migrate] ===")
            migrate_logs = [l for l in console_logs if 'migrate' in l.lower()]
            for l in migrate_logs:
                print(f"  {l}")
            if not migrate_logs:
                print("  (AUCUN log [migrate] — la fonction n'est jamais appelée OU JS bloqué)")
            print()
            print("=== TOUS LES LOGS CONSOLE (max 30) ===")
            for l in console_logs[:30]:
                print(f"  {l}")
            print()

            # Vérifier les pageerrors
            errors = [l for l in console_logs if l.startswith('[ERR]')]
            print(f"=== ERREURS JS : {len(errors)} ===")
            for e in errors:
                print(f"  {e}")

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
