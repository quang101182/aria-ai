"""
Test AUTONOME — reproduit le FLOW EXACT de author :
1. Session 1 : setup mdp + setCloudKey + DELETE persist (simule pré-v0.8.5)
2. Close Edge complet
3. Session 2 : prompt migration apparaît + saisir mdp via DOM + click Réactiver
4. Close Edge complet
5. Session 3 : verify persist intact + active=anthropic + no prompt

Channel='msedge' pour reproduire l'environnement author exact.
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-bugtest-v086-full"
SHOT = ROOT / "tests" / "screenshots" / "v086_repro_full"
SHOT.mkdir(parents=True, exist_ok=True)

TEST_PWD = 'testpwd789'
FAKE_KEY = 'sk-ant-FAKE-reproflow-DO-NOT-USE'


async def run_session(profile, callback, channel='msedge'):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel=channel,
            viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(2.5)
        result = await callback(page)
        await ctx.close()
    await asyncio.sleep(1.5)
    return result


async def main():
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    # === SESSION 1 ===
    print("=" * 60)
    print("SESSION 1 : setup mdp + setCloudKey + DELETE persist")
    async def session1(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        await page.wait_for_function("() => window.__parentLock", timeout=10000)
        await page.evaluate(f"""async () => {{
          await window.__parentLock.setPassword('{TEST_PWD}');
          await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{TEST_PWD}');
          // Delete persist pour simuler clé pré-v0.8.5
          localStorage.removeItem('projeteduc.cloud.persist.anthropic');
          sessionStorage.removeItem('projeteduc.cloud.session.anthropic');
        }}""")
        await asyncio.sleep(0.5)
        return await page.evaluate("() => window.__cloudDebugState()")
    s1 = await run_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2))
    print()

    # === SESSION 2 : prompt + saisir mdp ===
    print("=" * 60)
    print("SESSION 2 : reopen → prompt migration → saisir mdp via DOM → Réactiver")
    async def session2(page):
        # Wait for migration prompt (timer 2.5s)
        await asyncio.sleep(4.0)
        await page.screenshot(path=str(SHOT / "S2_01_prompt.png"))
        prompt = await page.evaluate("() => !!document.getElementById('cmp-pwd')")
        if not prompt:
            return {'error': 'prompt did not appear after 4s'}

        # Saisir mdp + click Réactiver
        await page.fill('#cmp-pwd', TEST_PWD)
        await asyncio.sleep(0.3)
        await page.click('#cmp-ok')
        await asyncio.sleep(2.0)
        await page.screenshot(path=str(SHOT / "S2_02_after_react.png"))
        return await page.evaluate("""() => ({
          prompt_still: !!document.getElementById('cmp-pwd'),
          ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ls_cipher: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
        })""")
    s2 = await run_session(TEST_PROFILE, session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    # === SESSION 3 : verify persist conservé ===
    print("=" * 60)
    print("SESSION 3 : re-reopen → check persist + active=anthropic + no prompt")
    async def session3(page):
        await asyncio.sleep(4.0)
        await page.screenshot(path=str(SHOT / "S3_after_reopen.png"))
        return await page.evaluate("""() => ({
          prompt_visible: !!document.getElementById('cmp-pwd'),
          ls_persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ls_cipher: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s3 = await run_session(TEST_PROFILE, session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    print()

    # === VERDICT ===
    print("=" * 60)
    print("VERDICT :")
    if s3['ls_persist'] == FAKE_KEY:
        print("  ✅ persist conservé après close-reopen final")
    else:
        print(f"  ❌ persist absent/changé : {repr(s3['ls_persist'])}")
        print("     C'EST LE BUG.")
    if s3['debug']['active'] == 'anthropic':
        print("  ✅ active=anthropic")
    else:
        print(f"  ❌ active={s3['debug']['active']}")
    if not s3['prompt_visible']:
        print("  ✅ pas de prompt migration (= cloud auto-actif)")
    else:
        print("  ❌ prompt apparait quand même après migration")
    if 'magique' in (s3.get('kid_pill') or '').lower():
        print(f"  ✅ pill HUD : {s3['kid_pill']}")
    else:
        print(f"  ❌ pill HUD : {s3.get('kid_pill')}")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if s3['ls_persist'] == FAKE_KEY else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
