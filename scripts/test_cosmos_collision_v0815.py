"""Sprint H v0.8.15 — Test anti-collision UI cosmos.
Vérifie que .scene-back-btn est en top-right (pas top-center) quand cosmos est actif.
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
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-collision"
DEBUG_PORT = 9237
SHOT = ROOT / "tests" / "screenshots" / "cosmos_collision_v0815"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe_save(png_bytes, path, max_side=1600):
    img = Image.open(io.BytesIO(png_bytes))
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
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(6.0)

            # Skip onboarding si visible
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
              const ov = document.getElementById('onboarding-overlay');
              if (ov) ov.classList.remove('open');
            }""")
            await asyncio.sleep(0.5)

            version = await page.evaluate("() => window.__POC_VERSION")
            print(f"[BOOT] version={version}")
            assert version == "0.8.15", f"POC_VERSION attendu 0.8.15, vu {version}"

            # Switch vers cosmos
            print("[switch cosmos]")
            await page.evaluate("() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('cosmos')")
            await asyncio.sleep(2.5)
            png = await page.screenshot(type='png')
            _safe_save(png, SHOT / "cosmos_full.png")

            # Mesures
            state = await page.evaluate("""() => {
              const btn = document.querySelector('.scene-back-btn');
              const tb = document.querySelector('#scenes iframe');
              const bodyClasses = Array.from(document.body.classList);
              if (!btn) return { error: 'no scene-back-btn found' };
              const r = btn.getBoundingClientRect();
              const css = getComputedStyle(btn);
              return {
                bodyClasses: bodyClasses.filter(c => c.startsWith('has-scene-')),
                btn_visible: r.width > 0 && r.height > 0,
                btn_rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) },
                btn_css: { top: css.top, left: css.left, right: css.right, transform: css.transform },
                viewport: { w: window.innerWidth, h: window.innerHeight },
              };
            }""")
            print("[STATE]", json.dumps(state, indent=2, ensure_ascii=False))
            (SHOT / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')

            # Vérifs
            ok = True
            if state.get("error"):
                print(f"❌ {state['error']}")
                ok = False
            else:
                r = state["btn_rect"]
                vp = state["viewport"]
                btn_x_center = r["x"] + r["w"] / 2
                # v0.8.15 final : top-left row 2 (x<300, y entre 40 et 110, pas top-center)
                is_top_left_row2 = (r["x"] < 300) and (40 < r["y"] < 110)
                # Critère anti-collision : pas dans la zone top-center [vp.w/3, vp.w*2/3] × [0, 40]
                in_top_center = (vp["w"]/3 < btn_x_center < vp["w"]*2/3) and (r["y"] < 40)
                print(f"  btn rect = ({r['x']}, {r['y']}, {r['w']}x{r['h']})")
                print(f"  is_top_left_row2: {is_top_left_row2}")
                print(f"  in_top_center (collision zone): {in_top_center}")
                ok = is_top_left_row2 and not in_top_center
                if "has-scene-cosmos" not in state["bodyClasses"]:
                    print(f"  ⚠ body.has-scene-cosmos absent")
                    ok = False

            print(f"\n{'✅ OK' if ok else '❌ FAIL'} — anti-collision cosmos")
            await browser.close()
            return 0 if ok else 1
    finally:
        kill_edge(proc)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
