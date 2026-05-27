"""
Harness VISUEL — mode kid + HUD complet pour chaque locale.
Pré-set localStorage avec locale + mode kid + permission change-avatar,
boot naturel, screenshot du HUD entier (pas du drawer).
Détecte les strings hardcodées FR résiduelles dans la zone HUD top-bar.
"""
from __future__ import annotations
import asyncio, json, re, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_kid"
SHOT_DIR = ROOT / "tests" / "screenshots" / "i18n_kid_v0712"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

LOCALES = ['fr', 'en', 'es', 'pt', 'de', 'it']

# Strings FR à détecter spécifiquement dans le mode kid (très visibles)
FR_TARGETS = ['Mon ami', 'Maintiens Espace', 'Mode magique', 'Espace pour parler']


async def boot_kid_locale(loc):
    async with async_playwright() as p:
        import shutil
        ud = USER_DATA / loc
        shutil.rmtree(ud, ignore_errors=True)
        ud.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ud), headless=True,
            viewport={'width':1280,'height':900})

        # Pré-set : locale + mode kid + permission change-avatar accordée
        await ctx.add_init_script(f"""
            localStorage.setItem('projeteduc.locale', '{loc}');
            localStorage.setItem('projeteduc.uiMode', 'kid');
            // Permission change-avatar pour rendre #kid-avatar-btn visible
            const perms = JSON.parse(localStorage.getItem('projeteduc.permissions') || '{{}}');
            perms['change-avatar'] = true;
            localStorage.setItem('projeteduc.permissions', JSON.stringify(perms));
        """)
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}&skip_onboarding=1",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n", timeout=15000)
        await asyncio.sleep(3.5)

        # Récupérer les texts visibles dans la top-bar HUD (mode kid)
        visible = await page.evaluate("""() => {
          const targets = ['#kid-llm-pill', '#mic-indicator', '#kid-avatar-btn', '#profile-pill'];
          const out = {};
          for (const sel of targets) {
            const el = document.querySelector(sel);
            if (el) {
              out[sel] = {
                visible: window.getComputedStyle(el).display !== 'none',
                text: el.textContent.trim().slice(0, 100),
                title: el.getAttribute('title') || null,
              };
            }
          }
          return out;
        }""")

        # Crop sur la top-bar HUD
        shot = SHOT_DIR / f"kid_{loc}.png"
        await page.screenshot(path=str(shot), clip={'x':0,'y':0,'width':1280,'height':100})
        full = SHOT_DIR / f"kid_{loc}_full.png"
        await page.screenshot(path=str(full))

        # Détecter strings FR hardcodées résiduelles dans le HUD
        all_text = ' '.join(v.get('text','') for v in visible.values())
        fr_hits = [tgt for tgt in FR_TARGETS if tgt in all_text]

        await ctx.close()

        return {
            'locale': loc,
            'visible': visible,
            'fr_hits': fr_hits,
            'screenshot_topbar': str(shot),
            'screenshot_full': str(full),
            'pass': (loc == 'fr' or len(fr_hits) == 0),
        }


async def main():
    results = []
    for loc in LOCALES:
        print(f"[kid] testing locale={loc}…", flush=True)
        r = await boot_kid_locale(loc)
        results.append(r)
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {loc} : fr_hits={r['fr_hits']}, top-bar={shot_summary(r['visible'])}")

    summary = {'total': len(results), 'pass': sum(1 for r in results if r['pass']), 'fail': sum(1 for r in results if not r['pass'])}
    print()
    print(json.dumps(summary, indent=2))
    return 0 if summary['fail'] == 0 else 1


def shot_summary(visible):
    out = []
    for sel, info in visible.items():
        if info.get('visible'):
            out.append(f"{sel}='{info['text'][:30]}'")
    return ' · '.join(out)


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
