"""
Test FLOW EXACT QUANG sur son user-data-dir backup :
1. Écrase pwd_hash + setCloudKey avec MES données test
2. Delete persist (simule pré-v0.8.5)
3. Close + reopen
4. Prompt apparait → mdp test saisi → click Réactiver
5. Close + reopen
6. Verify persist intact

Si ÉCHOUE = bug spécifique au code migration prompt.
Si PASS = bug spécifique à l'env author (LevelDB corrupt, autre process, etc.)
"""
from __future__ import annotations
import asyncio, json, sys, time, glob, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
ORIGINAL_PROFILE = ROOT / ".local" / "browser-profile"
TEST_PROFILE = ROOT / ".local" / "browser-profile-quangrepro"
SHOT = ROOT / "tests" / "screenshots" / "v086_repro_quang"
SHOT.mkdir(parents=True, exist_ok=True)

TEST_PWD = 'testpwd-quangrepro'
FAKE_KEY = 'sk-ant-FAKE-quangrepro'


async def run_session(profile, callback, capture_logs=False):
    logs = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel='msedge', viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        if capture_logs:
            page.on('console', lambda msg: logs.append(f'[{msg.type}] {msg.text}'))
            page.on('pageerror', lambda exc: logs.append(f'[ERR] {exc}'))
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(2.5)
        result = await callback(page)
        if capture_logs: result['__console_logs'] = logs
        await ctx.close()
    await asyncio.sleep(1.5)
    return result


async def main():
    # Fresh copy depuis user-data-dir author réel
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    print(f"[setup] copy {ORIGINAL_PROFILE} → {TEST_PROFILE}")
    shutil.copytree(ORIGINAL_PROFILE, TEST_PROFILE, ignore=shutil.ignore_patterns('lockfile', 'SingletonLock', 'SingletonCookie', 'SingletonSocket'))
    print("[setup] copy done")

    # === SESSION 1 : reset pwd + setCloudKey test + delete persist ===
    print("=" * 60)
    print("SESSION 1 : reset pwd_hash + setCloudKey test + delete persist")
    async def session1(page):
        # Reset state
        await page.evaluate(f"""async () => {{
          window.__parentLock.removePassword();
          await window.__parentLock.setPassword('{TEST_PWD}');
          window.__cloudKeys.clearCloudKey('anthropic');
          await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{TEST_PWD}');
          // Simule pré-v0.8.5
          localStorage.removeItem('projeteduc.cloud.persist.anthropic');
          sessionStorage.removeItem('projeteduc.cloud.session.anthropic');
        }}""")
        await asyncio.sleep(0.5)
        return await page.evaluate("() => window.__cloudDebugState()")
    s1 = await run_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2))
    print()

    # === SESSION 2 : reopen → prompt → mdp → Réactiver ===
    print("=" * 60)
    print("SESSION 2 : reopen → prompt migration → mdp → Réactiver")
    async def session2(page):
        await asyncio.sleep(4.0)  # wait migration timer
        await page.screenshot(path=str(SHOT / "S2_01_prompt.png"))
        before_submit = await page.evaluate("""() => ({
          prompt_visible: !!document.getElementById('cmp-pwd'),
          persist_before: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
        })""")
        if not before_submit['prompt_visible']:
            return {'error': 'no prompt', **before_submit}

        # Saisir mdp + Réactiver
        await page.fill('#cmp-pwd', TEST_PWD)
        await asyncio.sleep(0.3)
        await page.click('#cmp-ok')
        await asyncio.sleep(2.5)
        await page.screenshot(path=str(SHOT / "S2_02_after_react.png"))
        return await page.evaluate("""() => ({
          prompt_still: !!document.getElementById('cmp-pwd'),
          persist_after: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
        })""")
    s2 = await run_session(TEST_PROFILE, session2, capture_logs=True)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    print()

    # === SESSION 3 : close-reopen check ===
    print("=" * 60)
    print("SESSION 3 : close-reopen → check persist intact")
    async def session3(page):
        await asyncio.sleep(4.0)
        await page.screenshot(path=str(SHOT / "S3_final.png"))
        return await page.evaluate("""() => ({
          prompt_visible: !!document.getElementById('cmp-pwd'),
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          ss_session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          debug: window.__cloudDebugState(),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
    s3 = await run_session(TEST_PROFILE, session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    print()

    # === VERDICT ===
    print("=" * 60)
    print("VERDICT FINAL :")
    print(f"  S2 persist après submit : {s2.get('persist_after')}")
    print(f"  S3 persist après close-reopen : {s3.get('persist')}")
    if s2.get('persist_after') == FAKE_KEY and s3.get('persist') == FAKE_KEY:
        print("  ✅ Flow OK même sur son user-data-dir")
        print("  → Le bug author vient d'un autre facteur (peut-être process Edge concurrent?)")
    elif s2.get('persist_after') == FAKE_KEY and s3.get('persist') != FAKE_KEY:
        print("  ❌ persist écrasé/perdu après close-reopen")
        print("  → Bug spécifique à l'environnement (Edge --app crash sur close?)")
    elif s2.get('persist_after') != FAKE_KEY:
        print("  ❌ setItem persist échoue dans le submit handler du prompt")
        print("  → Bug dans MON code prompt")

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
