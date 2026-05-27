"""
Test AUTONOME réaliste : close Edge complet puis relance.
Simule le vrai scénario author qui ferme la fenêtre via X et relance le raccourci.
"""
from __future__ import annotations
import asyncio, json, sys, time, subprocess, os, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-bugtest-v086"
DEBUG_PORT = 9229
SHOT = ROOT / "tests" / "screenshots" / "v086_close_reopen"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

TEST_PWD = 'testpwd456'
FAKE_KEY = 'sk-ant-FAKE-bugtest-v086'


def boot_edge(profile):
    args = [EDGE, f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={profile}", f"--app={URL}?nocache={int(time.time()*1000)}",
            "--no-first-run", "--no-default-browser-check"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proc


def kill_edge(proc):
    try:
        proc.terminate()
        time.sleep(0.5)
        if proc.poll() is None: proc.kill()
    except Exception: pass


async def run_session(profile, callback, screenshot_name=None):
    """Boot Edge, attache CDP, execute callback, ferme Edge proprement."""
    proc = boot_edge(profile)
    # Long wait pour cold start Edge sur user-data-dir fresh
    await asyncio.sleep(6.0)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0] if ctx.pages else None
            if not page:
                print("❌ aucune page après boot")
                return None
            await asyncio.sleep(3.0)  # extra wait for app load
            await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
            await asyncio.sleep(2.0)
            result = await callback(page)
            if screenshot_name:
                await page.screenshot(path=str(SHOT / screenshot_name))
            await browser.close()
        return result
    finally:
        kill_edge(proc)
        # Wait que Edge libère le user-data-dir (lock file)
        await asyncio.sleep(2.0)


async def main():
    # Cleanup profile test si existant
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("SESSION 1 : setup mdp + setCloudKey")
    async def session1(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        # Wait for parent_lock
        await page.wait_for_function("() => window.__parentLock", timeout=10000)
        await page.evaluate(f"""async () => {{
          await window.__parentLock.setPassword('{TEST_PWD}');
        }}""")
        await asyncio.sleep(0.5)
        await page.evaluate(f"""async () => {{
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{TEST_PWD}');
          return r;
        }}""")
        await asyncio.sleep(0.5)
        return await page.evaluate("""() => ({
          ls_keys: Object.keys(localStorage).filter(k => k.includes('cloud') || k.includes('parent')).sort(),
          debug: window.__cloudDebugState(),
        })""")
    s1 = await run_session(TEST_PROFILE, session1, "S1_after_setup.png")
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    print()

    if not s1['debug']['anthropic']['persist']:
        print("❌ persist absent après setCloudKey")
    if not s1['debug']['anthropic']['cipher']:
        print("❌ cipher absent après setCloudKey")
    if s1['debug']['active'] != 'anthropic':
        print(f"❌ active != anthropic : {s1['debug']['active']}")

    print("=" * 60)
    print("SESSION 2 : close puis relance Edge → vérifie persist conservé")
    async def session2(page):
        return await page.evaluate("""() => ({
          ls_keys: Object.keys(localStorage).filter(k => k.includes('cloud') || k.includes('parent')).sort(),
          ss_keys: Object.keys(sessionStorage).filter(k => k.includes('cloud')).sort(),
          debug: window.__cloudDebugState(),
          prompt_visible: !!document.getElementById('cmp-pwd'),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s2 = await run_session(TEST_PROFILE, session2, "S2_after_reopen.png")
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    print("=" * 60)
    print("VERDICT SESSION 2 (= scénario author) :")
    if s2['debug']['anthropic']['persist']:
        print("  ✅ persist conservé entre close-reopen")
        if s2['debug']['anthropic']['session']:
            print("  ✅ session restorée auto par restorePersistedKeys")
        else:
            print("  ❌ session vide → restorePersistedKeys NE TOURNE PAS")
        if s2['debug']['active'] == 'anthropic':
            print("  ✅ active=anthropic → cloud actif sans intervention")
        else:
            print(f"  ❌ active={s2['debug']['active']}")
        if s2['prompt_visible']:
            print("  ❌ MAIS prompt visible quand même → bug check migration")
    else:
        print("  ❌ persist EFFACÉ entre les sessions !")
        print("     C'est exactement le bug author.")
        print("     Causes possibles :")
        print("     - localStorage.setItem silencieusement bloqué")
        print("     - Edge --app vide localStorage à la fermeture")
        print("     - Quelque chose efface persist au boot")

    # Cleanup
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if s2['debug']['anthropic']['persist'] else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
