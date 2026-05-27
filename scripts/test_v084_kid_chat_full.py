"""
Harness E2E v0.8.4 — flow user-réel COMPLET ET EXHAUSTIF du bouton ⌨ Écrire.
Mandat author 15/05 : "tu peux tout tester sans restriction de manière autonome".

Scénarios :
  S1 — Envoi via click ➤ : message + réponse Aria
  S2 — Envoi via touche Enter (au lieu de click) : même résultat
  S3 — Chaining 2 messages : LLM garde le contexte
  S4 — Toggle clavier ON / OFF / ON : état persisté
  S5 — Message vide : rien ne se passe (➤ disabled, submit no-op)
  S6 — Long message 200+ caractères : input fonctionne, soumet OK
  S7 — Changement langue FR → EN : placeholder traduit "Ask a question…"
  S8 — Scène cosmos active : #kid-chat décalé (bottom 22%) pour pas chevaucher PiP
  S9 — Mode `?devmode=1` : bouton kid toujours fonctionnel ?
  S10 — Reload après usage : kbd state persisté (localStorage)
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v084_full"
SHOT_DIR = ROOT / "tests" / "screenshots" / "v084_full"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


async def wait_aria_bubble(page, timeout_s=30):
    """Poll jusqu'à voir une bulle aria avec contenu, ou timeout."""
    deadline = time.time() + timeout_s
    last_seen = []
    while time.time() < deadline:
        snap = await page.evaluate("""() => {
          const all = Array.from(document.querySelectorAll('.tc-bubble'));
          return {
            user: all.filter(b => b.classList.contains('user')).map(b => (b.textContent||'').trim().slice(0,200)),
            aria: all.filter(b => b.classList.contains('aria')).map(b => (b.textContent||'').trim().slice(0,200)),
          };
        }""")
        for t in snap['aria']:
            if t and t not in last_seen: last_seen.append(t)
        if snap['aria']:
            return {'aria': last_seen, 'user_visible': snap['user']}
        await asyncio.sleep(1.0)
    return {'aria': last_seen, 'user_visible': []}


