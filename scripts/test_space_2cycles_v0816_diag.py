"""Diag urgent : author reporte que Space marche 1 fois en cosmos puis bloque.
Vérifie l'hypothèse : dispatchEvent sur document → e.target = document → matches() throw."""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, shutil
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE_SRC = ROOT / ".local" / "browser-profile"
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-diag2"
DEBUG_PORT = 9239
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def copy_profile():
    if PROFILE_TEST.exists():
        shutil.rmtree(PROFILE_TEST, ignore_errors=True); time.sleep(0.4)
    shutil.copytree(PROFILE_SRC, PROFILE_TEST, ignore=shutil.ignore_patterns(
        "Cache", "Code Cache", "GPUCache", "ShaderCache", "BrowserMetrics",
        "BrowserMetrics-spare.pma", "Crashpad", "*.log", "LOG*", "Service Worker"))


async def boot_edge():
    args = [EDGE, f"--remote-debugging-port={DEBUG_PORT}", f"--app={URL}",
            f"--user-data-dir={PROFILE_TEST}", "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate", "--use-fake-ui-for-media-stream",
            "--window-size=1280,800"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(5.0)
    return proc


def kill_edge(proc):
    try:
        proc.terminate()
        for _ in range(20):
            if proc.poll() is not None: break
            time.sleep(0.4)
        if proc.poll() is None: proc.kill()
    except Exception: pass


async def main():
    copy_profile()
    proc = await boot_edge()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            console_logs = []
            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text[:200]}"))
            page.on("pageerror", lambda exc: console_logs.append(f"[PAGEERROR] {str(exc)[:200]}"))
            await asyncio.sleep(6.0)
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
              const ov = document.getElementById('onboarding-overlay');
              if (ov) ov.classList.remove('open');
            }""")
            await asyncio.sleep(0.5)

            # Test 1 : DIRECT — dispatch event sur document (= ce que mon helper fait)
            print("=== TEST 1 : crash check dispatch sur document ===")
            crash_test = await page.evaluate("""() => {
              try {
                // Reproduit window.__forwardSpaceFromIframe interne
                const ev = new KeyboardEvent('keydown', {
                  key: ' ', code: 'Space', keyCode: 32, which: 32, bubbles: true, cancelable: true
                });
                document.dispatchEvent(ev);
                return { ok: true, error: null };
              } catch (e) {
                return { ok: false, error: String(e) };
              }
            }""")
            print(f"  dispatch sur document : {crash_test}")
            # Check console errors
            await asyncio.sleep(0.3)
            print(f"  console logs après dispatch (tail 5):")
            for log in console_logs[-5:]:
                print(f"    {log}")

            # Test 2 : check si document.matches existe
            test2 = await page.evaluate("""() => ({
              document_has_matches: typeof document.matches === 'function',
              body_has_matches: typeof document.body.matches === 'function',
              window_has_matches: typeof window.matches === 'function',
            })""")
            print(f"\n=== TEST 2 : matches() availability ===")
            print(f"  {json.dumps(test2, indent=2)}")

            # Test 3 : simuler handler keydown directement
            test3 = await page.evaluate("""() => {
              const ev = new KeyboardEvent('keydown', { key: ' ', code: 'Space', bubbles: true });
              // simuler ce que fait le handler ligne 1289
              try {
                const result = ev.target ? (ev.target.matches ? ev.target.matches('input, textarea, select') : 'no matches method') : 'no target';
                return { target_type: ev.target ? ev.target.constructor.name : 'null', matches_call: result };
              } catch (e) { return { error: String(e) }; }
            }""")
            print(f"\n=== TEST 3 : simulate handler check ===")
            print(f"  {json.dumps(test3, indent=2)}")

            # Test 4 : DEUX cycles consecutifs avec tracking _micKeyHeld
            # Pour tracker la variable interne, on injecte un proxy via dispatchEvent
            print("\n=== TEST 4 : 2 cycles consécutifs dispatch sur document ===")
            await page.evaluate("""() => {
              window.__test_keylog = [];
              window.__test_origDispatch = window.__forwardSpaceFromIframe;
              const origHandler1 = document.addEventListener;
            }""")
            # Cycle 1
            r1 = await page.evaluate("""() => {
              window.__test_keylog.push('cycle1-down-attempt');
              try { window.__forwardSpaceFromIframe('down'); window.__test_keylog.push('cycle1-down-OK'); }
              catch (e) { window.__test_keylog.push('cycle1-down-ERR:' + e); }
              return { logs: window.__test_keylog.slice() };
            }""")
            print(f"  cycle 1 down logs: {r1['logs']}")
            await asyncio.sleep(0.4)
            r1u = await page.evaluate("""() => {
              try { window.__forwardSpaceFromIframe('up'); window.__test_keylog.push('cycle1-up-OK'); }
              catch (e) { window.__test_keylog.push('cycle1-up-ERR:' + e); }
              return { logs: window.__test_keylog.slice() };
            }""")
            print(f"  cycle 1 up logs: {r1u['logs']}")
            # Cycle 2
            await asyncio.sleep(0.4)
            r2 = await page.evaluate("""() => {
              try { window.__forwardSpaceFromIframe('down'); window.__test_keylog.push('cycle2-down-OK'); }
              catch (e) { window.__test_keylog.push('cycle2-down-ERR:' + e); }
              return { logs: window.__test_keylog.slice() };
            }""")
            print(f"  cycle 2 down logs: {r2['logs']}")

            # Console errors capturés
            print(f"\n=== Console errors ALL ===")
            for log in console_logs:
                if 'ERR' in log or 'PAGEERROR' in log or 'TypeError' in log or 'matches' in log:
                    print(f"  {log}")

            await browser.close()
    finally:
        kill_edge(proc)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
