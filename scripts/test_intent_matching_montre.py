"""Test intent matching — vérifie si "montre la Terre" déclenche focus_planet
ou seulement une réponse texte sans tool.

Bug rapporté : "montre la Terre" → IA charge la galaxie SANS zoomer auto vers la Terre.
"zoome sur la Terre" → fonctionne (focus_planet émis).
Hypothèse : prompt système trop permissif sur "montre X".

Méthode :
1. Backup profile, lance Edge sur copie fraîche avec --remote-debugging-port
2. Pour chaque prompt de la liste, POST /api/chat → parse SSE → recherche tool_calls
3. Output : tableau Markdown
"""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, shutil
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE_SRC = ROOT / ".local" / "browser-profile"
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-intent"
DEBUG_PORT = 9234
SHOT = ROOT / "tests" / "screenshots" / "intent_matching_montre"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

PROMPTS = [
    ("Montre la Terre", "earth"),
    ("Montre Saturne", "saturn"),
    ("Affiche Jupiter", "jupiter"),
    ("Zoome sur la Terre", "earth"),
    ("Zoome sur Mars", "mars"),
    ("Montre-moi le Soleil", "sun"),
    ("Je veux voir la Lune", "moon"),
]


def copy_profile():
    if PROFILE_TEST.exists():
        print(f"[setup] suppression ancien profile test {PROFILE_TEST}")
        shutil.rmtree(PROFILE_TEST, ignore_errors=True)
        time.sleep(1.0)
    print(f"[setup] copie {PROFILE_SRC.name} -> {PROFILE_TEST.name}…")
    shutil.copytree(PROFILE_SRC, PROFILE_TEST, ignore=shutil.ignore_patterns(
        "Cache", "Code Cache", "GPUCache", "ShaderCache", "BrowserMetrics",
        "BrowserMetrics-spare.pma", "Crashpad", "*.log", "LOG*"))
    print("[setup] OK")


