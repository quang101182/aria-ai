"""
Harness COPPA / GDPR-K v0.8.0 — vérifie le flow conformité bout-en-bout.

Pour chaque locale :
  T1 : onboarding step 3 mentionne RGPD/COPPA/privacy
  T2 : modal création profil affiche DOB comme OPTIONNELLE + bouton "Ajouter date" verrouillé
  T3 : click "Ajouter date" → modal consentement parental affichée avec checkbox + texte légal
  T4 : checkbox cochée → bouton "Donner consentement" actif
  T5 : consentement donné → log audit window.__consentLog.list() contient 'dob_collection'
  T6 : drawer tab About contient section Privacy & RGPD avec texte traduit
  T7 : ConsentLog.purge() vide les logs (droit à l'oubli)

Screenshots dans tests/screenshots/coppa_v080/
"""
from __future__ import annotations
import asyncio, json, re, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_coppa"
SHOT_DIR = ROOT / "tests" / "screenshots" / "coppa_v080"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

LOCALES = ['fr', 'en', 'es', 'pt', 'de', 'it']


async def test_locale(loc):
    async with async_playwright() as p:
        import shutil
        ud = USER_DATA / loc
        shutil.rmtree(ud, ignore_errors=True)
        ud.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ud), headless=True,
            viewport={'width':1280,'height':900})
        await ctx.add_init_script(f"localStorage.setItem('projeteduc.locale', '{loc}');")
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__i18n && window.__onboarding && window.__consentLog", timeout=15000)
        await asyncio.sleep(2.5)

        results = {}

        # === T1 : onboarding step 3 mention RGPD ===
        # Aller à l'étape 3 (l'onboarding s'est auto-ouvert au boot, on saute aux step 2 (index 2 = étape 3))
        await page.evaluate("() => { window.__onboarding._step = 2; window.__onboarding._render(); }")
        await asyncio.sleep(0.5)
        ob = await page.evaluate("""() => ({
          title: (document.getElementById('ob-title') || {}).textContent || '',
          desc: (document.getElementById('ob-desc') || {}).textContent || '',
        })""")
        await page.screenshot(path=str(SHOT_DIR / f"step3_{loc}.png"), clip={'x':280,'y':140,'width':720,'height':600})
        # Le texte doit mentionner RGPD/COPPA ou télémétrie
        rgpd_words = ['RGPD', 'GDPR', 'COPPA', 'DSGVO', 'télémétrie', 'telemetry', 'telemetría', 'telemetria', 'Telemetrie']
        results['T1_rgpd_mention'] = any(w.lower() in ob['desc'].lower() for w in rgpd_words)

        # Close onboarding pour la suite
        await page.evaluate("() => window.__onboarding.close(true)")
        await asyncio.sleep(0.3)

        # === T2 : modal création profil avec DOB optionnelle ===
        await page.evaluate("() => window.__profileUI._openModal()")
        await asyncio.sleep(0.5)
        modalInfo = await page.evaluate("""() => {
          const dobLocked = document.getElementById('pm-dob-locked');
          const dobUnlocked = document.getElementById('pm-dob-unlocked');
          const unlockBtn = document.getElementById('pm-dob-unlock');
          const saveBtn = document.getElementById('pm-save');
          return {
            dobLockedVisible: dobLocked && window.getComputedStyle(dobLocked).display !== 'none',
            dobUnlockedHidden: dobUnlocked && window.getComputedStyle(dobUnlocked).display === 'none',
            unlockBtnText: (unlockBtn || {}).textContent || '',
            saveDisabled: saveBtn && saveBtn.disabled,
          };
        }""")
        results['T2_dob_optional'] = (modalInfo['dobLockedVisible']
                                      and modalInfo['dobUnlockedHidden']
                                      and modalInfo['saveDisabled']  # car name pas rempli
                                      and len(modalInfo['unlockBtnText']) > 3)

        # Remplir name → Save doit s'activer SANS DOB
        await page.fill('#pm-name', 'Test')
        await asyncio.sleep(0.3)
        saveActiveWithoutDob = await page.evaluate("() => !document.getElementById('pm-save').disabled")
        results['T2b_save_active_no_dob'] = saveActiveWithoutDob

        # Screenshot modal
        await page.screenshot(path=str(SHOT_DIR / f"modal_create_{loc}.png"), clip={'x':280,'y':100,'width':720,'height':600})

        # === T3 : click "Ajouter date" → modal consentement ===
        await page.click('#pm-dob-unlock')
        await asyncio.sleep(0.4)
        consentInfo = await page.evaluate("""() => {
          const m = document.getElementById('consent-modal');
          const txt = m ? m.textContent : '';
          return {
            visible: m && window.getComputedStyle(m).display !== 'none',
            hasCheckbox: !!document.getElementById('consent-checkbox'),
            hasOkBtn: !!document.getElementById('consent-ok'),
            okDisabled: document.getElementById('consent-ok').disabled,
            textPreview: txt.slice(0, 200),
          };
        }""")
        results['T3_consent_modal_shown'] = (consentInfo['visible']
                                              and consentInfo['hasCheckbox']
                                              and consentInfo['hasOkBtn']
                                              and consentInfo['okDisabled'])

        await page.screenshot(path=str(SHOT_DIR / f"consent_modal_{loc}.png"))

        # === T4 : checkbox cochée → bouton actif ===
        await page.click('#consent-checkbox')
        await asyncio.sleep(0.2)
        okActive = await page.evaluate("() => !document.getElementById('consent-ok').disabled")
        results['T4_checkbox_enables_btn'] = okActive

        # === T5 : consentement → log audit ===
        await page.click('#consent-ok')
        await asyncio.sleep(0.4)
        logsAfter = await page.evaluate("() => window.__consentLog.list()")
        results['T5_consent_logged'] = any(e['type'] == 'dob_collection' for e in logsAfter)
        results['T5_log_has_locale'] = logsAfter and logsAfter[0].get('locale') == loc
        results['T5_log_has_version'] = logsAfter and logsAfter[0].get('version') == '1.0'

        # DOB doit être unlocked
        unlockedNow = await page.evaluate("""() => ({
          dobLockedHidden: window.getComputedStyle(document.getElementById('pm-dob-locked')).display === 'none',
          dobUnlockedVisible: window.getComputedStyle(document.getElementById('pm-dob-unlocked')).display !== 'none',
        })""")
        results['T5b_dob_unlocked'] = unlockedNow['dobLockedHidden'] and unlockedNow['dobUnlockedVisible']

        # Cancel modal profile
        await page.click('#pm-cancel')
        await asyncio.sleep(0.3)

        # === T6 : Privacy section dans drawer About ===
        await page.click('#settings-toggle')
        await asyncio.sleep(0.4)
        await page.click(".sd-tab[data-tab='about']")
        await asyncio.sleep(0.4)
        privacyInfo = await page.evaluate("""() => {
          const panel = document.querySelector(".sd-tab-panel[data-panel='about']");
          if (!panel) return null;
          const sections = Array.from(panel.querySelectorAll('.sd-section-title')).map(s => s.textContent);
          return { sections };
        }""")
        rgpd_terms = ['confidentialité', 'privacy', 'privacidad', 'privacidade', 'datenschutz', 'rgpd', 'gdpr', 'dsgvo']
        results['T6_privacy_section'] = privacyInfo and any(any(w.lower() in s.lower() for w in rgpd_terms) for s in privacyInfo['sections'])

        await page.screenshot(path=str(SHOT_DIR / f"about_privacy_{loc}.png"))

        # === T7 : purge logs (droit à l'oubli) ===
        await page.evaluate("() => window.__consentLog.purge()")
        logsAfterPurge = await page.evaluate("() => window.__consentLog.list()")
        results['T7_purge_clears'] = len(logsAfterPurge) == 0

        await ctx.close()

        passed = all(results.values())
        return {'locale': loc, 'results': results, 'pass': passed}


async def main():
    out = []
    for loc in LOCALES:
        print(f"[coppa] {loc}…", flush=True)
        r = await test_locale(loc)
        out.append(r)
        sym = '✓' if r['pass'] else '✗'
        fails = [k for k, v in r['results'].items() if not v]
        print(f"  {sym} {loc} : {len(r['results'])-len(fails)}/{len(r['results'])} {' FAIL=' + str(fails) if fails else ''}")

    summary = {'total_locales': len(out), 'pass': sum(1 for r in out if r['pass']), 'fail': sum(1 for r in out if not r['pass'])}
    print()
    print(json.dumps(summary, indent=2))
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