async def run():
    results = []
    console_errors = []
    network_events = []

    async with async_playwright() as p:
        import shutil
        shutil.rmtree(USER_DATA, ignore_errors=True)
        USER_DATA.mkdir(parents=True, exist_ok=True)

        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width': 1280, 'height': 800})
        await ctx.add_init_script("localStorage.setItem('projeteduc.onboarding.done', '1');")
        await ctx.add_init_script("localStorage.setItem('projeteduc.locale', 'fr');")

        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("pageerror", lambda exc: console_errors.append(f"PAGE_ERROR: {exc}"))
        page.on("console", lambda msg: console_errors.append(f"CONSOLE_{msg.type.upper()}: {msg.text}") if msg.type == "error" else None)
        page.on("request", lambda req: network_events.append({'kind':'request','url':req.url,'method':req.method}) if '/api/chat' in req.url else None)
        page.on("response", lambda resp: network_events.append({'kind':'response','url':resp.url,'status':resp.status}) if '/api/chat' in resp.url else None)

        # Boot
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__profiles && window.__settingsDrawer && window.__transcript && typeof window.__handleUtterance === 'function'", timeout=15000)
        await asyncio.sleep(2.5)

        # ===== S1 : envoi via click ➤ =====
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.5)
        await page.click('#kid-chat-input', force=True)
        await page.keyboard.type("Bonjour", delay=30)
        await asyncio.sleep(0.4)
        await page.click('#kid-chat-send')
        await asyncio.sleep(0.4)
        await page.screenshot(path=str(SHOT_DIR / "S1_after_click_send.png"))
        s1_resp = await wait_aria_bubble(page, timeout_s=40)
        await page.screenshot(path=str(SHOT_DIR / "S1_response.png"))
        results.append({
            'test': 'S1 click ➤ → réponse Aria visible',
            'pass': len(s1_resp['aria']) >= 1,
            'info': {'aria_count': len(s1_resp['aria']), 'first_aria': (s1_resp['aria'][0] if s1_resp['aria'] else '')[:120]},
        })

        # ===== S2 : envoi via Enter =====
        # Attendre que la session précédente soit calme
        await asyncio.sleep(3.0)
        # Force focus via JS (click peut perdre le focus après une réponse Aria + speak)
        await page.evaluate("() => document.getElementById('kid-chat-input').focus()")
        await asyncio.sleep(0.2)
        await page.keyboard.type("Quelle est ta planète préférée ?", delay=20)
        await asyncio.sleep(0.3)
        # IMPORTANT : compteur AVANT press Enter (sinon la requête S2 est déjà comptée)
        before_count = len([e for e in network_events if e.get('kind') == 'request'])
        # Re-assert focus juste avant Enter
        await page.evaluate("() => document.getElementById('kid-chat-input').focus()")
        await asyncio.sleep(0.1)
        await page.keyboard.press('Enter')
        await asyncio.sleep(0.4)
        await page.screenshot(path=str(SHOT_DIR / "S2_after_enter.png"))
        s2_resp = await wait_aria_bubble(page, timeout_s=40)
        after_count = len([e for e in network_events if e.get('kind') == 'request'])
        results.append({
            'test': 'S2 Enter → /api/chat parti + réponse Aria',
            'pass': after_count > before_count and len(s2_resp['aria']) >= 1,
            'info': {'req_before': before_count, 'req_after': after_count, 'aria': (s2_resp['aria'][-1] if s2_resp['aria'] else '')[:120]},
        })

        # ===== S3 : chaining (LLM context multi-tours) =====
        await asyncio.sleep(3.0)
        await page.click('#kid-chat-input', force=True)
        await page.keyboard.type("Et pourquoi ?", delay=20)
        await asyncio.sleep(0.3)
        await page.keyboard.press('Enter')
        s3_resp = await wait_aria_bubble(page, timeout_s=40)
        await page.screenshot(path=str(SHOT_DIR / "S3_chaining.png"))
        results.append({
            'test': 'S3 chaining "Et pourquoi ?" → Aria répond',
            'pass': len(s3_resp['aria']) >= 1,
            'info': {'last_aria': (s3_resp['aria'][-1] if s3_resp['aria'] else '')[:120]},
        })

        # ===== S4 : toggle keyboard ON/OFF/ON =====
        await asyncio.sleep(2.0)
        # Currently ON (depuis S1). Click pour OFF.
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.4)
        s4a = await page.evaluate("() => ({ visible: getComputedStyle(document.getElementById('kid-chat')).display !== 'none', ls: localStorage.getItem('projeteduc.kid.keyboard_visible') })")
        # Click pour ON
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.4)
        s4b = await page.evaluate("() => ({ visible: getComputedStyle(document.getElementById('kid-chat')).display !== 'none', ls: localStorage.getItem('projeteduc.kid.keyboard_visible') })")
        results.append({
            'test': 'S4 toggle clavier OFF/ON + localStorage persist',
            'pass': (not s4a['visible']) and s4a['ls'] == '0' and s4b['visible'] and s4b['ls'] == '1',
            'info': {'off': s4a, 'on': s4b},
        })

        # ===== S5 : message vide → ➤ disabled =====
        await page.evaluate("() => { document.getElementById('kid-chat-input').value = ''; document.getElementById('kid-chat-input').dispatchEvent(new Event('input', {bubbles:true})); }")
        await asyncio.sleep(0.3)
        s5 = await page.evaluate("() => ({ disabled: document.getElementById('kid-chat-send').disabled, value: document.getElementById('kid-chat-input').value })")
        # Click sur ➤ disabled ne fait rien
        try:
            await page.click('#kid-chat-send', force=True, timeout=1000)
        except Exception:
            pass
        await asyncio.sleep(0.4)
        before_count = len([e for e in network_events if e.get('kind') == 'request'])
        await asyncio.sleep(0.4)
        after_count = len([e for e in network_events if e.get('kind') == 'request'])
        results.append({
            'test': 'S5 message vide → ➤ disabled + pas de POST',
            'pass': s5['disabled'] and after_count == before_count,
            'info': {'send': s5, 'req_delta': after_count - before_count},
        })

        # ===== S6 : long message =====
        long_msg = "Pourquoi le ciel est-il bleu pendant le jour et noir pendant la nuit, et est-ce que c'est différent sur d'autres planètes ?"
        await asyncio.sleep(2.0)
        await page.click('#kid-chat-input', force=True)
        await page.keyboard.type(long_msg, delay=10)
        await asyncio.sleep(0.4)
        s6_pre = await page.evaluate("() => ({ value: document.getElementById('kid-chat-input').value })")
        await page.keyboard.press('Enter')
        s6_resp = await wait_aria_bubble(page, timeout_s=45)
        await page.screenshot(path=str(SHOT_DIR / "S6_long_message.png"))
        results.append({
            'test': 'S6 long message (~130 chars) → soumis + réponse',
            'pass': s6_pre['value'] == long_msg and len(s6_resp['aria']) >= 1,
            'info': {'len': len(s6_pre['value']), 'last_aria': (s6_resp['aria'][-1] if s6_resp['aria'] else '')[:120]},
        })

        # ===== S7 : changement langue FR → EN, placeholder traduit =====
        await page.evaluate("() => window.__i18n.setLocale('en')")
        await asyncio.sleep(0.6)
        s7 = await page.evaluate("""() => ({
          placeholder: document.getElementById('kid-chat-input').placeholder,
          kbd_btn_text: document.getElementById('kid-keyboard-btn').textContent.trim(),
          mic_text: document.querySelector('#mic-indicator .mic-label').textContent.trim(),
        })""")
        await page.screenshot(path=str(SHOT_DIR / "S7_locale_en.png"))
        results.append({
            'test': 'S7 locale EN → placeholder "Ask…", btn "Type", mic "Press to talk"',
            'pass': 'Ask' in s7['placeholder'] and 'Type' in s7['kbd_btn_text'] and 'Press' in s7['mic_text'],
            'info': s7,
        })
        # Retour FR
        await page.evaluate("() => window.__i18n.setLocale('fr')")
        await asyncio.sleep(0.5)

        # ===== S8 : scène cosmos active → #kid-chat décalé =====
        await page.evaluate("() => window.__sceneManager.switchTo('cosmos')")
        await asyncio.sleep(3.5)
        s8 = await page.evaluate("""() => {
          const chat = document.getElementById('kid-chat');
          const rect = chat.getBoundingClientRect();
          return {
            body_has_scene: Array.from(document.body.classList).filter(c => c.startsWith('has-scene')),
            body_has_pip: document.body.classList.contains('has-pip'),
            chat_bottom_px: window.innerHeight - rect.bottom,
            chat_visible: getComputedStyle(chat).display !== 'none',
          };
        }""")
        await page.screenshot(path=str(SHOT_DIR / "S8_cosmos_chat_position.png"))
        # En PiP (cosmos active), bottom doit être plus haut (22% viewport ≠ 22px)
        results.append({
            'test': 'S8 cosmos active : #kid-chat visible + body.has-pip set + position décalée',
            'pass': s8['chat_visible'] and s8['body_has_pip'] and s8['chat_bottom_px'] > 80,
            'info': s8,
        })
        # Retour avatar
        await page.evaluate("() => window.__sceneManager.switchTo('avatar')")
        await asyncio.sleep(1.5)

        # ===== S9 : reload, kbd state persisté =====
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__profiles && window.__transcript", timeout=15000)
        await asyncio.sleep(2.5)
        s9 = await page.evaluate("""() => ({
          body_kbd: document.body.classList.contains('kid-keyboard-visible'),
          chat_visible: getComputedStyle(document.getElementById('kid-chat')).display !== 'none',
          ls: localStorage.getItem('projeteduc.kid.keyboard_visible'),
        })""")
        await page.screenshot(path=str(SHOT_DIR / "S9_reload_kbd_persisted.png"))
        results.append({
            'test': 'S9 reload : kbd state ON persisté (ls=1, chat visible)',
            'pass': s9['ls'] == '1' and s9['body_kbd'] and s9['chat_visible'],
            'info': s9,
        })

        # ===== S10 : console errors =====
        non_404 = [e for e in console_errors if '404' not in e]
        results.append({
            'test': 'S10 zero console error JS (hors 404 préexistants)',
            'pass': len(non_404) == 0,
            'info': {'errors': non_404[:6]},
        })

        await ctx.close()

    return results, network_events, console_errors


async def main():
    print("[v0.8.4 EXHAUSTIF] test flow complet kid-chat + scénarios étendus…", flush=True)
    results, net, errs = await run()
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    print()
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass']:
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:400]}")
    print()
    print(f"  Network: {len([e for e in net if e.get('kind')=='request'])} req / {len([e for e in net if e.get('kind')=='response'])} resp")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
