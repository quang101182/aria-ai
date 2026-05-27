"""Diag complet : Space lifecycle 2 cycles en cosmos + audit visuel toutes pages."""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, shutil
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright
from PIL import Image
import io

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE_SRC = ROOT / ".local" / "browser-profile"
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-lifecycle"
DEBUG_PORT = 9240
SHOT = ROOT / "tests" / "screenshots" / "space_lifecycle_v0817"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe(png, path, max_side=1500):
    img = Image.open(io.BytesIO(png))
    w, h = img.size
    if max(w, h) > max_side:
        ratio = max_side / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    img.save(path, 'PNG', optimize=True)
    print(f"  saved {path.name} ({img.size[0]}x{img.size[1]})")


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


async def install_mic_counter(page):
    """Hook le bus mic pour compter start/stop."""
    await page.evaluate("""() => {
      window.__micCounter = { starts: 0, stops: 0, errors: [] };
      // Trouve le bus depuis status_bus.js
      try {
        // Le bus est attaché au window directement ? Check.
        const probes = ['__bus', 'bus', '__statusBus'];
        for (const k of probes) if (window[k]) console.log('bus probe found at window.' + k);
      } catch (e) {}
      // Workaround : observer #status text changes
      const st = document.getElementById('status');
      if (st) {
        const obs = new MutationObserver(() => {
          const txt = (st.textContent || '').toLowerCase();
          if (txt.includes('réfléchit') || txt.includes('écoute') || txt.includes('listen')) {
            window.__micCounter.starts++;
            console.log('[mic-counter] status changed → starts=' + window.__micCounter.starts);
          }
        });
        obs.observe(st, { characterData: true, childList: true, subtree: true });
        window.__micStatusObs = obs;
      }
      // Hook console errors
      const origErr = console.error;
      console.error = function(...args) {
        window.__micCounter.errors.push(String(args[0] || '').slice(0, 200));
        return origErr.apply(this, args);
      };
    }""")


async def simulate_space_in_frame(frame, page, label):
    """Dispatche keydown+keyup Space dans une iframe, attend, et reporte ce qui s'est passé côté parent."""
    print(f"  [{label}] dispatch keydown Space dans iframe...")
    try:
        await frame.evaluate("""() => {
          const ev1 = new KeyboardEvent('keydown', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
          window.dispatchEvent(ev1);
        }""")
    except Exception as e:
        print(f"    erreur dispatch keydown: {e}")
        return
    await asyncio.sleep(0.4)
    try:
        await frame.evaluate("""() => {
          const ev2 = new KeyboardEvent('keyup', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
          window.dispatchEvent(ev2);
        }""")
    except Exception as e:
        print(f"    erreur dispatch keyup: {e}")
    await asyncio.sleep(0.5)
    state = await page.evaluate("""() => ({
      micCounter: window.__micCounter,
      status_text: document.getElementById('status')?.textContent || null,
      btn_recording: document.getElementById('btn-mic')?.classList.contains('recording') || false,
      activeElement: document.activeElement ? document.activeElement.tagName + '#' + document.activeElement.id : 'NONE',
    })""")
    print(f"    state: {json.dumps(state, ensure_ascii=False)}")
    return state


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

            version = await page.evaluate("() => window.__POC_VERSION")
            helper = await page.evaluate("() => typeof window.__forwardSpaceFromIframe")
            print(f"[BOOT] version={version}, helper type={helper}")

            await install_mic_counter(page)

            # === Test : 2 cycles cosmos ===
            print("\n[cosmos] switch")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(4.0)

            cosmos_frame = None
            for f in page.frames:
                if 'cosmos' in (f.url or ''): cosmos_frame = f; break
            if not cosmos_frame:
                print("❌ pas d'iframe cosmos")
                return 1

            # Cycle 1
            s1 = await simulate_space_in_frame(cosmos_frame, page, "cycle1")
            await asyncio.sleep(1.0)
            # Cycle 2
            s2 = await simulate_space_in_frame(cosmos_frame, page, "cycle2")

            # Vérif : entre cycle1 et cycle2, les starts doivent avoir incrémenté
            starts1 = (s1 or {}).get("micCounter", {}).get("starts", 0)
            starts2 = (s2 or {}).get("micCounter", {}).get("starts", 0)
            print(f"\n  cycle1 starts={starts1}, cycle2 starts={starts2}")
            if starts2 > starts1:
                print("  ✅ 2e cycle a déclenché startMic")
            else:
                print(f"  ❌ 2e cycle N'A PAS déclenché startMic (starts inchangé)")

            # === Audit visuel toutes les pages ===
            print("\n=== AUDIT VISUEL TOUTES LES PAGES ===")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('avatar')")
            await asyncio.sleep(2.0)
            _safe(await page.screenshot(type='png'), SHOT / "page1_avatar.png")

            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(5.0)  # plus long pour cosmos toolbar
            _safe(await page.screenshot(type='png'), SHOT / "page2_cosmos.png")

            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('avatar')")
            await asyncio.sleep(1.5)
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('world')")
            await asyncio.sleep(5.0)
            _safe(await page.screenshot(type='png'), SHOT / "page3_world.png")

            # Check console errors
            print(f"\n=== Console errors (filter Type/match/keydown) ===")
            for log in console_logs:
                if 'TypeError' in log or 'matches' in log or 'keydown' in log.lower() or 'PAGEERROR' in log:
                    print(f"  {log}")

            await browser.close()
    finally:
        kill_edge(proc)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
