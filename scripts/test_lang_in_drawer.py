"""
Harness Playwright — v0.7.11 langue déplacée dans config parentale (settings drawer).

Vérifie :
  T1 — #lang-pill du HUD invisible (display:none)
  T2 — Section "🌐 Langue / Language" présente dans le tab Général du drawer
  T3 — 2 cards (🇫🇷 Français + 🇬🇧 English) cliquables
  T4 — Click sur English → i18n.locale = 'en' + persistance localStorage
  T5 — Re-click sur Français → revient à 'fr'
  T6 — Active class bien synchronisée
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}&skip_onboarding=1"
USER_DATA = ROOT / ".playwright_data_lang"


async def main():
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width':1280,'height':800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        # Attendre i18n + drawer prêts
        await page.wait_for_function("() => window.__i18n && document.getElementById('settings-drawer')", timeout=15000)
        await asyncio.sleep(2.0)

        # T1 — lang-pill HUD invisible
        r = await page.evaluate("""() => {
          const el = document.getElementById('lang-pill');
          if (!el) return { exists: false };
          const cs = window.getComputedStyle(el);
          return { exists: true, display: cs.display, visible: cs.display !== 'none' };
        }""")
        results.append({'name':'T1_hud_pill_hidden', 'data':r, 'pass': r['exists'] and r['display'] == 'none'})

        # T2 — Section langue présente
        r = await page.evaluate("""() => {
          const grid = document.getElementById('sd-lang-grid');
          const sectionTitles = Array.from(document.querySelectorAll('.sd-section-title')).map(t => t.textContent);
          return { gridExists: !!grid, gridChildren: grid ? grid.children.length : 0, sectionTitles };
        }""")
        results.append({
            'name': 'T2_drawer_lang_section',
            'data': r,
            'pass': r['gridExists'] and r['gridChildren'] == 2 and any('Langue' in t for t in r['sectionTitles']),
        })

        # T3 — Open drawer + check cards
        await page.evaluate("""() => {
          const btn = document.getElementById('sd-toggle-btn') || document.querySelector('[id*=settings]');
          // Open via direct toggle
          const d = document.getElementById('settings-drawer');
          if (d) d.classList.add('open');
        }""")
        # cliquer sur le tab général (déjà actif par défaut)
        r = await page.evaluate("""() => {
          const cards = Array.from(document.querySelectorAll('#sd-lang-grid .sd-mode-card'));
          return cards.map(c => ({
            lang: c.dataset.lang,
            name: c.querySelector('.sd-mode-name').textContent,
            active: c.classList.contains('active'),
          }));
        }""")
        results.append({
            'name':'T3_cards_present',
            'data':r,
            'pass': len(r) == 2 and r[0]['lang'] == 'fr' and r[1]['lang'] == 'en' and r[0]['active'] is True,
        })

        # T4 — Click sur EN
        await page.click("#sd-lang-grid .sd-mode-card[data-lang='en']")
        await asyncio.sleep(0.6)
        r = await page.evaluate("""() => ({
          locale: window.__i18n.locale,
          stored: localStorage.getItem('projeteduc.locale'),
          activeCard: (document.querySelector("#sd-lang-grid .sd-mode-card.active") || {}).dataset && document.querySelector("#sd-lang-grid .sd-mode-card.active").dataset.lang,
        })""")
        results.append({
            'name': 'T4_click_en',
            'data': r,
            'pass': r['locale'] == 'en' and r['stored'] == 'en' and r['activeCard'] == 'en',
        })

        # T5 — Re-click sur FR
        await page.click("#sd-lang-grid .sd-mode-card[data-lang='fr']")
        await asyncio.sleep(0.6)
        r = await page.evaluate("""() => ({
          locale: window.__i18n.locale,
          stored: localStorage.getItem('projeteduc.locale'),
          activeCard: document.querySelector("#sd-lang-grid .sd-mode-card.active").dataset.lang,
        })""")
        results.append({
            'name': 'T5_back_to_fr',
            'data': r,
            'pass': r['locale'] == 'fr' and r['stored'] == 'fr' and r['activeCard'] == 'fr',
        })

        # T6 — Active class sync (déjà couvert par T4 + T5)
        results.append({'name':'T6_active_sync', 'pass': all(r['pass'] for r in results[3:5])})

        await ctx.close()

    summary = {'total': len(results), 'pass': sum(1 for r in results if r['pass']), 'fail': sum(1 for r in results if not r['pass']), 'results': results}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
