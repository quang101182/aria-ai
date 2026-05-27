"""
Test AUTONOME close-reopen avec launch_persistent_context (plus stable que CDP attach).
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-bugtest-v086b"

TEST_PWD = 'testpwd456'
FAKE_KEY = 'sk-ant-FAKE-bugtest-v086b'


async def run_in_session(profile, callback):
    """Lance un nouveau contexte Edge persistent sur le user-data-dir, run callback, close.
       channel='msedge' = utilise Edge réel (pas Chromium par défaut) → reproduit le user."""
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel='msedge',
            viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(2.5)
        result = await callback(page)
        await ctx.close()  # Close complet = écriture localStorage flushée
    # Wait que les locks user-data-dir soient libérés
    await asyncio.sleep(1.5)
    return result


async def main():
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("SESSION 1 : setup mdp + setCloudKey + verify persist")
    async def session1(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        await page.wait_for_function("() => window.__parentLock", timeout=10000)
        await page.evaluate(f"""async () => {{
          await window.__parentLock.setPassword('{TEST_PWD}');
        }}""")
        await asyncio.sleep(0.4)
        await page.evaluate(f"""async () => {{
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{TEST_PWD}');
          window.__test_setCloudKey_result = r;
        }}""")
        await asyncio.sleep(0.4)
        return await page.evaluate("""() => ({
          setCloudKey_result: window.__test_setCloudKey_result,
          ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ls_cipher_present: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
        })""")
    s1 = await run_in_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    print()

    print("=" * 60)
    print("SESSION 2 (close + reopen) : check persist conservé")
    async def session2(page):
        return await page.evaluate("""() => ({
          ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ls_cipher_present: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
          prompt_visible: !!document.getElementById('cmp-pwd'),
        })""")
    s2 = await run_in_session(TEST_PROFILE, session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    print("=" * 60)
    print("VERDICT :")
    if s2['ls_persist'] == FAKE_KEY:
        print("  ✅ persist conservé après close-reopen")
    else:
        print(f"  ❌ persist absent ou modifié : {repr(s2['ls_persist'])}")
        print("     C'EST LE BUG !")
    if s2['ss_session'] == FAKE_KEY:
        print("  ✅ session restorée par restorePersistedKeys")
    else:
        print(f"  ❌ session vide ou diff : {repr(s2['ss_session'])}")
    if s2['debug']['active'] == 'anthropic':
        print("  ✅ active=anthropic")
    else:
        print(f"  ❌ active={s2['debug']['active']}")
    if s2['prompt_visible']:
        print("  ❌ prompt migration apparait quand même")
    else:
        print("  ✅ pas de prompt migration")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
