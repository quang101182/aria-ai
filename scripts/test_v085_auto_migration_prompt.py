"""
Test v0.8.5 — auto-prompt migration cloud key au boot avec user-data-dir author réel.

Reproduit le scénario : clé chiffrée pré-v0.8.5 + pwd_hash défini → prompt mdp apparaît auto.
"""
from __future__ import annotations
import asyncio, json, sys, time, subprocess, os
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
QUANG_PROFILE = ROOT / ".local" / "browser-profile"
DEBUG_PORT = 9225
SHOT = ROOT / "tests" / "screenshots" / "v085_migration"
SHOT.mkdir(parents=True, exist_ok=True)

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_edge():
    for p in EDGE_PATHS:
        if os.path.exists(p): return p
    return None


async def main():
    edge = find_edge()
    if not edge: print("Edge introuvable"); return 1
    print(f"[migrate-test] Edge : {edge}")
    print(f"[migrate-test] user-data-dir : {QUANG_PROFILE}")

    args = [
        edge,
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--user-data-dir={QUANG_PROFILE}",
        f"--app={URL}?nocache={int(time.time()*1000)}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[migrate-test] Edge spawned PID {proc.pid}")

    # Attendre boot + 2.5s timeout migrate + render
    await asyncio.sleep(8.0)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            print(f"[migrate-test] url : {page.url}")

            # Capture screenshot
            await page.screenshot(path=str(SHOT / "01_boot_with_prompt.png"))

            # Inspecter si le prompt est visible
            state = await page.evaluate("""() => {
              const promptInput = document.getElementById('cmp-pwd');
              const promptVisible = promptInput && getComputedStyle(promptInput).display !== 'none';
              return {
                promptVisible: !!promptVisible,
                promptText: promptInput ? (document.querySelector('div[style*="z-index:715"]')?.innerText || '').slice(0, 300) : null,
                kid_pill_text: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
                has_anthropic_cipher: !!localStorage.getItem('projeteduc.cloud.anthropic'),
                has_anthropic_persist: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
                pwd_hash_set: !!localStorage.getItem('projeteduc.parent.pwd_hash'),
                poc_ver: window.__POC_VERSION,
              };
            }""")

            print()
            print("=== ETAT après boot ===")
            print(json.dumps(state, indent=2, ensure_ascii=False))
            print()

            if state['promptVisible']:
                print("✅ Prompt migration affiché automatiquement")
                print(f"   POC : v{state['poc_ver']}")
                print(f"   Texte (extrait) : {state['promptText'][:200]}")
                # Simuler dismiss avec "Plus tard"
                await page.click('#cmp-cancel')
                await asyncio.sleep(0.5)
                cleared = await page.evaluate("() => !!document.getElementById('cmp-pwd')")
                print(f"   Dismiss 'Plus tard' → prompt disparu : {not cleared}")
            else:
                print("❌ Prompt PAS affiché — diag :")
                print(f"   cipher present : {state['has_anthropic_cipher']}")
                print(f"   persist present : {state['has_anthropic_persist']}")
                print(f"   pwd_hash set : {state['pwd_hash_set']}")
                print(f"   POC ver : {state['poc_ver']}")
                if not state['has_anthropic_cipher']:
                    print("   → pas de clé chiffrée → migration pas nécessaire")
                elif state['has_anthropic_persist']:
                    print("   → déjà migré (persist présent)")
                elif not state['pwd_hash_set']:
                    print("   → pas de mdp parent → migration impossible")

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
