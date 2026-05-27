"""Audit algorithmique des collisions UI top dans toutes les scènes.
Pour chaque scène (avatar, cosmos, world), extrait bbox de tous les éléments
visibles dans la zone top (y<200) et détecte les overlaps."""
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
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-collisions"
DEBUG_PORT = 9242
SHOT = ROOT / "tests" / "screenshots" / "ui_collisions_v0817"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def _safe(png, path, max_side=1700):
    img = Image.open(io.BytesIO(png))
    w, h = img.size
    if max(w, h) > max_side:
        ratio = max_side / max(w, h)
        img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
    img.save(path, 'PNG', optimize=True)
    print(f"  saved {path.name}")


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


async def extract_top_elements(page, scene_label):
    """Liste tous les éléments fixed/absolute dans le top (y<200) avec leur bbox."""
    return await page.evaluate("""(label) => {
      const all = document.querySelectorAll('*');
      const results = [];
      const seen = new Set();
      for (const el of all) {
        const cs = getComputedStyle(el);
        if (cs.position !== 'fixed' && cs.position !== 'absolute') continue;
        if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) continue;
        const r = el.getBoundingClientRect();
        if (r.width < 4 || r.height < 4) continue;
        if (r.y > 200) continue;  // zone top uniquement
        if (r.y + r.height < 0) continue;
        // dédup : skip si parent en .scenes / wrapper
        let id = el.id || '';
        let cls = (el.className && typeof el.className === 'string') ? el.className.split(' ')[0] : '';
        const key = id + '|' + cls + '|' + Math.round(r.x) + '|' + Math.round(r.y);
        if (seen.has(key)) continue;
        seen.add(key);
        results.push({
          id: id || null,
          class: cls || null,
          tag: el.tagName.toLowerCase(),
          x: Math.round(r.x), y: Math.round(r.y),
          w: Math.round(r.width), h: Math.round(r.height),
          z: cs.zIndex,
          text: (el.textContent || '').trim().slice(0, 30),
        });
      }
      return results;
    }""", scene_label)


def overlap(a, b):
    """Retourne (overlap_w, overlap_h) si rectangles a et b se chevauchent, (0,0) sinon."""
    ox = max(0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    oy = max(0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return (ox, oy)


def find_collisions(elements):
    """Retourne les paires (a, b) qui se chevauchent visiblement (overlap > 8x8)."""
    pairs = []
    n = len(elements)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = elements[i], elements[j]
            # Skip si l'un est nested dans l'autre (parent/enfant)
            if (a["x"] >= b["x"] and a["x"] + a["w"] <= b["x"] + b["w"] and a["y"] >= b["y"] and a["y"] + a["h"] <= b["y"] + b["h"]):
                continue  # a inside b
            if (b["x"] >= a["x"] and b["x"] + b["w"] <= a["x"] + a["w"] and b["y"] >= a["y"] and b["y"] + b["h"] <= a["y"] + a["h"]):
                continue  # b inside a
            ox, oy = overlap(a, b)
            if ox >= 8 and oy >= 8:
                pairs.append((a, b, ox, oy))
    return pairs


async def main():
    copy_profile()
    proc = await boot_edge()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(7.0)
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
            }""")
            await page.reload(wait_until="load")
            await asyncio.sleep(6.0)
            version = await page.evaluate("() => window.__POC_VERSION || 'NONE'")
            print(f"[BOOT] version={version}")

            for scene in ["avatar", "cosmos", "world"]:
                print(f"\n=== SCÈNE {scene} ===")
                await page.evaluate(f"() => window.__POC_SWITCH_SCENE && window.__POC_SWITCH_SCENE('{scene}')")
                await asyncio.sleep(6.0 if scene != "avatar" else 2.0)
                _safe(await page.screenshot(type='png'), SHOT / f"{scene}.png")
                els = await extract_top_elements(page, scene)
                print(f"  {len(els)} éléments fixed/absolute dans top (y<200)")
                for e in els:
                    lbl = e["id"] or e["class"] or e["tag"]
                    print(f"    {lbl:30s} x={e['x']:5d} y={e['y']:4d} w={e['w']:4d} h={e['h']:4d} z={e['z']:5s} txt='{e['text']}'")
                collisions = find_collisions(els)
                if collisions:
                    print(f"  ⚠ {len(collisions)} COLLISIONS détectées :")
                    for a, b, ox, oy in collisions:
                        la = a["id"] or a["class"] or a["tag"]
                        lb = b["id"] or b["class"] or b["tag"]
                        print(f"    ❌ '{la}' vs '{lb}' overlap {ox}×{oy}px")
                else:
                    print(f"  ✅ aucune collision détectée")
                (SHOT / f"{scene}_elements.json").write_text(
                    json.dumps({"elements": els, "collisions_count": len(collisions)}, indent=2, ensure_ascii=False),
                    encoding='utf-8')

            await browser.close()
    finally:
        kill_edge(proc)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
