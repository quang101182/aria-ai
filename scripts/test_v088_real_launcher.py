"""
Reproduit EXACTEMENT le scénario author en lançant Edge avec ses flags réels
du launch-projeteduc.ps1 + remote-debug pour attacher.

But : voir ce qui se passe vraiment sur son user-data-dir avec ses flags.
"""
from __future__ import annotations
import asyncio, json, sys, time, subprocess, os
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE = ROOT / ".local" / "browser-profile-debugnow"  # Backup de son user-data-dir
DEBUG_PORT = 9230
SHOT = ROOT / "tests" / "screenshots" / "v088_real_launcher"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

console_logs = []


async def boot_with_quang_flags():
    """Boot Edge avec les flags EXACTS de launch-projeteduc.ps1 + remote-debug."""
    args = [
        EDGE,
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--app={URL}",
        f"--user-data-dir={PROFILE}",
        # PAS --start-fullscreen pour pouvoir screenshot
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(5.0)
    return proc


def kill_edge(proc):
    """Kill graceful avec attente longue pour laisser LevelDB flush."""
    try:
        proc.terminate()  # SIGTERM-equiv
        # Wait LONG pour laisser Edge committer LevelDB
        for _ in range(20):  # 10s max
            if proc.poll() is not None:
                break
            time.sleep(0.5)
        if proc.poll() is None:
            print(f"  [kill] Edge still alive after 10s terminate, force kill")
            proc.kill()
        time.sleep(2.0)  # extra wait après kill pour LevelDB write-ahead-log final
    except Exception: pass


async def main():
    proc = None
    try:
        # === SESSION 1 : voir l'état actuel + log tout ===
        print("=" * 70)
        print("SESSION 1 : Boot Edge avec flags QUANG → diag complet")
        proc = await boot_with_quang_flags()
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
            page.on("pageerror", lambda exc: console_logs.append(f"[ERR] {exc}"))

            await asyncio.sleep(6.0)  # wait migration prompt
            await page.screenshot(path=str(SHOT / "S1_boot_quang_real.png"), full_page=False)

            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              sw_state: navigator.serviceWorker?.controller?.state,
              cloud_keys_methods: window.__cloudKeys ? Object.keys(window.__cloudKeys).sort() : [],
              has_listLegacy: typeof window.__cloudKeys?.listLegacyEncryptedProviders === 'function',
              cipher_present: !!localStorage.getItem('projeteduc.cloud.anthropic'),
              cipher_raw_preview: (localStorage.getItem('projeteduc.cloud.anthropic') || '').slice(0, 80),
              persist_present: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
              persist_raw_preview: (localStorage.getItem('projeteduc.cloud.persist.anthropic') || '').slice(0, 40),
              session_present: !!sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
              active: window.__cloudKeys?.getActiveProvider(),
              prompt_visible: !!document.getElementById('cmp-overlay'),
              kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
            })""")

            print(json.dumps(state, indent=2, ensure_ascii=False))
            print()
            print("=== Console logs filtres migrate/cloud ===")
            for l in console_logs:
                if 'migrate' in l.lower() or 'cloud' in l.lower():
                    print(f"  {l}")
            print()

            await browser.close()
    finally:
        if proc: kill_edge(proc)

    # === SESSION 2 : simuler clear+setCloudKey via JS direct (comme le bouton Enregistrer) ===
    print("=" * 70)
    print("SESSION 2 : clear legacy + setCloudKey nouvelle clé")
    proc = await boot_with_quang_flags()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(3.0)

            FAKE_KEY = 'sk-ant-test-v088-real-launcher'
            await page.evaluate(f"""async () => {{
              window.__cloudKeys.clearCloudKey('anthropic');
              const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}');
              window.__test_result = r;
            }}""")
            await asyncio.sleep(0.8)

            after_set = await page.evaluate("""() => ({
              setCloudKey_result: window.__test_result,
              persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
              cipher_legacy_still: !!localStorage.getItem('projeteduc.cloud.anthropic'),
              session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
              active: window.__cloudKeys.getActiveProvider(),
            })""")
            print(json.dumps(after_set, indent=2, ensure_ascii=False))

            # Wait que LevelDB flush
            await asyncio.sleep(2.0)
            await browser.close()
    finally:
        if proc: kill_edge(proc)

    # === SESSION 3 : ferme Edge complètement + relance → CHECK persist conservé ===
    print("=" * 70)
    print("SESSION 3 : RELANCE Edge → persist toujours là ?")
    await asyncio.sleep(3.0)  # wait full close + LevelDB flush
    proc = await boot_with_quang_flags()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(5.0)  # wait migration timer
            await page.screenshot(path=str(SHOT / "S3_relance.png"), full_page=False)

            after_reopen = await page.evaluate("""() => ({
              persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
              cipher_legacy_still: !!localStorage.getItem('projeteduc.cloud.anthropic'),
              session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
              active: window.__cloudKeys?.getActiveProvider(),
              prompt_visible: !!document.getElementById('cmp-overlay'),
              kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
            })""")
            print(json.dumps(after_reopen, indent=2, ensure_ascii=False))
            print()
            print("=" * 70)
            print("VERDICT :")
            if after_reopen['persist']:
                print(f"  ✅ persist conservé : {after_reopen['persist'][:40]}")
                if after_reopen['active'] == 'anthropic':
                    print("  ✅ active=anthropic auto au boot")
                if not after_reopen['prompt_visible']:
                    print("  ✅ pas de prompt = OK")
                if 'magique' in (after_reopen['kid_pill'] or '').lower():
                    print("  ✅ pill = Mode magique")
            else:
                print("  ❌ persist EFFACÉ après relance Edge !")
                print(f"     active={after_reopen['active']}")
                print(f"     prompt={after_reopen['prompt_visible']}")
                print(f"     pill={after_reopen['kid_pill']}")
                if after_reopen['cipher_legacy_still']:
                    print(f"     cipher_legacy_still=TRUE → setCloudKey n'a PAS nettoyé l'ancien blob")

            await browser.close()
    finally:
        if proc: kill_edge(proc)

    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
