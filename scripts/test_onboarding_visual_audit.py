"""Audit visuel onboarding — screenshot des 5 steps pour juger lisibilité 6-10 ans.
Mode lecture seule, pas de modif. Génère 5 PNG dans tests/screenshots/onboarding_audit_v0814/.
"""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, shutil
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright
from PIL import Image
import base64, io

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE_SRC = ROOT / ".local" / "browser-profile"
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-onboarding"
DEBUG_PORT = 9236
SHOT = ROOT / "tests" / "screenshots" / "onboarding_audit_v0814"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe_save_screenshot_bytes(png_bytes: bytes, path: Path, max_side: int = 1800):
    """Resize si > max_side. Limite Claude = 2000 px."""
    img = Image.open(io.BytesIO(png_bytes))
    w, h = img.size
    longest = max(w, h)
    if longest > max_side:
        ratio = max_side / longest
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    img.save(path, 'PNG', optimize=True)
    print(f"  saved {path.name} (final size {img.size[0]}x{img.size[1]})")


def copy_profile():
    if PROFILE_TEST.exists():
        shutil.rmtree(PROFILE_TEST, ignore_errors=True); time.sleep(0.6)
    print(f"[setup] copie {PROFILE_SRC.name} -> {PROFILE_TEST.name}…")
    shutil.copytree(PROFILE_SRC, PROFILE_TEST, ignore=shutil.ignore_patterns(
        "Cache", "Code Cache", "GPUCache", "ShaderCache", "BrowserMetrics",
        "BrowserMetrics-spare.pma", "Crashpad", "*.log", "LOG*", "Service Worker"))
    # Force re-onboarding : retire la clé done dans Local Storage (Edge LevelDB, on touche pas - juste à set en page)
    print("[setup] OK")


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
        time.sleep(0.6)
    except Exception: pass


async def main():
    copy_profile()
    proc = await boot_edge()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(5.0)

            # Force ouverture onboarding (reset key + restart)
            await page.evaluate("""() => {
              try { localStorage.removeItem('projeteduc.onboarding.done'); } catch(_) {}
              if (window.__onboarding && typeof window.__onboarding.start === 'function') {
                window.__onboarding.start();
              }
            }""")
            await asyncio.sleep(1.0)

            for i in range(1, 6):
                await asyncio.sleep(0.5)
                png = await page.screenshot(type='png', clip={'x': 200, 'y': 80, 'width': 880, 'height': 640})
                _safe_save_screenshot_bytes(png, SHOT / f"step{i}.png", max_side=1400)
                if i < 5:
                    # Click next via API onboarding (plus fiable que clic button)
                    await page.evaluate("() => window.__onboarding && window.__onboarding.next && window.__onboarding.next()")

            # Final state info pour rapport
            state = await page.evaluate("""() => {
              const emoji = document.querySelector('#ob-emoji');
              const title = document.querySelector('#ob-title');
              const desc = document.querySelector('#ob-desc');
              const card = document.querySelector('.ob-card');
              const css = (el, prop) => el ? getComputedStyle(el)[prop] : null;
              return {
                emoji_text: emoji?.textContent,
                emoji_fontsize: css(emoji, 'fontSize'),
                title_text: title?.textContent,
                title_fontsize: css(title, 'fontSize'),
                desc_text: desc?.textContent,
                desc_fontsize: css(desc, 'fontSize'),
                desc_length_chars: (desc?.textContent || '').length,
                card_padding: css(card, 'padding'),
              };
            }""")
            print("\n[FINAL STATE step 5]")
            print(json.dumps(state, indent=2, ensure_ascii=False))
            (SHOT / "state.json").write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding='utf-8')

            await browser.close()
    finally:
        kill_edge(proc)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
