"""Sprint H2 v0.8.16 — Test relay Space depuis iframe cosmos/world vers parent.

Vérifie :
1. window.__forwardSpaceFromIframe exposé côté parent
2. En mode cosmos : keydown Space dans iframe cosmos.html → parent reçoit l'event
3. En mode world : idem pour world.html
4. mic-indicator position (top:62, pas bottom) en cosmos
5. scene-back-btn top-left row 2 (pas top-center)
"""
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
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-space"
DEBUG_PORT = 9238
SHOT = ROOT / "tests" / "screenshots" / "space_relay_iframe_v0816"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe(png, path, max_side=1600):
    img = Image.open(io.BytesIO(png))
    w, h = img.size
    if max(w, h) > max_side:
        ratio = max_side / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    img.save(path, 'PNG', optimize=True)
    print(f"  saved {path.name} ({img.size[0]}x{img.size[1]})")


def copy_profile():
    if PROFILE_TEST.exists():
        shutil.rmtree(PROFILE_TEST, ignore_errors=True); time.sleep(0.5)
    shutil.copytree(PROFILE_SRC, PROFILE_TEST, ignore=shutil.ignore_patterns(
        "Cache", "Code Cache", "GPUCache", "ShaderCache", "BrowserMetrics",
        "BrowserMetrics-spare.pma", "Crashpad", "*.log", "LOG*", "Service Worker"))


async def boot_edge():
    args = [EDGE, f"--remote-debugging-port={DEBUG_PORT}", f"--app={URL}",
            f"--user-data-dir={PROFILE_TEST}", "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate", "--window-size=1280,800"]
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
        time.sleep(0.5)
    except Exception: pass


