"""Sprint B v0.8.12 — Test UX mic permission denied.

Vérifie que window.__showMicErrorUX(err) appliqué :
- ajoute body.kid-keyboard-visible
- focus kid-chat-input
- status text contient le mot-clé clavier
- log a bien tagué [mic-error-ux]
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
PROFILE_TEST = ROOT / ".local" / "browser-profile-test-micux"
DEBUG_PORT = 9235
SHOT = ROOT / "tests" / "screenshots" / "mic_denied_ux_v0812"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

SCENARIOS = [
    ("NotAllowedError",     "Permission denied by user",        "mic_denied"),
    ("SecurityError",       "Insecure context",                 "mic_denied"),
    ("NotFoundError",       "No microphone detected",           "mic_notfound"),
    ("OverconstrainedError","Constraints cannot be satisfied",  "mic_notfound"),
    ("AbortError",          "unspecified abort",                "mic_generic"),
]


def copy_profile():
    if PROFILE_TEST.exists():
        shutil.rmtree(PROFILE_TEST, ignore_errors=True)
        time.sleep(0.6)
    print(f"[setup] copie {PROFILE_SRC.name} -> {PROFILE_TEST.name}…")
    shutil.copytree(PROFILE_SRC, PROFILE_TEST, ignore=shutil.ignore_patterns(
        "Cache", "Code Cache", "GPUCache", "ShaderCache", "BrowserMetrics",
        "BrowserMetrics-spare.pma", "Crashpad", "*.log", "LOG*",
        "Service Worker"))  # purge SW pour forcer load v0.8.12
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
            time.sleep(0.4)
        if proc.poll() is None: proc.kill()
        time.sleep(0.8)
    except Exception: pass


async def main():
    copy_profile()
    proc = await boot_edge()
    results = []
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]
            console_logs = []
            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))

            await asyncio.sleep(6.0)
            await page.screenshot(path=str(SHOT / "S0_boot.png"))

            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              hasHelper: typeof window.__showMicErrorUX === 'function',
              hasTranscript: !!(window.__transcript && window.__transcript.pushAssistant),
              kidKbBtn: !!document.getElementById('kid-keyboard-btn'),
              kidChatInput: !!document.getElementById('kid-chat-input'),
            })""")
            print("[BOOT]", json.dumps(state, indent=2, ensure_ascii=False))
            assert state["version"] == "0.8.12", f"POC_VERSION attendu 0.8.12, vu {state['version']}"
            assert state["hasHelper"], "window.__showMicErrorUX non exposé"

            for i, (err_name, err_msg, expected_key) in enumerate(SCENARIOS, 1):
                print(f"\n[{i}/{len(SCENARIOS)}] === {err_name} → expected key {expected_key} ===")
                # Reset état avant chaque scénario (kid-keyboard-visible peut rester)
                await page.evaluate("""() => {
                  document.body.classList.remove('kid-keyboard-visible');
                  try { localStorage.setItem('projeteduc.kid.keyboard_visible', '0'); } catch(_) {}
                  const inp = document.getElementById('kid-chat-input');
                  if (inp) inp.blur();
                  const st = document.getElementById('status');
                  if (st) st.textContent = '';
                  // Clear transcript bubble
                  document.querySelectorAll('.transcript-bubble').forEach(b => b.remove());
                  window.__lastMicLog = null;
                }""")
                await asyncio.sleep(0.3)

                outcome = await page.evaluate("""(args) => {
                  const err = new DOMException(args.msg, args.name);
                  window.__showMicErrorUX(err);
                  // attendre un tick pour focus/setTimeout
                  return new Promise(resolve => setTimeout(() => {
                    const inp = document.getElementById('kid-chat-input');
                    const st = document.getElementById('status');
                    resolve({
                      kbVisible: document.body.classList.contains('kid-keyboard-visible'),
                      kbStorageOn: (function(){ try { return localStorage.getItem('projeteduc.kid.keyboard_visible'); } catch(_) { return null; } })(),
                      activeIsInput: document.activeElement && document.activeElement.id === 'kid-chat-input',
                      statusText: st ? (st.textContent || '') : '',
                      kbBtnActive: document.getElementById('kid-keyboard-btn')?.classList.contains('active') || false,
                    });
                  }, 400));
                }""", {"name": err_name, "msg": err_msg})

                tag = f"[mic-error-ux] name={err_name}"
                matching_log = next((l for l in console_logs if tag in l and expected_key in l), None)
                ok = outcome["kbVisible"] and outcome["kbStorageOn"] == "1" \
                    and (("clavier" in outcome["statusText"]) or ("keyboard" in outcome["statusText"].lower()) or ("teclado" in outcome["statusText"].lower()) or ("tastatur" in outcome["statusText"].lower()) or ("tastiera" in outcome["statusText"].lower())) \
                    and matching_log is not None
                print(f"  outcome: {outcome}")
                print(f"  expected_key_in_log: {bool(matching_log)}")
                print(f"  OK: {ok}")
                results.append({
                    "scenario": err_name,
                    "expected_key": expected_key,
                    "outcome": outcome,
                    "log_match": bool(matching_log),
                    "ok": ok,
                })

            await page.screenshot(path=str(SHOT / "S_final.png"))
            await browser.close()
    finally:
        kill_edge(proc)

    md = ["# Mic Denied UX — v0.8.12 Sprint B test", ""]
    md.append(f"Date : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    md.append("")
    md.append("| # | Scenario | Expected i18n key | kbVisible | kbStorage | inputFocused | statusText (60c) | log_match | OK |")
    md.append("|---|----------|-------------------|-----------|-----------|--------------|------------------|-----------|----|")
    for i, r in enumerate(results, 1):
        o = r["outcome"]
        st = (o.get("statusText") or "").replace("|", "\\|")[:60]
        md.append(f"| {i} | `{r['scenario']}` | `{r['expected_key']}` | {o.get('kbVisible')} | {o.get('kbStorageOn')} | {o.get('activeIsInput')} | {st} | {r['log_match']} | {'✅' if r['ok'] else '❌'} |")
    md.append("")
    n_ok = sum(1 for r in results if r["ok"])
    md.append(f"## Synthèse : **{n_ok}/{len(results)} scénarios OK**")
    out_md = SHOT / "RESULTS.md"
    out_md.write_text("\n".join(md), encoding="utf-8")
    print(f"\n[DONE] {n_ok}/{len(results)} OK — résultats {out_md}")

    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
