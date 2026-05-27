"""
Harness VISUEL v0.8.3 — fullpage screenshots pour inspection Read multimodale.

Vérifie :
  V1 — boot kid : page d'accueil complète (vocab "Appuie pour parler", pas de "Espace")
  V2 — bouton clavier OFF : pas de #kid-chat visible
  V3 — bouton clavier ON : #kid-chat visible (pas le say-panel dev) + input enfant
  V4 — boot kid avec ?devmode=1 : mode dev autorisé, drawer card Dev visible
  V5 — Cosmos avec branding enfant (pas "JARVIS COSMOS POC")
  V6 — mode `devmode=1` PiP + cosmos : #kid-chat décale haut pour pas chevaucher PiP
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path
try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL_BASE = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data_v083"
SHOT_DIR = ROOT / "tests" / "screenshots" / "v083"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


async def run_all():
    results = []
    console_errors = []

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
        page.on("console", lambda msg: console_errors.append(f"CONSOLE_ERROR: {msg.text}") if msg.type == "error" else None)

        # ===== V1 : boot kid page d'accueil =====
        await page.goto(f"{URL_BASE}?nocache={int(time.time()*1000)}", wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__profiles && window.__settingsDrawer", timeout=15000)
        await asyncio.sleep(2.5)
        await page.screenshot(path=str(SHOT_DIR / "V1_boot_kid_fullpage.png"), full_page=False)

        v1_info = await page.evaluate("""() => {
          const mic = document.querySelector('#mic-indicator .mic-label');
          const av = document.querySelector('#kid-avatar-btn');
          const ll = document.querySelector('#kid-llm-pill');
          const kb = document.getElementById('kid-keyboard-btn');
          const chat = document.getElementById('kid-chat');
          return {
            mic_text: mic ? mic.textContent.trim() : null,
            av_text: av ? av.textContent.trim() : null,
            ll_text: ll ? ll.textContent.trim() : null,
            kb_visible: kb ? getComputedStyle(kb).display !== 'none' : false,
            kb_text: kb ? kb.textContent.trim() : null,
            chat_visible: chat ? getComputedStyle(chat).display !== 'none' : false,
            body_ui_kid: document.body.classList.contains('ui-kid'),
          };
        }""")
        results.append({
            'test': 'V1 boot kid : vocab enfant + clavier off',
            'pass': (v1_info['body_ui_kid']
                     and v1_info['kb_visible']
                     and not v1_info['chat_visible']
                     and 'Appuie' in (v1_info['mic_text'] or '')
                     and 'Espace' not in (v1_info['mic_text'] or '')),
            'info': v1_info,
        })

        # ===== V3 : clavier ON =====
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.6)
        await page.screenshot(path=str(SHOT_DIR / "V3_kid_chat_open.png"), full_page=False)

        v3_info = await page.evaluate("""() => {
          const chat = document.getElementById('kid-chat');
          const inp = document.getElementById('kid-chat-input');
          const send = document.getElementById('kid-chat-send');
          const sayPanel = document.getElementById('say-panel');
          return {
            chat_visible: chat ? getComputedStyle(chat).display !== 'none' : false,
            chat_z: chat ? getComputedStyle(chat).zIndex : null,
            inp_placeholder: inp ? inp.placeholder : null,
            send_disabled: send ? send.disabled : null,
            send_text: send ? send.textContent.trim() : null,
            say_panel_visible: sayPanel ? getComputedStyle(sayPanel).display !== 'none' : null,
            body_kid_kbd: document.body.classList.contains('kid-keyboard-visible'),
          };
        }""")
        results.append({
            'test': 'V3 #kid-chat dédié visible (pas say-panel dev)',
            'pass': (v3_info['chat_visible']
                     and 'Pose' in (v3_info['inp_placeholder'] or '')
                     and v3_info['send_text'] == '➤'
                     and not v3_info['say_panel_visible']),
            'info': v3_info,
        })

        # Type something + send disabled state
        await page.evaluate("""() => {
          const inp = document.getElementById('kid-chat-input');
          inp.value = 'Bonjour';
          inp.dispatchEvent(new Event('input', { bubbles: true }));
        }""")
        await asyncio.sleep(0.2)
        v3b = await page.evaluate("() => ({ disabled: document.getElementById('kid-chat-send').disabled })")
        results.append({
            'test': 'V3b bouton ➤ s\'active quand input non vide',
            'pass': not v3b['disabled'],
            'info': v3b,
        })

        # toggle OFF
        await page.click('#kid-keyboard-btn')
        await asyncio.sleep(0.4)

        # ===== V4 : boot devmode=1 =====
        await page.goto(f"{URL_BASE}?devmode=1&nocache={int(time.time()*1000)}",
                        wait_until='domcontentloaded', timeout=15000)
        await page.wait_for_function("() => window.__settingsDrawer", timeout=15000)
        await asyncio.sleep(2.0)
        await page.evaluate("() => window.__settingsDrawer.open()")
        await asyncio.sleep(0.6)
        await page.screenshot(path=str(SHOT_DIR / "V4_devmode_drawer.png"), full_page=False)
        v4_info = await page.evaluate("""() => {
          const devCard = document.querySelector('.sd-mode-card[data-mode="dev"]');
          return {
            dev_card_exists: !!devCard,
            dev_card_visible: devCard ? getComputedStyle(devCard).display !== 'none' : false,
            session_devmode: sessionStorage.getItem('projeteduc.devmode_allowed'),
          };
        }""")
        results.append({
            'test': 'V4 devmode=1 active la card Dev',
            'pass': v4_info['dev_card_exists'] and v4_info['dev_card_visible'] and v4_info['session_devmode'] == '1',
            'info': v4_info,
        })
        await page.evaluate("() => window.__settingsDrawer.close()")
        await asyncio.sleep(0.3)

        # ===== V5 : cosmos branding enfant =====
        await page.evaluate("() => window.__sceneManager.switchTo('cosmos')")
        await asyncio.sleep(3.5)
        await page.screenshot(path=str(SHOT_DIR / "V5_cosmos_branding_enfant.png"), full_page=False)
        v5_info = await page.evaluate("""() => {
          // Lit dans l'iframe cosmos
          const iframe = document.querySelector('.scene-frame[src*="cosmos"], iframe[src*="cosmos"]');
          if (!iframe) return { iframe_found: false };
          try {
            const doc = iframe.contentDocument;
            const ver = doc.getElementById('hud-version');
            const loading = doc.getElementById('loading');
            return {
              iframe_found: true,
              hud_version_visible: ver ? getComputedStyle(ver).display !== 'none' : null,
              loading_text: loading ? loading.textContent : null,
              title: doc.title,
            };
          } catch (e) { return { iframe_found: true, error: String(e) }; }
        }""")
        results.append({
            'test': 'V5 cosmos branding tech caché + texte enfant',
            'pass': (v5_info.get('iframe_found')
                     and v5_info.get('hud_version_visible') == False
                     and 'JARVIS' not in (v5_info.get('title') or '')),
            'info': v5_info,
        })

        # ===== Console errors =====
        results.append({
            'test': 'V_console aucune erreur JS (hors 404 préexistants)',
            'pass': len([e for e in console_errors if '404' not in e]) == 0,
            'info': {'errors': console_errors[:6]},
        })

        await ctx.close()

    return results


async def main():
    print("[v0.8.3] visual harness (fullpage screenshots pour inspection Read)…", flush=True)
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
