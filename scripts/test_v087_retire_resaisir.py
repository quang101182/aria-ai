"""
Test AUTONOME : flow "Retirer la clé + Re-saisir" sur un profile bugué.
Simule l'état author (cipher pré-v0.8.5 sans persist) puis test que
clearCloudKey + setCloudKey fresh = totalement fonctionnel + persistance OK.
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-retiretest"

TEST_PWD = 'testpwd-retire'
OLD_KEY = 'sk-ant-OLD-bugged'
NEW_KEY = 'sk-ant-NEW-fresh'


async def run_session(profile, callback):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel='msedge', viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys && window.__parentLock", timeout=20000)
        await asyncio.sleep(2.5)
        result = await callback(page)
        await ctx.close()
    await asyncio.sleep(1.5)
    return result


async def main():
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    # === S1 : Setup état "bugué" (cipher sans persist) ===
    print("S1 : setup état bugué (cipher + pwd_hash, pas de persist)")
    async def session1(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        return await page.evaluate(f"""async () => {{
          await window.__parentLock.setPassword('{TEST_PWD}');
          await window.__cloudKeys.setCloudKey('anthropic', '{OLD_KEY}', '{TEST_PWD}');
          // Simule pré-v0.8.5
          localStorage.removeItem('projeteduc.cloud.persist.anthropic');
          sessionStorage.removeItem('projeteduc.cloud.session.anthropic');
          return window.__cloudDebugState();
        }}""")
    s1 = await run_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2))
    print()

    # === S2 : Retirer la clé + Re-saisir ===
    print("S2 : clearCloudKey + setCloudKey fresh")
    async def session2(page):
        return await page.evaluate(f"""async () => {{
          window.__cloudKeys.clearCloudKey('anthropic');
          const stateAfterClear = window.__cloudDebugState();
          await window.__cloudKeys.setCloudKey('anthropic', '{NEW_KEY}', '{TEST_PWD}');
          const stateAfterSet = window.__cloudDebugState();
          return {{ after_clear: stateAfterClear, after_set: stateAfterSet, ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic') }};
        }}""")
    s2 = await run_session(TEST_PROFILE, session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    # === S3 : close-reopen verify persist conservé ===
    print("S3 : close-reopen verify")
    async def session3(page):
        await asyncio.sleep(3.0)
        return await page.evaluate("""() => ({
          debug: window.__cloudDebugState(),
          ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
          prompt_visible: !!document.getElementById('cmp-pwd'),
        })""")
    s3 = await run_session(TEST_PROFILE, session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    print()

    # === VERDICT ===
    ok = (s3['ls_persist'] == NEW_KEY
          and s3['debug']['active'] == 'anthropic'
          and not s3['prompt_visible'])
    print("VERDICT :")
    if ok:
        print("  ✅ Flow 'Retirer + Re-saisir' fonctionne parfaitement.")
        print("  Pour author : si auto-migration échoue, ce flow résout définitivement.")
    else:
        print("  ❌ Échec :")
        print(f"     persist : {s3['ls_persist']}")
        print(f"     active : {s3['debug']['active']}")
        print(f"     prompt : {s3['prompt_visible']}")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