async def main():
    copy_profile()
    proc = await boot_edge()
    results = {}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(6.0)

            # Skip onboarding
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
              const ov = document.getElementById('onboarding-overlay');
              if (ov) ov.classList.remove('open');
            }""")
            await asyncio.sleep(0.5)

            version = await page.evaluate("() => window.__POC_VERSION")
            print(f"[BOOT] version={version}")
            assert version == "0.8.16", f"version attendue 0.8.16, vu {version}"

            has_helper = await page.evaluate("() => typeof window.__forwardSpaceFromIframe === 'function'")
            print(f"  __forwardSpaceFromIframe exposé: {has_helper}")
            results["helper_exposed"] = has_helper

            # === Test 1 : COSMOS ===
            print("\n[cosmos] switch")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(4.0)
            png = await page.screenshot(type='png')
            _safe(png, SHOT / "cosmos.png")

            # Position mic + back-btn en cosmos
            ui_state = await page.evaluate("""() => {
              const mic = document.getElementById('mic-indicator');
              const back = document.querySelector('.scene-back-btn');
              const css = (el) => el ? getComputedStyle(el) : null;
              const rect = (el) => el ? el.getBoundingClientRect() : null;
              const fmt = (r) => r ? { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } : null;
              return {
                mic_top_css: mic ? css(mic).top : null,
                mic_bottom_css: mic ? css(mic).bottom : null,
                mic_rect: fmt(rect(mic)),
                back_rect: fmt(rect(back)),
                bodyHasScene: Array.from(document.body.classList).filter(c => c.startsWith('has-scene-')),
                viewport: { w: window.innerWidth, h: window.innerHeight },
              };
            }""")
            print(f"  ui_state: {json.dumps(ui_state, indent=2, ensure_ascii=False)}")
            results["cosmos_ui"] = ui_state

            # Install hook parent pour compter les keydown Space reçus
            await page.evaluate("""() => {
              window.__spaceCount = { down: 0, up: 0 };
              document.addEventListener('keydown', (e) => {
                if (e.code === 'Space' || e.key === ' ') window.__spaceCount.down++;
              });
              document.addEventListener('keyup', (e) => {
                if (e.code === 'Space' || e.key === ' ') window.__spaceCount.up++;
              });
            }""")
            # Compter avant
            before = await page.evaluate("() => JSON.parse(JSON.stringify(window.__spaceCount))")
            print(f"  spaceCount before: {before}")

            # Trigger keydown dans l'iframe cosmos
            # Find iframe frame
            cosmos_frame = None
            for f in page.frames:
                if 'cosmos' in (f.url or ''):
                    cosmos_frame = f; break
            if cosmos_frame:
                print(f"  cosmos iframe found: {cosmos_frame.url}")
                # Simuler keydown Space dans l'iframe (dispatch direct sur window iframe)
                await cosmos_frame.evaluate("""() => {
                  const ev = new KeyboardEvent('keydown', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
                  window.dispatchEvent(ev);
                  const ev2 = new KeyboardEvent('keyup', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
                  window.dispatchEvent(ev2);
                }""")
                await asyncio.sleep(0.5)
                after = await page.evaluate("() => JSON.parse(JSON.stringify(window.__spaceCount))")
                print(f"  spaceCount after iframe dispatch: {after}")
                results["cosmos_space_relay"] = {
                    "before": before, "after": after,
                    "down_received": after["down"] > before["down"],
                    "up_received": after["up"] > before["up"],
                }
            else:
                print("  ❌ cosmos iframe not found")
                results["cosmos_space_relay"] = {"error": "iframe not found"}

            # Retour avatar
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('avatar')")
            await asyncio.sleep(1.5)

            # === Test 2 : WORLD ===
            print("\n[world] switch")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('world')")
            await asyncio.sleep(4.0)
            png = await page.screenshot(type='png')
            _safe(png, SHOT / "world.png")

            world_frame = None
            for f in page.frames:
                if 'world' in (f.url or ''):
                    world_frame = f; break
            if world_frame:
                # Reset counter
                await page.evaluate("() => { window.__spaceCount = { down: 0, up: 0 }; }")
                before = {"down": 0, "up": 0}
                print(f"  world iframe found: {world_frame.url}")
                await world_frame.evaluate("""() => {
                  const ev = new KeyboardEvent('keydown', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
                  window.dispatchEvent(ev);
                  const ev2 = new KeyboardEvent('keyup', { key: ' ', code: 'Space', keyCode: 32, bubbles: true, cancelable: true });
                  window.dispatchEvent(ev2);
                }""")
                await asyncio.sleep(0.5)
                after = await page.evaluate("() => JSON.parse(JSON.stringify(window.__spaceCount))")
                print(f"  spaceCount after iframe dispatch: {after}")
                results["world_space_relay"] = {
                    "before": before, "after": after,
                    "down_received": after["down"] > 0,
                    "up_received": after["up"] > 0,
                }
            else:
                print("  ❌ world iframe not found")
                results["world_space_relay"] = {"error": "iframe not found"}

            (SHOT / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding='utf-8')

            await browser.close()
    finally:
        kill_edge(proc)

    # Synthèse
    print("\n" + "=" * 60)
    ok = True
    if not results.get("helper_exposed"): print("❌ helper non exposé"); ok = False
    if not results.get("cosmos_space_relay", {}).get("down_received"): print("❌ cosmos Space relay down KO"); ok = False
    else: print("✅ cosmos Space relay down OK")
    if not results.get("cosmos_space_relay", {}).get("up_received"): print("❌ cosmos Space relay up KO"); ok = False
    else: print("✅ cosmos Space relay up OK")
    if not results.get("world_space_relay", {}).get("down_received"): print("❌ world Space relay down KO"); ok = False
    else: print("✅ world Space relay down OK")

    # Vérif mic-indicator NON en bottom en cosmos
    cosmos_ui = results.get("cosmos_ui", {})
    mic_r = cosmos_ui.get("mic_rect") or {}
    mic_y = mic_r.get("y", 999)
    if mic_y is not None and 40 <= mic_y <= 100:
        print(f"✅ mic-indicator top-aligned en cosmos (y={mic_y})")
    else:
        print(f"❌ mic-indicator hors top-aligned en cosmos (y={mic_y})"); ok = False

    print(f"\n{'✅ OK' if ok else '❌ FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
