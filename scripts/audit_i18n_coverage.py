"""
Audit i18n — passe l'app en EN et liste tous les textes FR qui restent visibles.
Une string est considérée FR si elle contient au moins un mot du dictionnaire FR commun
OU des caractères français spécifiques (é/è/à/ç/œ) ET n'est pas un mot anglais évident.
"""
from __future__ import annotations
import asyncio, json, re, sys, time
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}&skip_onboarding=1"
USER_DATA = ROOT / ".playwright_data_audit"

FR_WORDS = re.compile(r"\b("
    r"le|la|les|un|une|des|du|de|et|ou|mais|donc|pour|par|avec|sans|sur|sous"
    r"|je|tu|il|elle|nous|vous|ils|elles|on|me|te|se|moi|toi|lui|leur"
    r"|c'est|n'est|qu'il|qu'elle|d'un|d'une|s'il|s'est|l'avatar|d'écran"
    r"|aussi|déjà|encore|toujours|jamais|peut|peut-être|ainsi|alors"
    r"|fonctionne|fonctionnent|enregistré|enregistrer|chargé|chargement"
    r"|votre|votres|notre|notres|mon|ma|mes|ton|ta|tes|son|sa|ses"
    r"|appuyer|cliquer|choisir|sélectionner|activer|désactiver"
    r"|enfant|enfants|parent|parents|profil|profils|réglages|paramètres"
    r"|vitesse|voix|langue|langues|mode|modes|interface|à|où|là|ça|où"
    r"|aide|essaie|essayer|ouvrir|fermer|enregistrer|effacer|réinitialiser"
    r"|message|messages|texte|écouter|parler|écoute|parle"
    r")\b", re.IGNORECASE)
FR_CHARS = re.compile(r"[éèàçôîâêïùûœ]")

def looks_french(s):
    if not s or not s.strip(): return False
    s = s.strip()
    if len(s) < 3: return False
    if FR_CHARS.search(s): return True
    return bool(FR_WORDS.search(s))


async def main():
    leftover = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width':1280,'height':900},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n", timeout=15000)
        # Forcer locale EN
        await page.evaluate("() => window.__POC_SET_LOCALE('en')")
        await asyncio.sleep(2.0)
        # Ouvrir drawer settings
        await page.evaluate("""() => {
          const d = document.getElementById('settings-drawer');
          if (d) d.classList.add('open');
        }""")
        await asyncio.sleep(0.5)
        # Visiter tous les tabs
        tabs = ['general', 'voice', 'parent', 'logs', 'about']
        all_strings = []
        for tab in tabs:
            try:
                await page.click(f".sd-tab[data-tab='{tab}']", timeout=2000)
                await asyncio.sleep(0.3)
            except Exception: pass
            # Récolter tous les textContents visibles
            strs = await page.evaluate("""() => {
              const out = [];
              document.querySelectorAll('#settings-drawer.open *').forEach(el => {
                if (el.children.length === 0 && el.textContent.trim()) {
                  out.push({text: el.textContent.trim(), tag: el.tagName, id: el.id || null});
                }
                // Aussi les attributs visibles
                ['placeholder','title','aria-label'].forEach(a => {
                  const v = el.getAttribute && el.getAttribute(a);
                  if (v && v.trim()) out.push({text: v.trim(), tag: el.tagName, attr: a, id: el.id || null});
                });
              });
              return out;
            }""")
            for s in strs:
                s['tab'] = tab
                all_strings.append(s)

        # Aussi : strings hors drawer (HUD, mode-bar kid, mini-pill, indicator mic, toasts)
        await page.evaluate("() => { const d = document.getElementById('settings-drawer'); if (d) d.classList.remove('open'); }")
        await asyncio.sleep(0.3)
        other = await page.evaluate("""() => {
          const out = [];
          const sel = '#hud, #mode-bar, #kid-llm-pill, #mic-indicator, #kid-avatar-btn, #cloud-pastille, #log-hud, #persona-panel, #scene-panel';
          document.querySelectorAll(sel + ', ' + sel.split(',').map(s => s.trim()+' *').join(','))
            .forEach(el => {
              if (el.children.length === 0 && el.textContent.trim()) {
                out.push({text: el.textContent.trim(), tag: el.tagName, id: el.id || null, area: 'hud'});
              }
              ['placeholder','title'].forEach(a => {
                const v = el.getAttribute && el.getAttribute(a);
                if (v && v.trim()) out.push({text: v.trim(), tag: el.tagName, attr: a, area: 'hud'});
              });
            });
          return out;
        }""")
        all_strings.extend(other)

        await ctx.close()

    # Filtre : strings qui ressemblent à du français
    seen = set()
    fr_leftover = []
    for s in all_strings:
        t = s['text']
        if t in seen: continue
        seen.add(t)
        if looks_french(t):
            fr_leftover.append(s)

    # Top 50 par longueur
    fr_leftover.sort(key=lambda x: -len(x['text']))
    print(f"Total strings collectés (uniques) : {len(seen)}")
    print(f"Détectés comme FR (UI non traduite en mode EN) : {len(fr_leftover)}")
    print()
    print("=== Top 60 plus longues strings encore FR en mode EN ===")
    for s in fr_leftover[:60]:
        print(f"  [{s.get('tab','hud')}/{s.get('attr', s['tag'])}] {s['text'][:120]}")


if __name__ == '__main__':
    asyncio.run(main())
