"""
Harness VISUEL — reproduit l'expérience user au boot SANS forcer setLocale.
Si la 1ère locale chargée affiche des "ui.drawer.title" en clair → BUG (i18n timing).
Sauvegarde un screenshot par locale dans tests/screenshots/i18n_v0712/.
"""
from __future__ import annotations
import asyncio, json, re, sys, time
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_i18n_visual"
SHOT_DIR = ROOT / "tests" / "screenshots" / "i18n_v0712"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

LOCALES = ['fr', 'en', 'es', 'pt', 'de', 'it']

# Détecte si du texte ressemble à une clé i18n brute (ui.drawer.xxx, ui.modes_ui.xxx, etc.)
RAW_KEY_RE = re.compile(r'^\s*ui\.[a-z_]+(\.[a-z_]+)+\s*$', re.IGNORECASE)


async def boot_and_capture(loc, fresh_session=True):
    """Boot l'app proprement (vide localStorage si fresh, sinon laisse) puis capture le drawer."""
    async with async_playwright() as p:
        # Si fresh : on wipe le user_data dir pour repartir vierge
        if fresh_session:
            import shutil
            shutil.rmtree(USER_DATA / loc, ignore_errors=True)
        ud = USER_DATA / loc
        ud.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ud), headless=True,
            viewport={'width':1280,'height':900},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        # Si on veut un locale donné, on le préconfigure via localStorage AVANT boot.
        # Pour 'fr' on laisse vide (default).
        nocache = int(time.time() * 1000)
        url = f"{URL_BASE}?nocache={nocache}&skip_onboarding=1"
        if loc != 'fr':
            # On set localStorage AVANT le boot via init script
            await ctx.add_init_script(f"localStorage.setItem('projeteduc.locale', '{loc}');")

        await page.goto(url, wait_until='domcontentloaded', timeout=15000)
        # Attendre que l'app soit bootée
        await page.wait_for_function("() => window.__i18n && document.getElementById('settings-drawer')", timeout=15000)
        # Attendre le boot complet (i18n.init + mount + applyI18n re-render)
        await asyncio.sleep(3.0)

        # Ouvrir le drawer comme un user (click sur ⚙)
        try:
            await page.click("#settings-toggle", timeout=2000)
        except Exception:
            # Fallback : ouvrir via class .open
            await page.evaluate("() => document.getElementById('settings-drawer').classList.add('open')")
        await asyncio.sleep(0.6)

        # SCREENSHOT
        shot = SHOT_DIR / f"boot_{loc}.png"
        await page.screenshot(path=str(shot), full_page=False)

        # Collecter toutes les strings visibles dans le drawer
        texts = await page.evaluate("""() => {
          const out = [];
          document.querySelectorAll('#settings-drawer.open *').forEach(el => {
            if (el.children.length === 0 && el.textContent.trim()) {
              out.push(el.textContent.trim());
            }
            ['placeholder','title'].forEach(a => {
              const v = el.getAttribute && el.getAttribute(a);
              if (v && v.trim()) out.push(v.trim());
            });
          });
          return out;
        }""")

        # Détecter les clés brutes (ui.xxx.yyy)
        raw_keys = [t for t in texts if RAW_KEY_RE.match(t)]

        # Récupérer la locale active
        actual_loc = await page.evaluate("() => window.__i18n.locale")

        await ctx.close()

        return {
            'locale_requested': loc,
            'locale_actual': actual_loc,
            'raw_keys_visible': raw_keys,
            'raw_keys_count': len(raw_keys),
            'screenshot': str(shot),
            'pass': len(raw_keys) == 0 and actual_loc == loc,
        }


async def main():
    results = []
    for loc in LOCALES:
        print(f"[boot] testing locale={loc}…", flush=True)
        r = await boot_and_capture(loc, fresh_session=True)
        results.append(r)
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {loc} (actual={r['locale_actual']}) : {r['raw_keys_count']} clés brutes visibles → {r['screenshot']}")
        if r['raw_keys_count']:
            for k in r['raw_keys_visible'][:5]: print(f"    raw: {k}")

    summary = {
        'total': len(results),
        'pass': sum(1 for r in results if r['pass']),
        'fail': sum(1 for r in results if not r['pass']),
    }
    print()
    print(json.dumps(summary, indent=2))
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
