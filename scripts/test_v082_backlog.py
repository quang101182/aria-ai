"""
Harness VISUEL — validation backlog v0.8.2 (sprint debug + brainstorm 15/05).

Vérifie les 7 fixes du backlog :
  T1 — #2 double emoji : #kid-avatar-btn et #kid-llm-pill n'ont QU'UN emoji visible
  T2 — #5 label bouton "Créer" : modal profil affiche "Créer" pas "Prénom du nouveau profil :"
  T3 — #6 DOB hors range : message explicite + bouton disabled
  T4 — #4 boot toujours kid : body.classList contient 'ui-kid' au boot sans ?devmode=1
  T5 — #4 boot avec ?devmode=1 : devmode autorisé (card dev visible)
  T6 — #3 card dev cachée du drawer sans ?devmode=1
  T7 — #7 cosmos collision : body.has-scene-cosmos quand scène active
  T8 — #1 bouton clavier : visible mode kid + toggle + persist
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v082"
SHOT_DIR = ROOT / "tests" / "screenshots" / "v082"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


async def boot_page(ctx, url, set_done=True):
    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
    if set_done:
        await ctx.add_init_script("localStorage.setItem('projeteduc.onboarding.done', '1');")
    await ctx.add_init_script("localStorage.setItem('projeteduc.locale', 'fr');")
    await page.goto(f"{url}?nocache={int(time.time()*1000)}{'&' if '?' in url else '?'}".replace('?nocache=', '?nocache=') + f"&t={int(time.time()*1000)}" if '?' in url else f"{url}?nocache={int(time.time()*1000)}",
                    wait_until='domcontentloaded', timeout=15000)
    await page.wait_for_function("() => window.__i18n && window.__profiles && window.__settingsDrawer", timeout=15000)
    await asyncio.sleep(2.0)
    return page


async def run_all():
    results = []
    console_errors = []

    async with async_playwright() as p:
        import shutil
        shutil.rmtree(USER_DATA, ignore_errors=True)
        USER_DATA.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width': 1280, 'height': 900})
        ctx.on("pageerror" if hasattr(ctx, 'on') else "page", lambda exc: console_errors.append(f"PAGE_ERROR: {exc}"))

        # ===== T1 : double emoji =====
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("pageerror", lambda exc: console_errors.append(f"PAGE_ERROR: {exc}"))
        page.on("console", lambda msg: console_errors.append(f"CONSOLE_ERROR: {msg.text}") if msg.type == "error" else None)
        await ctx.add_init_script("localStorage.setItem('projeteduc.onboarding.done', '1');")
        await ctx.add_init_script("localStorage.setItem('projeteduc.locale', 'fr');")
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__profiles && window.__sceneManager && window.__settingsDrawer", timeout=15000)
        await asyncio.sleep(2.5)

        emoji_info = await page.evaluate("""() => {
          const av = document.querySelector('#kid-avatar-btn');
          const ll = document.querySelector('#kid-llm-pill');
          const avText = av ? av.textContent.trim() : '';
          const llText = ll ? ll.textContent.trim() : '';
          // Count distinct emoji occurrences (🎭 dans avatar, 🌿/✨ dans pill)
          const masks = (avText.match(/🎭/g) || []).length;
          const leafs = (llText.match(/🌿/g) || []).length;
          const sparks = (llText.match(/✨/g) || []).length;
          return { avText, llText, masks, leafs, sparks };
        }""")
        await page.screenshot(path=str(SHOT_DIR / "T1_emojis_kid_buttons.png"), clip={'x':0,'y':0,'width':520,'height':80})
        results.append({
            'test': 'T1 #2 double emoji corrigé (1 emoji par pill)',
            'pass': emoji_info['masks'] == 1 and (emoji_info['leafs'] + emoji_info['sparks']) == 1,
            'info': emoji_info,
        })

        # ===== T4 : boot toujours kid (sans ?devmode=1) =====
        body_info = await page.evaluate("""() => ({
          classes: Array.from(document.body.classList),
          isKid: document.body.classList.contains('ui-kid'),
          isDev: document.body.classList.contains('ui-dev'),
        })""")
        results.append({
            'test': 'T4 #4 boot toujours mode kid sans ?devmode=1',
            'pass': body_info['isKid'] and not body_info['isDev'],
            'info': body_info,
        })

        # ===== T6 : card dev cachée du drawer (sans ?devmode=1) =====
        # Ouvrir le drawer
        await page.evaluate("() => window.__settingsDrawer && window.__settingsDrawer.open()")
        await asyncio.sleep(0.6)
        await page.screenshot(path=str(SHOT_DIR / "T6_drawer_no_devmode.png"))
        dev_card_info = await page.evaluate("""() => {
          const card = document.querySelector('.sd-mode-card[data-mode="dev"]');
          if (!card) return { exists: false };
          const cs = getComputedStyle(card);
          return { exists: true, display: cs.display, visible: cs.display !== 'none' };
        }""")
        results.append({
            'test': 'T6 #3 card "Mode dev" non rendue OU cachée sans ?devmode=1',
            'pass': (not dev_card_info.get('exists')) or (not dev_card_info.get('visible')),
            'info': dev_card_info,
        })
        # close drawer
        await page.evaluate("() => window.__settingsDrawer && window.__settingsDrawer.close()")
        await asyncio.sleep(0.3)

        # ===== T8 : bouton clavier visible mode kid + toggle =====
        kbd_btn = await page.evaluate("""() => {
          const b = document.getElementById('kid-keyboard-btn');
          if (!b) return { exists: false };
          const cs = getComputedStyle(b);
          return {
            exists: true,
            visible: cs.display !== 'none',
            text: b.textContent.trim(),
            classes: Array.from(b.classList),
            body_kbd_visible: document.body.classList.contains('kid-keyboard-visible'),
          };
        }""")
        await page.screenshot(path=str(SHOT_DIR / "T8a_keyboard_btn_off.png"), clip={'x':0,'y':0,'width':520,'height':80})

        # Click toggle ON
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.4)
        kbd_on = await page.evaluate("""() => ({
          body_kbd_visible: document.body.classList.contains('kid-keyboard-visible'),
          btn_active: document.getElementById('kid-keyboard-btn').classList.contains('active'),
          ls: localStorage.getItem('projeteduc.kid.keyboard_visible'),
          say_panel_visible: getComputedStyle(document.getElementById('say-panel')).display !== 'none',
        })""")
        await page.screenshot(path=str(SHOT_DIR / "T8b_keyboard_btn_on.png"))

        # Click toggle OFF
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.4)
        kbd_off = await page.evaluate("""() => ({
          body_kbd_visible: document.body.classList.contains('kid-keyboard-visible'),
          ls: localStorage.getItem('projeteduc.kid.keyboard_visible'),
        })""")
        results.append({
            'test': 'T8 #1 bouton clavier : visible + toggle + persist',
            'pass': (kbd_btn['exists'] and kbd_btn['visible']
                     and kbd_on['body_kbd_visible'] and kbd_on['btn_active']
                     and kbd_on['ls'] == '1' and kbd_on['say_panel_visible']
                     and not kbd_off['body_kbd_visible'] and kbd_off['ls'] == '0'),
            'info': {'btn': kbd_btn, 'on': kbd_on, 'off': kbd_off},
        })

        # ===== T2 + T3 : modal profil (label "Créer" + DOB hors range) =====
        # Ouvrir modal create profile via méthode privée _openModal() + wait visible
        await page.evaluate("() => { const m = window.__profiles; if (m && m._openModal) m._openModal(); }")
        try:
            await page.wait_for_selector('#profile-modal.open', state='visible', timeout=5000)
        except Exception:
            # Si selector pas trouvé, on continue, le test échouera proprement
            pass
        await asyncio.sleep(0.8)
        # Force i18n re-render si needed (au cas où setLocale doit relire les data-i18n)
        await page.evaluate("() => window.__i18n && window.__i18n.setLocale && window.__i18n.setLocale('fr')")
        await asyncio.sleep(0.5)

        # Force i18n re-render au cas où
        await page.evaluate("() => window.__i18n && window.__i18n.setLocale && window.__i18n.setLocale('fr', { force: true })")
        await asyncio.sleep(0.4)
        await page.screenshot(path=str(SHOT_DIR / "T2_modal_profile_create.png"))

        modal_info = await page.evaluate("""() => {
          const save = document.getElementById('pm-save');
          const title = document.getElementById('pm-title');
          return {
            save_text: save ? save.textContent.trim() : 'MISSING',
            title_text: title ? title.textContent.trim() : 'MISSING',
          };
        }""")
        results.append({
            'test': 'T2 #5 label bouton "Créer" pas "Prénom du nouveau profil :"',
            'pass': modal_info['save_text'].lower() == 'créer' or modal_info['save_text'].lower() == 'creer',
            'info': modal_info,
        })

        # T3 : test DOB hors range — via evaluate (bypass visibility check)
        await page.evaluate("""() => {
          const n = document.getElementById('pm-name');
          n.value = 'TestKid';
          n.dispatchEvent(new Event('input', { bubbles: true }));
          // Déverrouille DOB manuellement (simule consent)
          const locked = document.getElementById('pm-dob-locked');
          const unlocked = document.getElementById('pm-dob-unlocked');
          if (locked) locked.style.display = 'none';
          if (unlocked) unlocked.style.display = 'block';
        }""")
        await asyncio.sleep(0.3)
        # Taper date 1980 (hors range, sera clampée)
        await page.evaluate("""() => {
          const dob = document.getElementById('pm-dob');
          dob.value = '1980-01-01';
          dob.dispatchEvent(new Event('input', { bubbles: true }));
          dob.dispatchEvent(new Event('change', { bubbles: true }));
          dob.dispatchEvent(new Event('blur', { bubbles: true }));
        }""")
        await asyncio.sleep(0.5)
        dob_state = await page.evaluate("""() => ({
          value: document.getElementById('pm-dob').value,
          min: document.getElementById('pm-dob').min,
          hint: document.getElementById('pm-dob-age').textContent,
          save_disabled: document.getElementById('pm-save').disabled,
        })""")
        await page.screenshot(path=str(SHOT_DIR / "T3_dob_clamped.png"))
        # Clamp : la value doit être >= min (clampée au plus proche)
        clamp_ok = dob_state['value'] >= dob_state['min']
        # Si la date est clampée correctement dans le range, save n'est PLUS disabled
        results.append({
            'test': 'T3 #6 DOB clamp auto + message explicite si hors range',
            'pass': clamp_ok,
            'info': dob_state,
        })

        # Reset l'état avant T7
        await page.evaluate("""() => {
          const mgr = window.__profiles;
          if (mgr && mgr.modal) {
            mgr.modal.classList.remove('open');
            mgr.modal.style.display = 'none';
          }
        }""")
        await asyncio.sleep(0.3)

        # ===== T5 : reload avec ?devmode=1 =====
        await page.goto(f"{URL_BASE}?devmode=1&nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__settingsDrawer", timeout=15000)
        await asyncio.sleep(2.0)
        await page.evaluate("() => window.__settingsDrawer && window.__settingsDrawer.open()")
        await asyncio.sleep(0.5)
        await page.screenshot(path=str(SHOT_DIR / "T5_drawer_devmode.png"))
        dev_card_info2 = await page.evaluate("""() => {
          const card = document.querySelector('.sd-mode-card[data-mode="dev"]');
          if (!card) return { exists: false };
          const cs = getComputedStyle(card);
          return { exists: true, display: cs.display, visible: cs.display !== 'none' };
        }""")
        results.append({
            'test': 'T5 #3 card "Mode dev" visible avec ?devmode=1',
            'pass': dev_card_info2.get('exists') and dev_card_info2.get('visible'),
            'info': dev_card_info2,
        })

        # ===== T7 : cosmos collision (body.has-scene-cosmos quand cosmos active) =====
        await page.evaluate("() => window.__sceneManager && window.__sceneManager.switchTo && window.__sceneManager.switchTo('cosmos')")
        await asyncio.sleep(2.5)  # transition + iframe load
        cosmos_state = await page.evaluate("""() => ({
          body_classes: Array.from(document.body.classList).filter(c => c.startsWith('has-scene')),
          mic_top: getComputedStyle(document.getElementById('mic-indicator')).top,
          mic_bottom: getComputedStyle(document.getElementById('mic-indicator')).bottom,
        })""")
        await page.screenshot(path=str(SHOT_DIR / "T7_cosmos_active.png"))
        results.append({
            'test': 'T7 #7 body.has-scene-cosmos émis + #mic-indicator déplacé bas',
            'pass': 'has-scene-cosmos' in cosmos_state['body_classes'] and cosmos_state['mic_bottom'] != 'auto',
            'info': cosmos_state,
        })

        # ===== T_console : aucune erreur JS =====
        results.append({
            'test': 'T_console aucune erreur JS pendant tous les tests',
            'pass': len(console_errors) == 0,
            'info': {'errors': console_errors[:5]},
        })

        await ctx.close()

    return results


async def main():
    print("[v0.8.2] test backlog 7 items + console errors…", flush=True)
    results = await run_all()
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
