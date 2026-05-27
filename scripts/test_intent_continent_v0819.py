"""v0.8.19 — Test régression fix carte du monde / carte de la France.
Vérifie focus_continent appelé sur prompts géo + non-régression focus_planet sur prompts astro."""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, shutil
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE_SRC = ROOT / ".local" / "browser-profile"
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-v0817"  # réutilise profile existing déjà fonctionnel
DEBUG_PORT = 9243
SHOT = ROOT / "tests" / "screenshots" / "intent_continent_v0819"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

# (prompt, tool_attendu, arg_attendu_optional)
PROMPTS = [
    # Carte du monde / mappemonde (DOIT déclencher focus_continent)
    ("Montre-moi la carte du monde",   "focus_continent", None),
    ("Affiche la mappemonde",           "focus_continent", None),
    ("Je veux voir le globe terrestre", "focus_continent", None),
    # Pays → continent
    ("Montre-moi la France",            "focus_continent", "europe"),
    ("Où est le Japon ?",               "focus_continent", "asia"),
    ("Montre les États-Unis",           "focus_continent", "americas"),
    ("Affiche le Maroc",                "focus_continent", "africa"),
    # Continent direct
    ("Montre l'Afrique",                "focus_continent", "africa"),
    ("Voyage vers l'Asie",              "focus_continent", "asia"),
    # Non-régression PLANET (Terre/Lune/Soleil sans contexte géo)
    ("Montre la Terre",                 "focus_planet", "earth"),
    ("Zoome sur la Lune",               "focus_planet", "moon"),
    ("Affiche le Soleil",               "focus_planet", "sun"),
    ("Montre Mars",                     "focus_planet", "mars"),
]


def copy_profile():
    # v0.8.19 — réutilise profile existing (real profile locked par Edge live de author)
    if not PROFILE_TEST.exists():
        PROFILE_TEST.mkdir(parents=True, exist_ok=True)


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


async def send_chat(page, user_text):
    js = """async (userText) => {
      const key = await window.__cloudKeys?.getCloudKey?.('anthropic')
               || localStorage.getItem('projeteduc.cloud.persist.anthropic');
      const body = {
        messages: [{ role: "user", content: userText }],
        profile_id: "author", locale: "fr", avatar_name: "brunette",
      };
      if (key) { body.cloud_api_key = key; body.cloud_provider = "anthropic"; }
      const r = await fetch('/api/chat', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      const events = []; let buf = ''; let cap = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf('\\n\\n')) >= 0) {
          const raw = buf.slice(0, idx); buf = buf.slice(idx + 2);
          const lines = raw.split('\\n');
          let ev = 'message', data = '';
          for (const ln of lines) {
            if (ln.startsWith('event:')) ev = ln.slice(6).trim();
            else if (ln.startsWith('data:')) data += ln.slice(5).trim();
          }
          if (data) { try { events.push({ event: ev, data: JSON.parse(data) }); } catch(e) { events.push({ event: ev, data_raw: data }); } }
        }
        cap++; if (cap > 200) break;
      }
      return events;
    }"""
    return await page.evaluate(js, user_text)


def analyze(events, expected_tool, expected_arg):
    tools = []; args_list = []; text = ''; iters = 0
    for ev in events:
        d = ev.get('data') or {}
        t = d.get('type')
        if t == 'tool_call':
            tools.append(d.get('name'))
            a = d.get('arguments') or d.get('args') or {}
            args_list.append(a)
        elif t in ('text',):
            text += (d.get('delta') or d.get('text') or '')
        elif t in ('final', 'done'):
            text = d.get('final_text') or d.get('text') or text
            iters = max(iters, int(d.get('iterations', 0) or 0))
    tool_ok = expected_tool in tools
    arg_ok = True
    if expected_arg:
        # Au moins un tool_call doit avoir le bon arg
        arg_ok = any((a.get('name') or '').lower() == expected_arg for i, a in enumerate(args_list) if (tools[i] if i < len(tools) else None) == expected_tool)
    return {
        'tools': tools, 'args': args_list, 'text': text[:150], 'iters': iters,
        'tool_ok': tool_ok, 'arg_ok': arg_ok, 'overall_ok': tool_ok and arg_ok,
    }


async def main():
    copy_profile()
    proc = await boot_edge()
    results = []
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            await asyncio.sleep(7.0)
            await page.evaluate("""() => {
              try { localStorage.setItem('projeteduc.onboarding.done', '1'); } catch(_) {}
            }""")
            await page.reload(wait_until='load')
            await asyncio.sleep(6.0)
            version = await page.evaluate("() => window.__POC_VERSION || 'NONE'")
            print(f"[BOOT] version={version}")

            for i, (prompt, expected_tool, expected_arg) in enumerate(PROMPTS, 1):
                print(f"\n[{i}/{len(PROMPTS)}] '{prompt}' → expected {expected_tool}({expected_arg or '*'})")
                t0 = time.time()
                try:
                    events = await send_chat(page, prompt)
                except Exception as e:
                    print(f"  ERR: {e}")
                    results.append({'prompt': prompt, 'expected': f"{expected_tool}({expected_arg or '*'})", 'error': str(e)[:200], 'overall_ok': False})
                    continue
                a = analyze(events, expected_tool, expected_arg)
                lat = int((time.time() - t0) * 1000)
                tag = '✅' if a['overall_ok'] else '❌'
                print(f"  {tag} tools={a['tools']} args={a['args']} ({lat}ms)")
                if not a['overall_ok']:
                    print(f"      text: {a['text']}")
                results.append({'prompt': prompt, 'expected': f"{expected_tool}({expected_arg or '*'})",
                                'tools': a['tools'], 'args': a['args'], 'ok': a['overall_ok'], 'lat_ms': lat, 'text_snippet': a['text']})
                (SHOT / f"events_{i:02d}.json").write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding='utf-8')
                await asyncio.sleep(1.0)

            await browser.close()
    finally:
        kill_edge(proc)

    md = ["# Intent Continent Test v0.8.19", ""]
    md.append(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    md.append("")
    md.append("| # | Prompt | Expected | Tools | Args | OK |")
    md.append("|---|--------|----------|-------|------|----|")
    for i, r in enumerate(results, 1):
        tools = ','.join(r.get('tools', []))
        args = ','.join(str(a) for a in r.get('args', []))
        md.append(f"| {i} | `{r['prompt']}` | {r['expected']} | {tools} | {args} | {'✅' if r.get('ok') else '❌'} |")
    n_ok = sum(1 for r in results if r.get('ok'))
    md.append(f"\n**{n_ok}/{len(results)} OK**")
    (SHOT / "RESULTS.md").write_text("\n".join(md), encoding='utf-8')
    print(f"\n=== {n_ok}/{len(results)} OK ===")
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
