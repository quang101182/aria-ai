"""
Test E2E COMPLET v0.8.5 — pipeline migration cloud key user-réel.

Setup user-data-dir test :
  Step 1 — Boot vierge, setPassword('testpwd123'), setCloudKey('anthropic', fake, 'testpwd123')
  Step 2 — Delete persist (simule clé pré-v0.8.5)
  Step 3 — Reload → mon prompt migration doit apparaître
  Step 4 — Saisir mdp + click Réactiver → migration faite, persist créé
  Step 5 — Reload encore → cloud actif au boot SANS prompt + getActiveProvider='anthropic'
  Step 6 — Verify persist est intact entre reloads

Aucun mdp author n'est utilisé — test 100% autonome.
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v085_e2e_pipeline"
SHOT = ROOT / "tests" / "screenshots" / "v085_e2e_pipeline"
SHOT.mkdir(parents=True, exist_ok=True)

TEST_PWD = 'testpwd123'
FAKE_KEY = 'sk-ant-FAKE-TEST-DO-NOT-USE'


async def run():
    results = []
    async with async_playwright() as p:
        import shutil
        shutil.rmtree(USER_DATA, ignore_errors=True)
        USER_DATA.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width': 1280, 'height': 800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("pageerror", lambda exc: print(f"  [PAGE_ERROR] {exc}"))

        # ===== STEP 1 : Boot vierge + setup mdp + clé =====
        print("[step1] boot vierge + setup mdp + clé")
        await page.goto(f"{URL}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__cloudKeys && window.__parentLock", timeout=15000)
        await asyncio.sleep(1.5)

        setup = await page.evaluate(f"""async () => {{
          // 1. Set parent password
          const r1 = await window.__parentLock.setPassword('{TEST_PWD}');
          // 2. Set cloud key
          const r2 = await window.__cloudKeys.setCloudKey('anthropic', '{FAKE_KEY}', '{TEST_PWD}');
          return {{
            pwd_ok: !!r1 || window.__parentLock.isPasswordSet(),
            key_ok: r2 && r2.ok,
            cipher_present: !!localStorage.getItem('projeteduc.cloud.anthropic'),
            persist_present_before_delete: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          }};
        }}""")
        print(f"  setup: {setup}")
        results.append({'test': 'STEP1 setup mdp + clé', 'pass': setup['pwd_ok'] and setup['key_ok'] and setup['cipher_present']})

        # ===== STEP 2 : Delete persist (simule clé pré-v0.8.5) =====
        print("[step2] delete persist (simule pré-v0.8.5)")
        await page.evaluate("""() => {
          localStorage.removeItem('projeteduc.cloud.persist.anthropic');
          sessionStorage.removeItem('projeteduc.cloud.session.anthropic');
        }""")
        del_state = await page.evaluate("""() => ({
          cipher: !!localStorage.getItem('projeteduc.cloud.anthropic'),
          persist: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          session: !!sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
        })""")
        print(f"  after delete: {del_state}")
        results.append({'test': 'STEP2 état pré-v0.8.5 simulé (cipher OUI, persist NON, active null)', 'pass': del_state['cipher'] and not del_state['persist'] and not del_state['session'] and del_state['active'] is None})

        # ===== STEP 3 : Reload → prompt doit apparaître =====
        print("[step3] reload → prompt migration auto")
        # Localstorage onboarding done pour skip
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        await page.reload(wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__cloudKeys && window.__parentLock", timeout=15000)
        await asyncio.sleep(4.0)  # boot + 2.5s migration timer + render
        await page.screenshot(path=str(SHOT / "step3_prompt_visible.png"))
        prompt_state = await page.evaluate("""() => {
          const inp = document.getElementById('cmp-pwd');
          return {
            prompt_visible: inp && getComputedStyle(inp).display !== 'none',
            cmp_ok_button: !!document.getElementById('cmp-ok'),
          };
        }""")
        print(f"  prompt: {prompt_state}")
        results.append({'test': 'STEP3 prompt migration auto visible 2.5s après boot', 'pass': prompt_state['prompt_visible']})

        # ===== STEP 4 : Type mdp + click Réactiver =====
        print(f"[step4] type mdp '{TEST_PWD}' + click Réactiver")
        await page.fill('#cmp-pwd', TEST_PWD)
        await asyncio.sleep(0.3)
        await page.click('#cmp-ok')
        await asyncio.sleep(1.5)
        await page.screenshot(path=str(SHOT / "step4_after_reactivate.png"))
        after_react = await page.evaluate("""() => ({
          prompt_still: !!document.getElementById('cmp-pwd'),
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
          kid_pill_text: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
        print(f"  after react: {after_react}")
        results.append({
            'test': 'STEP4 click Réactiver → persist créé + session caché + active=anthropic + prompt fermé',
            'pass': (not after_react['prompt_still']
                     and after_react['persist'] == FAKE_KEY
                     and after_react['session'] == FAKE_KEY
                     and after_react['active'] == 'anthropic'),
            'info': after_react,
        })

        # ===== STEP 5 : Reload encore → cloud actif au boot SANS prompt =====
        print("[step5] reload encore → cloud actif sans prompt")
        await page.reload(wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__cloudKeys", timeout=15000)
        await asyncio.sleep(4.0)  # même timing
        await page.screenshot(path=str(SHOT / "step5_reload_auto_active.png"))
        final_state = await page.evaluate("""() => ({
          prompt_visible: !!document.getElementById('cmp-pwd'),
          persist: localStorage.getItem('projeteduc.cloud.persist.anthropic'),
          session: sessionStorage.getItem('projeteduc.cloud.session.anthropic'),
          active: window.__cloudKeys.getActiveProvider(),
          kid_pill_text: (document.querySelector('#kid-llm-pill .klp-text') || {}).textContent,
        })""")
        print(f"  final: {final_state}")
        results.append({
            'test': 'STEP5 reload → cloud actif (anthropic), PAS de prompt, persist intact',
            'pass': (not final_state['prompt_visible']
                     and final_state['persist'] == FAKE_KEY
                     and final_state['session'] == FAKE_KEY
                     and final_state['active'] == 'anthropic'),
            'info': final_state,
        })

        await ctx.close()

    return results


async def main():
    print("[v0.8.5 E2E pipeline] migration cloud key autonome (sans mdp author)...", flush=True)
    print()
    results = await run()
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    print()
    print("=" * 60)
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass'] and 'info' in r:
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:400]}")
    print("=" * 60)
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