async def boot_edge():
    args = [
        EDGE,
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--app={URL}",
        f"--user-data-dir={PROFILE_TEST}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(5.0)
    return proc


def kill_edge(proc):
    try:
        proc.terminate()
        for _ in range(20):
            if proc.poll() is not None: break
            time.sleep(0.5)
        if proc.poll() is None: proc.kill()
        time.sleep(1.0)
    except Exception: pass


async def send_chat(page, user_text: str):
    """POST /api/chat in browser context, return parsed SSE events + latency."""
    js = """async (userText) => {
      const t0 = performance.now();
      const key = await window.__cloudKeys.getCloudKey('anthropic')
               || localStorage.getItem('projeteduc.cloud.persist.anthropic');
      const provider = key ? 'anthropic' : null;
      const body = {
        messages: [
          { role: "user", content: userText }
        ],
        profile_id: "author",
        locale: "fr",
        avatar_name: "brunette",
      };
      if (key) {
        body.cloud_api_key = key;
        body.cloud_provider = "anthropic";
      }
      const r = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const reader = r.body.getReader();
      const decoder = new TextDecoder();
      const events = [];
      let buf = "";
      let cap = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\\n\\n")) >= 0) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const lines = raw.split("\\n");
          let ev = "message", data = "";
          for (const ln of lines) {
            if (ln.startsWith("event:")) ev = ln.slice(6).trim();
            else if (ln.startsWith("data:")) data += ln.slice(5).trim();
          }
          if (data) {
            try { events.push({ event: ev, data: JSON.parse(data) }); }
            catch (e) { events.push({ event: ev, data_raw: data }); }
          }
        }
        cap += 1;
        if (cap > 200) break;
      }
      const t1 = performance.now();
      return { events, latency_ms: Math.round(t1 - t0), provider };
    }"""
    return await page.evaluate(js, user_text)


def analyze(events, expected_planet):
    """Le serveur SSE emit { type: 'tool_call' | 'text' | 'meta' | 'final' | 'done' | 'error' }
    dans data. event: header est toujours 'message'."""
    tool_calls = []
    focus_planet_args = []
    final_text = ""
    text_chunks = []
    iterations = 0
    error_msg = None
    provider_meta = None
    for ev in events:
        d = ev.get("data") or {}
        # Soit data.type (mode SSE générique), soit event header (autre format)
        t = d.get("type") or ev.get("event")
        if t == "meta":
            provider_meta = {
                "mode": d.get("mode"), "provider": d.get("provider"),
                "model": d.get("model"),
            }
        elif t == "tool_call":
            name = d.get("name")
            tool_calls.append(name)
            if name == "focus_planet":
                focus_planet_args.append(d.get("arguments") or d.get("args") or {})
        elif t == "text":
            delta = d.get("delta") or d.get("text") or ""
            if delta: text_chunks.append(delta)
        elif t == "iteration":
            iterations = max(iterations, int(d.get("n") or d.get("iteration") or 0))
        elif t in ("final", "done"):
            final_text = d.get("final_text") or d.get("text") or final_text
            iterations = max(iterations, int(d.get("iterations", 0) or 0))
        elif t == "error":
            error_msg = d.get("message") or d.get("error")
    if not final_text and text_chunks:
        final_text = "".join(text_chunks)
    focus_correct = any(
        (a.get("name") or "").lower() == expected_planet for a in focus_planet_args
    )
    return {
        "tool_calls": tool_calls,
        "focus_planet_args": focus_planet_args,
        "focus_correct": focus_correct,
        "final_text": final_text,
        "iterations": iterations,
        "error": error_msg,
        "provider_meta": provider_meta,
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

            await asyncio.sleep(6.0)

            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              cloud_active: window.__cloudKeys?.getActiveProvider() || null,
              cloud_key_present: !!window.__cloudKeys?.getCloudKey?.('anthropic'),
              persist_present: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            })""")
            print("[BOOT STATE]", json.dumps(state, indent=2, ensure_ascii=False))
            if not state.get("cloud_key_present") and not state.get("persist_present"):
                print("[WARN] Pas de clé cloud — test va passer en provider Ollama local si dispo.")

            await page.screenshot(path=str(SHOT / "S0_boot.png"))

            for i, (prompt, expected) in enumerate(PROMPTS, 1):
                print(f"\n[{i}/{len(PROMPTS)}] === '{prompt}' (expected={expected}) ===")
                t0 = time.time()
                try:
                    resp = await send_chat(page, prompt)
                except Exception as e:
                    print(f"  [ERR] {e}")
                    results.append({"prompt": prompt, "expected": expected,
                                    "error": str(e)[:200],
                                    "tool_calls": [], "focus_correct": False,
                                    "iterations": 0, "latency_ms": int((time.time()-t0)*1000),
                                    "final_text": ""})
                    continue

                events = resp.get("events", [])
                latency_ms = resp.get("latency_ms", 0)
                provider = resp.get("provider")

                (SHOT / f"events_{i:02d}_{expected}.json").write_text(
                    json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")

                a = analyze(events, expected)
                print(f"  provider={provider} latency={latency_ms}ms iterations={a['iterations']}")
                print(f"  tool_calls={a['tool_calls']}")
                print(f"  focus_planet_args={a['focus_planet_args']}")
                print(f"  focus_correct={a['focus_correct']}")
                print(f"  final_text (200ch): {(a['final_text'] or '')[:200]}")
                if a["error"]:
                    print(f"  ERROR: {a['error']}")

                results.append({
                    "prompt": prompt,
                    "expected": expected,
                    "tool_calls": a["tool_calls"],
                    "focus_planet_args": a["focus_planet_args"],
                    "focus_correct": a["focus_correct"],
                    "iterations": a["iterations"],
                    "latency_ms": latency_ms,
                    "final_text": a["final_text"],
                    "error": a["error"],
                    "provider": provider,
                })

                # Petit délai entre prompts
                await asyncio.sleep(1.5)

            await page.screenshot(path=str(SHOT / "S_final.png"))
            await browser.close()

    finally:
        kill_edge(proc)

    # --- Markdown output ---
    md = ["# Intent Matching Test — Résultats", ""]
    md.append(f"Date : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    md.append(f"Version testée : ProjetEduc {state.get('version','?')}")
    md.append("")
    md.append("| # | Prompt | Expected | Tools émis | focus_planet correct | Iterations | Latency (ms) | Final text snippet |")
    md.append("|---|--------|----------|------------|---------------------|------------|--------------|-------------------|")
    for i, r in enumerate(results, 1):
        tc = ",".join(r.get("tool_calls") or []) or "—"
        fcorrect = "OUI" if r.get("focus_correct") else "NON"
        ft = (r.get("final_text") or "").replace("|", "\\|").replace("\n", " ")[:80]
        if r.get("error"):
            ft = f"ERR: {r['error'][:60]}"
        md.append(f"| {i} | `{r['prompt']}` | `{r['expected']}` | {tc} | **{fcorrect}** | {r.get('iterations',0)} | {r.get('latency_ms',0)} | {ft} |")

    md.append("")
    md.append("## Synthèse")
    montre_results = [r for r in results if r["prompt"].lower().startswith(("montre", "affiche", "je veux voir"))]
    zoom_results = [r for r in results if r["prompt"].lower().startswith("zoome")]
    montre_ok = sum(1 for r in montre_results if r.get("focus_correct"))
    zoom_ok = sum(1 for r in zoom_results if r.get("focus_correct"))
    md.append(f"- Prompts 'Montre/Affiche/Je veux voir' avec focus_planet correct : **{montre_ok}/{len(montre_results)}**")
    md.append(f"- Prompts 'Zoome' avec focus_planet correct : **{zoom_ok}/{len(zoom_results)}**")

    if montre_ok < len(montre_results) and zoom_ok == len(zoom_results):
        md.append("")
        md.append("**Bug confirmé** : 'Montre/Affiche' ne déclenche pas focus_planet alors que 'Zoome' oui.")
    elif montre_ok == len(montre_results):
        md.append("")
        md.append("**Bug non reproductible** : tous les prompts 'Montre' déclenchent focus_planet.")

    out_md = SHOT / "RESULTS.md"
    out_md.write_text("\n".join(md), encoding="utf-8")
    print(f"\n[DONE] RESULTS écrits dans {out_md}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
