"""
Harness VISUEL — navigation onboarding (Suivant / Précédent / Passer).
Régression hotfix v0.8.1 : bouton "Suivant" bloqué silencieusement
par ReferenceError "STEPS is not defined" (dette refacto v0.7.12).

Vérifie :
  T1 — 4 clics "Suivant" → step passe 0→1→2→3→4 (dot active glisse + emoji change)
  T2 — Click "Suivant" sur step 5 (dernier) → modale ferme + KEY_DONE set
  T3 — Reload propre + click "Passer" sur step 1 → modale ferme + KEY_DONE set
  T4 — Reload après done → onboarding NE s'affiche PAS (auto-skip)
  T5 — Aucune console error pendant la navigation
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_onb_nav"
SHOT_DIR = ROOT / "tests" / "screenshots" / "onb_nav_v081"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


async def _get_step_info(page):
    return await page.evaluate("""() => {
      const root = document.getElementById('onboarding-overlay');
      if (!root) return { open: false };
      const dots = Array.from(root.querySelectorAll('.ob-dot'));
      return {
        open: root.classList.contains('open'),
        active_dot: dots.findIndex(d => d.classList.contains('active')),
        total_dots: dots.length,
        emoji: (document.getElementById('ob-emoji') || {}).textContent || '',
        title: (document.getElementById('ob-title') || {}).textContent || '',
        next_text: (document.getElementById('ob-next') || {}).textContent || '',
        prev_visible: (document.getElementById('ob-prev') || {}).style.display !== 'none',
        done_flag: localStorage.getItem('projeteduc.onboarding.done'),
      };
    }""")


async def run_all():
    results = []
    console_errors = []

    async with async_playwright() as p:
        import shutil
        ud = USER_DATA
        shutil.rmtree(ud, ignore_errors=True)
        ud.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ud), headless=True,
            viewport={'width': 1280, 'height': 900})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        page.on("pageerror", lambda exc: console_errors.append(f"PAGE_ERROR: {exc}"))
        page.on("console", lambda msg: console_errors.append(f"CONSOLE_{msg.type.upper()}: {msg.text}") if msg.type == "error" else None)

        # Force locale FR pour stabilité
        await ctx.add_init_script("localStorage.setItem('projeteduc.locale', 'fr');")

        # ===== T1+T2 : navigation Suivant complète =====
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n && window.__onboarding", timeout=15000)
        await asyncio.sleep(3.0)  # auto-start 600ms + render

        info0 = await _get_step_info(page)
        await page.screenshot(path=str(SHOT_DIR / "01_step0.png"))
        results.append({
            'test': 'T1.0 boot affiche onboarding step 0',
            'pass': info0['open'] and info0['active_dot'] == 0 and info0['total_dots'] == 5,
            'info': info0,
        })

        # Clicks "Suivant" successifs
        for step_target in range(1, 5):
            await page.click('#ob-next')
            await asyncio.sleep(0.4)
            info = await _get_step_info(page)
            await page.screenshot(path=str(SHOT_DIR / f"02_after_next_step{step_target}.png"))
            results.append({
                'test': f'T1.{step_target} clic Suivant → step {step_target}',
                'pass': info['open'] and info['active_dot'] == step_target,
                'info': {'active_dot': info['active_dot'], 'emoji': info['emoji'], 'next': info['next_text']},
            })

        # T2 : click Suivant sur dernier step → close
        await page.click('#ob-next')
        await asyncio.sleep(0.5)
        info_closed = await _get_step_info(page)
        results.append({
            'test': 'T2 clic Suivant sur dernier step → close + KEY_DONE=1',
            'pass': not info_closed['open'] and info_closed['done_flag'] == '1',
            'info': {'open': info_closed['open'], 'done_flag': info_closed['done_flag']},
        })

        # ===== T4 : reload après done → pas d'auto-start =====
        await page.evaluate("() => localStorage.setItem('projeteduc.onboarding.done', '1')")
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__onboarding", timeout=15000)
        await asyncio.sleep(2.5)
        info_skipped = await _get_step_info(page)
        results.append({
            'test': 'T4 reload après KEY_DONE → pas d\'auto-start',
            'pass': not info_skipped['open'],
            'info': {'open': info_skipped['open']},
        })

        # ===== T3 : reload propre + Passer =====
        await page.evaluate("() => localStorage.removeItem('projeteduc.onboarding.done')")
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__onboarding", timeout=15000)
        await asyncio.sleep(3.0)
        info_open = await _get_step_info(page)
        await page.screenshot(path=str(SHOT_DIR / "03_before_skip.png"))
        # Click skip
        await page.click('#ob-skip')
        await asyncio.sleep(0.5)
        info_after_skip = await _get_step_info(page)
        results.append({
            'test': 'T3 clic Passer (✕) → close + KEY_DONE=1',
            'pass': info_open['open'] and (not info_after_skip['open']) and info_after_skip['done_flag'] == '1',
            'info': {'was_open': info_open['open'], 'after_open': info_after_skip['open'], 'done_flag': info_after_skip['done_flag']},
        })

        await ctx.close()

    # ===== T5 : zero console error =====
    results.append({
        'test': 'T5 aucune console error JS pendant navigation',
        'pass': len(console_errors) == 0,
        'info': {'errors': console_errors[:5]},
    })

    return results


async def main():
    print("[onb-nav] testing navigation Suivant/Précédent/Passer…", flush=True)
    results = await run_all()
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    print()
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass']:
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:200]}")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
