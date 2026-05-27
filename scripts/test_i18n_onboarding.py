"""
Harness VISUEL — onboarding modale au 1er lancement pour chaque locale.
Force le boot SANS skip_onboarding=1 + sans le flag KEY_DONE pré-set.
Screenshot de la modale onboarding sur l'étape 1.
"""
from __future__ import annotations
import asyncio, json, re, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_onb"
SHOT_DIR = ROOT / "tests" / "screenshots" / "i18n_onb_v0712"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

LOCALES = ['fr', 'en', 'es', 'pt', 'de', 'it']

# Strings FR à détecter (légales si en mode FR, fail sinon)
FR_TARGETS = ['Bienvenue dans', 'Continuer', 'Passer', 'Retour', "C'est parti"]


async def test_onboarding(loc):
    async with async_playwright() as p:
        import shutil
        ud = USER_DATA / loc
        shutil.rmtree(ud, ignore_errors=True)
        ud.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ud), headless=True,
            viewport={'width':1280,'height':900})
        # Pré-set locale, NE PAS set onboarding.done (pour qu'il s'affiche)
        await ctx.add_init_script(f"localStorage.setItem('projeteduc.locale', '{loc}');")
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        # PAS de skip_onboarding=1 !
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n && window.__onboarding", timeout=15000)
        # L'onboarding démarre 600ms après mount. On attend.
        await asyncio.sleep(3.0)

        # Vérifier qu'il est ouvert + collecter textes
        info = await page.evaluate("""() => {
          const root = document.getElementById('onboarding-overlay');
          if (!root) return null;
          return {
            open: root.classList.contains('open'),
            title: (document.getElementById('ob-title') || {}).textContent || '',
            desc: (document.getElementById('ob-desc') || {}).textContent || '',
            skip: (document.getElementById('ob-skip') || {}).textContent || '',
            next: (document.getElementById('ob-next') || {}).textContent || '',
            prev: (document.getElementById('ob-prev') || {}).textContent || '',
          };
        }""")

        # Screenshot
        shot = SHOT_DIR / f"onboarding_{loc}.png"
        await page.screenshot(path=str(shot))

        # Check FR leak
        all_text = ' '.join([info.get('title',''), info.get('desc',''), info.get('skip',''), info.get('next','')])
        fr_hits = [tgt for tgt in FR_TARGETS if tgt in all_text]

        await ctx.close()

        return {
            'locale': loc,
            'open': info.get('open') if info else False,
            'title': info.get('title','')[:80] if info else '',
            'next_btn': info.get('next','')[:30] if info else '',
            'fr_hits': fr_hits,
            'screenshot': str(shot),
            'pass': (info and info.get('open') and (loc == 'fr' or len(fr_hits) == 0)),
        }


async def main():
    results = []
    for loc in LOCALES:
        print(f"[onb] testing locale={loc}…", flush=True)
        r = await test_onboarding(loc)
        results.append(r)
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {loc} : open={r['open']}, title='{r['title']}', next='{r['next_btn']}', fr_hits={r['fr_hits']}")
    summary = {'total': len(results), 'pass': sum(1 for r in results if r['pass']), 'fail': sum(1 for r in results if not r['pass'])}
    print()
    print(json.dumps(summary, indent=2))
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
