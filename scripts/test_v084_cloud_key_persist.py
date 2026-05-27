"""
Harness v0.8.4 — clé cloud persistée entre sessions (bug rapporté author 15/05).

Reproduit le scénario user :
  P1 — Set une clé API via setCloudKey('anthropic', key, mdp)
  P2 — Vérifie cached en sessionStorage + persisted en localStorage
  P3 — Reload la page (= relance app pour le user)
  P4 — Vérifie que sessionStorage est restoré automatiquement
  P5 — Vérifie que getActiveProvider() retourne 'anthropic'
  P6 — clearCloudKey supprime aussi le persist
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v084_cloud"
SHOT_DIR = ROOT / "tests" / "screenshots" / "v084_cloud"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

FAKE_KEY = 'sk-ant-fake-test-DO-NOT-USE'
FAKE_PWD = 'testpwd123'


async def run():
    results = []
    async with async_playwright() as p:
        import shutil
        shutil.rmtree(USER_DATA, ignore_errors=True)
        USER_DATA.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width': 1280, 'height': 800})
        await ctx.add_init_script("localStorage.setItem('projeteduc.onboarding.done', '1');")

        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__cloudKeys && window.__cloudKeys.setCloudKey", timeout=15000)
        await asyncio.sleep(1.0)

        # ===== P1 + P2 : setCloudKey =====
        p1 = await page.evaluate(f"""async () => {{
          const res = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{FAKE_PWD}');
          return {{
            ok: res.ok,
            error: res.error,
            cached: window.__cloudKeys.getCachedKey('anthropic'),
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            ciphered_present: !!localStorage.getItem('projeteduc.cloud.anthropic'),
            active_provider: window.__cloudKeys.getActiveProvider(),
          }};
        }}""")
        results.append({
            'test': 'P1+P2 setCloudKey → cache session + persist localStorage en clair + chiffré stocké',
            'pass': p1['ok'] and p1['cached'] == FAKE_KEY and p1['persist'] == FAKE_KEY and p1['ciphered_present'] and p1['active_provider'] == 'anthropic',
            'info': p1,
        })

        # ===== P3 : reload =====
        await page.reload(wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=15000)
        await asyncio.sleep(1.0)

        # ===== P4 + P5 : restore auto au boot =====
        p4 = await page.evaluate("""() => ({
          cached_after_reload: window.__cloudKeys.getCachedKey('anthropic'),
          persist_still: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          active_provider: window.__cloudKeys.getActiveProvider(),
        })""")
        results.append({
            'test': 'P4+P5 reload → sessionStorage restoré auto + getActiveProvider="anthropic"',
            'pass': p4['cached_after_reload'] == FAKE_KEY and p4['active_provider'] == 'anthropic',
            'info': p4,
        })

        # ===== P6 : clearCloudKey supprime tout =====
        p6 = await page.evaluate("""() => {
          window.__cloudKeys.clearCloudKey('anthropic');
          return {
            cached: window.__cloudKeys.getCachedKey('anthropic'),
            persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            ciphered: localStorage.getItem('projeteduc.cloud.anthropic'),
            active: window.__cloudKeys.getActiveProvider(),
          };
        }""")
        results.append({
            'test': 'P6 clearCloudKey → vide cache + persist + chiffré',
            'pass': p6['cached'] is None and p6['persist'] is None and p6['ciphered'] is None and p6['active'] is None,
            'info': p6,
        })

        await ctx.close()
    return results


async def main():
    print("[v0.8.4 cloud key persist] test restore auto entre sessions…", flush=True)
    results = await run()
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    print()
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass']:
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:300]}")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
