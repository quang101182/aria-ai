"""
Test E2E AUTONOME v0.8.8 — Élimination complète chiffrement.

Vérifie :
  S1 — setCloudKey(provider, key) SANS mdp → success + persist + cache session
  S2-S6 — Close + reopen 5×, à chaque fois vérifier :
    * getActiveProvider() === 'anthropic'
    * pill HUD = "✨ Mode magique"
    * persist intact
    * pas de prompt de migration
  S7 — clearCloudKey + close-reopen → mode local, pas de cache résiduel
"""
from __future__ import annotations
import asyncio, json, sys, time, shutil
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
TEST_PROFILE = ROOT / ".local" / "browser-profile-v088-test"
SHOT = ROOT / "tests" / "screenshots" / "v088_no_encryption"
SHOT.mkdir(parents=True, exist_ok=True)

FAKE_KEY = 'sk-ant-FAKE-v088-no-encryption'


async def run_session(profile, callback):
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile), headless=True,
            channel='msedge', viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=20000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=20000)
        await asyncio.sleep(3.0)
        result = await callback(page)
        await ctx.close()
    await asyncio.sleep(1.5)
    return result


async def main():
    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    TEST_PROFILE.mkdir(parents=True, exist_ok=True)

    results = []
    print("=" * 60)

    # === S1 : setCloudKey SANS mdp ===
    print("S1 : setCloudKey('anthropic', key) SANS mdp")
    async def session1(page):
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        return await page.evaluate(f"""async () => {{
          const r = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}');
          return {{
            ok: r.ok,
            error: r.error,
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            active: window.__cloudKeys.getActiveProvider(),
            kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {{}}).textContent || null,
          }};
        }}""")
    s1 = await run_session(TEST_PROFILE, session1)
    print(json.dumps(s1, indent=2, ensure_ascii=False))
    results.append({
        'test': 'S1 setCloudKey sans mdp',
        'pass': s1['ok'] and s1['persist'] == FAKE_KEY and s1['active'] == 'anthropic',
    })
    print()

    # === S2-S6 : close + reopen 5× ===
    for i in range(2, 7):
        print(f"S{i} : close + reopen #{i-1} → verify cloud actif sans saisie")
        async def session_check(page):
            await asyncio.sleep(3.0)  # wait potential migration timer
            return await page.evaluate("""() => ({
              persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
              active: window.__cloudKeys.getActiveProvider(),
              session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
              kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent || null,
              prompt_visible: !!document.getElementById('cmp-overlay'),
              cipher_legacy: !!localStorage.getItem('projeteduc.cloud.anthropic'),
            })""")
        s = await run_session(TEST_PROFILE, session_check)
        await asyncio.sleep(0.3)
        print(f"  active={s['active']} persist={'OK' if s['persist'] == FAKE_KEY else 'KO'} pill={s['kid_pill']} prompt={s['prompt_visible']}")
        pass_check = (s['persist'] == FAKE_KEY
                      and s['active'] == 'anthropic'
                      and s['session'] == FAKE_KEY
                      and not s['prompt_visible']
                      and 'magique' in (s['kid_pill'] or '').lower())
        results.append({
            'test': f'S{i} close-reopen #{i-1} : cloud auto-actif',
            'pass': pass_check,
            'info': s if not pass_check else None,
        })

    print()

    # === S7 : clearCloudKey + close-reopen ===
    print("S7 : clearCloudKey + close-reopen → mode local")
    async def session_clear(page):
        await page.evaluate("() => window.__cloudKeys.clearCloudKey('anthropic')")
        await asyncio.sleep(0.3)
        return await page.evaluate("() => window.__cloudKeys.getActiveProvider()")
    clear_result = await run_session(TEST_PROFILE, session_clear)
    print(f"  after clear : active={clear_result}")
    async def session_check_clear(page):
        await asyncio.sleep(3.0)
        return await page.evaluate("""() => ({
          persist: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
          kid_pill: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent || null,
        })""")
    s7 = await run_session(TEST_PROFILE, session_check_clear)
    print(json.dumps(s7, indent=2, ensure_ascii=False))
    results.append({
        'test': 'S7 clear + close-reopen → mode local persisté',
        'pass': not s7['persist'] and s7['active'] is None and 'magique' not in (s7['kid_pill'] or '').lower(),
    })

    print()
    print("=" * 60)
    print("VERDICT GLOBAL :")
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass'] and r.get('info'):
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:200]}")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))

    shutil.rmtree(TEST_PROFILE, ignore_errors=True)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
