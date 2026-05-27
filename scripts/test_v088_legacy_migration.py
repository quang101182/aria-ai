"""
Test v0.8.8 sur backup user-data-dir author (avec vieille clé chiffrée legacy).
1. Boot → prompt "Clé à re-saisir" apparait
2. Click "Ouvrir Settings"
3. Simule saisie nouvelle clé via setCloudKey('anthropic', 'newkey')
4. Verify persist + active
5. Close-reopen
6. Verify cloud auto-actif + pas de prompt
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-v088-legacy"
SHOT = ROOT / "tests" / "screenshots" / "v088_legacy"
SHOT.mkdir(parents=True, exist_ok=True)

NEW_KEY = 'sk-ant-FAKE-v088-legacy-newkey'


async def run_session(profile, callback):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel='msedge', viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(2.5)
        result = await callback(page)
        await ctx.close()
    await asyncio.sleep(1.5)
    return result


async def main():
    # Fresh profile + injection manuelle d'un legacy blob (simule état author sans le bug LevelDB copy)
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    results = []
    print("=" * 60)

    # === S0 : Setup état "legacy chiffré" via injection localStorage ===
    print("S0 : inject legacy encrypted blob (simule état pré-v0.8.8)")
    LEGACY_BLOB = '{"v":1,"salt":"JlkoBGOJOJSOGW0v3rGt2A==","iv":"NRF0HSuc2vPjzTU3","ct":"kzVkPueaz1234567890fake"}'
    async def session0(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        return await page.evaluate(f"""() => {{
          // Inject un blob legacy chiffré + pwd_hash (état author pré-v0.8.8)
          localStorage.setItem('projeteduc.cloud.anthropic', '{LEGACY_BLOB}');
          localStorage.setItem('projeteduc.parent.pwd_hash', 'dummy_hash_for_test');
          localStorage.setItem('projeteduc.parent.pwd_salt', 'dummy_salt');
          return {{
            cipher: !!localStorage.getItem('projeteduc.cloud.anthropic'),
            persist: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            pwd_hash: !!localStorage.getItem('projeteduc.parent.pwd_hash'),
          }};
        }}""")
    s0 = await run_session(TEST_PROFILE, session0)
    print(json.dumps(s0, indent=2))
    print()

    # === S1 : reopen → prompt doit apparaitre ===
    print("S1 : reopen → prompt 'Clé à re-saisir' doit apparaitre")
    async def session1(page):
        await asyncio.sleep(4.0)  # wait migration timer
        await page.screenshot(path=str(SHOT / "S1_boot_with_prompt.png"))
        return await page.evaluate("""() => ({
          prompt_overlay: !!document.getElementById('cmp-overlay'),
          legacy_detected: window.__cloudKeys.listLegacyEncryptedProviders ? window.__cloudKeys.listLegacyEncryptedProviders() : 'no_api',
          has_persist: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          has_legacy_blob: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent || null,
        })""")
    s1 = await run_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    results.append({
        'test': 'S1 boot legacy → prompt visible + legacy detected',
        'pass': s1['prompt_overlay'] and 'anthropic' in s1['legacy_detected'] and s1['active'] is None,
    })
    print()

    # === S2 : simule action user : click "Ouvrir Settings" → clearCloudKey + setCloudKey new key ===
    print("S2 : simule user 'Ouvrir Settings' + saisie nouvelle clé")
    async def session2(page):
        await asyncio.sleep(4.0)
        # Simule le click sur "Ouvrir Settings"
        prompt_btn = await page.query_selector('#cmp-open-settings')
        if prompt_btn:
            await prompt_btn.click()
            await asyncio.sleep(0.8)
        # Maintenant l'user saisirait sa clé via le drawer → on simule via setCloudKey direct
        return await page.evaluate(f"""async () => {{
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{NEW_KEY}');
          return {{
            ok: r.ok,
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            legacy_blob_cleaned: !localStorage.getItem('projeteduc.cloud.anthropic'),
            active: window.__cloudKeys.getActiveProvider(),
          }};
        }}""")
    s2 = await run_session(TEST_PROFILE, session2)
    print(json.dumps(s2, indent=2, ensure_ascii=False))
    results.append({
        'test': 'S2 setCloudKey nouvelle clé → persist + legacy cleaned + active=anthropic',
        'pass': s2['ok'] and s2['persist'] == NEW_KEY and s2['legacy_blob_cleaned'] and s2['active'] == 'anthropic',
    })
    print()

    # === S3 : close-reopen → cloud auto-actif, pas de prompt ===
    print("S3 : close-reopen → cloud auto-actif")
    async def session3(page):
        await asyncio.sleep(4.0)
        await page.screenshot(path=str(SHOT / "S3_after_reopen.png"))
        return await page.evaluate("""() => ({
          prompt_visible: !!document.getElementById('cmp-overlay'),
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent || null,
        })""")
    s3 = await run_session(TEST_PROFILE, session3)
    print(json.dumps(s3, indent=2, ensure_ascii=False))
    results.append({
        'test': 'S3 reopen → cloud auto-actif, pas de prompt, pill ✨ Mode magique',
        'pass': (not s3['prompt_visible']
                 and s3['persist'] == NEW_KEY
                 and s3['active'] == 'anthropic'
                 and 'magique' in (s3['kid_pill'] or '').lower()),
    })
    print()

    print("=" * 60)
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
