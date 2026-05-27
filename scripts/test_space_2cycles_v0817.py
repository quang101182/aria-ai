"""v0.8.17 — Test 2 cycles Space en cosmos + audit visuel toutes pages.
Vérifie que le fix dispatchEvent sur document.body débloque le 2e cycle."""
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
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-v0817"
DEBUG_PORT = 9241
SHOT = ROOT / "tests" / "screenshots" / "v0817_full"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe(png, path, max_side=1500):
    img = Image.open(io.BytesIO(png))
    w, h = img.size
    if max(w, h) > max_side:
        ratio = max_side / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    img.save(path, 'PNG', optimize=True)
    print(f"  saved {path.name}")


def copy_profile():
    if PROFILE_TEST.exists():
        shutil.rmtree(PROFILE_TEST, ignore_errors=True); time.sleep(0.5)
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
            console_errors = []
            page.on("pageerror", lambda exc: console_errors.append(f"PAGEERR: {str(exc)[:200]}"))
            await asyncio.sleep(7.0)

            # Skip onboarding via reload après set localStorage
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
            }""")
            await page.reload(wait_until="load")
            await asyncio.sleep(6.0)

            version = await page.evaluate("() => window.__POC_VERSION || 'NONE'")
            helper = await page.evaluate("() => typeof window.__forwardSpaceFromIframe")
            print(f"[BOOT] version={version}, helper={helper}")
            if version != "0.8.17":
                print(f"⚠ version={version} (cache SW peut servir vieille version)")

            # === Hook : compter combien de fois e.preventDefault est appelé sur keydown Space (= handler atteint preventDefault) ===
            await page.evaluate("""() => {
              window.__pdSpace = { down: 0, up: 0 };
              // intercept preventDefault sur les keydown Space en attachant un listener QUI ECOUTE en bubble
              document.addEventListener('keydown', (e) => {
                if ((e.code === 'Space' || e.key === ' ') && e.defaultPrevented) {
                  window.__pdSpace.down++;
                }
              }, false);
              document.addEventListener('keyup', (e) => {
                if ((e.code === 'Space' || e.key === ' ') && e.defaultPrevented) {
                  window.__pdSpace.up++;
                }
              }, false);
            }""")

            # === Switch cosmos ===
            print("\n[cosmos] switch")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(5.0)
            cosmos_frame = None
            for f in page.frames:
                if 'cosmos' in (f.url or ''): cosmos_frame = f; break
            assert cosmos_frame, "iframe cosmos introuvable"
            print(f"  cosmos iframe: {cosmos_frame.url}")

            # 2 cycles consécutifs
            for cycle in [1, 2]:
                await cosmos_frame.evaluate("""() => {
                  window.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true }));
                }""")
                await asyncio.sleep(0.3)
                await cosmos_frame.evaluate("""() => {
                  window.dispatchEvent(new KeyboardEvent('keyup', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true }));
                }""")
                await asyncio.sleep(0.5)
                pd = await page.evaluate("() => JSON.parse(JSON.stringify(window.__pdSpace))")
                print(f"  cycle {cycle} : preventDefault count={pd}")

            pd_final = await page.evaluate("() => JSON.parse(JSON.stringify(window.__pdSpace))")
            cycles_ok = pd_final.get("down", 0) >= 2 and pd_final.get("up", 0) >= 2
            print(f"  → 2 cycles preventDefault validés: {cycles_ok} (down={pd_final.get('down')}, up={pd_final.get('up')})")

            # === Audit visuel toutes pages ===
            print("\n=== AUDIT VISUEL ===")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('avatar')")
            await asyncio.sleep(2.0)
            _safe(await page.screenshot(type='png'), SHOT / "1_avatar.png")

            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(6.0)
            _safe(await page.screenshot(type='png'), SHOT / "2_cosmos.png")

            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('avatar')")
            await asyncio.sleep(1.5)
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('world')")
            await asyncio.sleep(6.0)
            _safe(await page.screenshot(type='png'), SHOT / "3_world.png")

            # Snapshot des positions UI top en cosmos
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(4.0)
            ui = await page.evaluate("""() => {
              const list = ['mic-indicator', 'profile-pill', 'kid-llm-pill', 'kid-volume', 'settings-toggle', 'kid-avatar-btn', 'kid-keyboard-btn', 'cloud-pastille', 'hud'];
              const out = {};
              for (const id of list) {
                const el = document.getElementById(id);
                if (el) {
                  const r = el.getBoundingClientRect();
                  const cs = getComputedStyle(el);
                  out[id] = { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), display: cs.display, vis: cs.visibility };
                }
              }
              const backbtn = document.querySelector('.scene-back-btn');
              if (backbtn) {
                const r = backbtn.getBoundingClientRect();
                out['scene-back-btn'] = { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) };
              }
              return { ui, viewport: { w: window.innerWidth, h: window.innerHeight } };
            }""")
            print(f"\n[UI top elements cosmos]")
            for k, v in ui["ui"].items():
                if v.get("display") == "none" or v.get("vis") == "hidden": continue
                if v.get("y", 999) > 200: continue  # ne garde que top
                print(f"  {k:25s} x={v['x']:5d} y={v['y']:4d} w={v['w']:4d} h={v['h']:4d}")

            if console_errors:
                print(f"\n[CONSOLE ERRORS] {len(console_errors)}")
                for e in console_errors[:8]: print(f"  {e}")
            else:
                print("\n[CONSOLE] no errors")

            print(f"\n{'✅' if cycles_ok else '❌'} 2 cycles Space en cosmos : {'PASS' if cycles_ok else 'FAIL'}")
            await browser.close()
            return 0 if cycles_ok else 1
    finally:
        kill_edge(proc)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
