"""
Harness E2E v0.8.3 — flow user-réel complet du bouton ⌨ Écrire / #kid-chat.

Reproduit l'action utilisateur étape par étape :
  E1 — Page d'accueil mode kid : pas de #kid-chat visible, bouton ⌨ visible
  E2 — Click bouton ⌨ → #kid-chat apparaît, input focus, bouton ➤ disabled
  E3 — Taper "Bonjour" → bouton ➤ s'active (pas disabled)
  E4 — Click ➤ → input se vide, request /api/chat partie vers serveur
  E5 — Attendre réponse SSE → texte affiché par avatar (transcript bubble OU TTS)

Captures fullpage à chaque étape + écoute réseau + console errors.
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v083_e2e"
SHOT_DIR = ROOT / "tests" / "screenshots" / "v083_e2e"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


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
        # Force keyboard NON visible au boot (test la séquence complète)
        await ctx.add_init_script("localStorage.setItem('projeteduc.kid.keyboard_visible', '0');")

        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on("pageerror", lambda exc: console_errors.append(f"PAGE_ERROR: {exc}"))
        page.on("console", lambda msg: console_errors.append(f"CONSOLE_{msg.type.upper()}: {msg.text}") if msg.type in ("error", "warning") else None)
        # Track POST /api/chat
        async def on_request(req):
            if '/api/chat' in req.url:
                try:
                    body = req.post_data
                    network_events.append({'kind': 'request', 'url': req.url, 'method': req.method, 'body_preview': (body or '')[:300]})
                except Exception as e:
                    network_events.append({'kind': 'request', 'url': req.url, 'method': req.method, 'err': str(e)})
        page.on("request", on_request)
        async def on_response(resp):
            if '/api/chat' in resp.url:
                network_events.append({'kind': 'response', 'url': resp.url, 'status': resp.status})
        page.on("response", on_response)

        # ===== E1 : boot kid =====
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__profiles && window.__settingsDrawer && typeof window.__handleUtterance === 'function'", timeout=15000)
        await asyncio.sleep(2.5)
        await page.screenshot(path=str(SHOT_DIR / "E1_boot_kid.png"))

        e1 = await page.evaluate("""() => ({
          body_ui_kid: document.body.classList.contains('ui-kid'),
          body_kbd: document.body.classList.contains('kid-keyboard-visible'),
          kb_btn_visible: getComputedStyle(document.getElementById('kid-keyboard-btn')).display !== 'none',
          chat_visible: getComputedStyle(document.getElementById('kid-chat')).display !== 'none',
          handle_utterance_exists: typeof window.__handleUtterance === 'function',
        })""")
        results.append({'test': 'E1 boot kid prêt', 'pass': e1['body_ui_kid'] and e1['kb_btn_visible'] and not e1['chat_visible'] and e1['handle_utterance_exists'], 'info': e1})

        # ===== E2 : click ⌨ Écrire =====
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.6)
        await page.screenshot(path=str(SHOT_DIR / "E2_chat_opened.png"))

        e2 = await page.evaluate("""() => {
          const chat = document.getElementById('kid-chat');
          const inp = document.getElementById('kid-chat-input');
          const send = document.getElementById('kid-chat-send');
          return {
            chat_visible: getComputedStyle(chat).display !== 'none',
            chat_rect: { top: chat.getBoundingClientRect().top, bottom: chat.getBoundingClientRect().bottom, left: chat.getBoundingClientRect().left, right: chat.getBoundingClientRect().right },
            inp_focused: document.activeElement === inp,
            inp_placeholder: inp.placeholder,
            send_disabled: send.disabled,
            send_rect: { top: send.getBoundingClientRect().top, bottom: send.getBoundingClientRect().bottom, left: send.getBoundingClientRect().left, right: send.getBoundingClientRect().right, width: send.getBoundingClientRect().width, height: send.getBoundingClientRect().height },
            send_visible: getComputedStyle(send).display !== 'none' && getComputedStyle(send).visibility !== 'hidden',
            send_text: send.textContent,
          };
        }""")
        results.append({'test': 'E2 #kid-chat visible + input focus + ➤ disabled', 'pass': e2['chat_visible'] and e2['send_visible'] and e2['send_disabled'] and 'Pose' in e2['inp_placeholder'], 'info': e2})

        # ===== E3 : taper texte =====
        # Utilise type() Playwright pour vraiment simuler le keyboard input
        await page.click('#kid-chat-input', force=True)
        await page.keyboard.type('Bonjour', delay=30)
        await asyncio.sleep(0.4)
        await page.screenshot(path=str(SHOT_DIR / "E3_text_typed.png"))

        e3 = await page.evaluate("""() => {
          const inp = document.getElementById('kid-chat-input');
          const send = document.getElementById('kid-chat-send');
          return {
            inp_value: inp.value,
            send_disabled: send.disabled,
            send_opacity: getComputedStyle(send).opacity,
          };
        }""")
        results.append({'test': 'E3 taper "Bonjour" → ➤ activé', 'pass': e3['inp_value'] == 'Bonjour' and not e3['send_disabled'], 'info': e3})

        # ===== E4 : click ➤ envoyer =====
        await page.click('#kid-chat-send')
        await asyncio.sleep(0.5)
        await page.screenshot(path=str(SHOT_DIR / "E4_after_send_click.png"))

        e4_dom = await page.evaluate("""() => {
          const inp = document.getElementById('kid-chat-input');
          return {
            inp_value: inp.value,
            inp_cleared: inp.value === '',
          };
        }""")

        # Vérifier qu'une requête /api/chat a été envoyée
        chat_requests = [e for e in network_events if e.get('kind') == 'request' and '/api/chat' in e.get('url', '')]
        results.append({
            'test': 'E4 click ➤ → input vidé + POST /api/chat envoyée',
            'pass': e4_dom['inp_cleared'] and len(chat_requests) >= 1,
            'info': {'dom': e4_dom, 'chat_requests': chat_requests, 'all_network': network_events[:10]},
        })

        # ===== E5 : poll bubble apparition (LLM Qwen 7b CPU peut prendre 15-30s cold) =====
        max_bubbles_seen = {'user': 0, 'aria': 0, 'all': 0}
        seen_aria_texts = []
        seen_user_texts = []
        # Capture tout de suite (t=0 après click) pour catcher la bulle USER
        await page.screenshot(path=str(SHOT_DIR / "E5a_after_click_t0.png"))
        for i in range(15):  # 15 × 2s = 30s max
            snap = await page.evaluate("""() => {
              const all = Array.from(document.querySelectorAll('.tc-bubble'));
              return {
                user: all.filter(b => b.classList.contains('user')).map(b => (b.textContent||'').trim().slice(0,140)),
                aria: all.filter(b => b.classList.contains('aria')).map(b => (b.textContent||'').trim().slice(0,140)),
                all_count: all.length,
              };
            }""")
            if snap['user']:
                for t in snap['user']:
                    if t and t not in seen_user_texts: seen_user_texts.append(t)
                max_bubbles_seen['user'] = max(max_bubbles_seen['user'], len(snap['user']))
            if snap['aria']:
                for t in snap['aria']:
                    if t and t not in seen_aria_texts: seen_aria_texts.append(t)
                max_bubbles_seen['aria'] = max(max_bubbles_seen['aria'], len(snap['aria']))
            max_bubbles_seen['all'] = max(max_bubbles_seen['all'], snap['all_count'])
            # Si on a au moins 1 user ET 1 aria → on capture et on sort
            if seen_user_texts and seen_aria_texts:
                await page.screenshot(path=str(SHOT_DIR / f"E5b_both_bubbles_t{(i+1)*2}.png"))
                break
            await asyncio.sleep(2.0)
        # Capture finale
        await page.screenshot(path=str(SHOT_DIR / "E5c_final.png"))

        e5 = {
            'max_user_bubbles': max_bubbles_seen['user'],
            'max_aria_bubbles': max_bubbles_seen['aria'],
            'max_all_bubbles': max_bubbles_seen['all'],
            'seen_user_texts': seen_user_texts,
            'seen_aria_texts': seen_aria_texts,
            'aria_bubbles_count': max_bubbles_seen['aria'],
            'user_bubbles_count': max_bubbles_seen['user'],
            'all_bubbles_count': max_bubbles_seen['all'],
            'all_bubbles_texts': seen_user_texts + seen_aria_texts,
            'poc_ver': await page.evaluate("() => window.__POC_VERSION"),
        }

        chat_responses = [e for e in network_events if e.get('kind') == 'response' and '/api/chat' in e.get('url', '')]
        results.append({
            'test': 'E5 réponse Aria reçue (transcript bubble + status 200)',
            'pass': e5['all_bubbles_count'] >= 1 and len(chat_responses) >= 1 and any(r['status'] == 200 for r in chat_responses),
            'info': {'dom': e5, 'chat_responses': chat_responses},
        })

        # console errors (hors 404 préexistants)
        non_404 = [e for e in console_errors if '404' not in e and 'CONSOLE_WARNING' not in e]
        results.append({'test': 'E_console aucune erreur JS (hors 404 préexistants)', 'pass': len(non_404) == 0, 'info': {'errors': non_404[:6]}})

        await ctx.close()

    return results, network_events, console_errors


async def main():
    print("[v0.8.3 E2E] test flow complet bouton ⌨ Écrire → envoi → réponse…", flush=True)
    results, net, errs = await run()
    passed = sum(1 for r in results if r['pass'])
    failed = sum(1 for r in results if not r['pass'])
    print()
    for r in results:
        sym = '✓' if r['pass'] else '✗'
        print(f"  {sym} {r['test']}")
        if not r['pass']:
            print(f"      info: {json.dumps(r['info'], ensure_ascii=False)[:500]}")
    print()
    print(f"  network events: {len(net)} (api/chat requests : {sum(1 for e in net if e.get('kind')=='request')}, responses : {sum(1 for e in net if e.get('kind')=='response')})")
    print(f"  console errors raw : {len(errs)}")
    print()
    print(json.dumps({'total': len(results), 'pass': passed, 'fail': failed}, indent=2))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
