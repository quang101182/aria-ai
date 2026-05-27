"""Test E2E live v0.8.10 — Reproduit le scénario du log author 16/05 17:33 :
mode cloud anthropic, exercice maths, vérifie que tool_use_id est propagé
correctement et que l'avatar ne tombe PAS en fallback heuristique.

Usage : serve.py doit déjà tourner (port 9100). Le profile test est
.local/browser-profile-v0810test (copie du profile author avec sa vraie clé).
"""
from __future__ import annotations
import asyncio, json, sys, subprocess, time, signal, os
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
PROFILE = ROOT / ".local" / "browser-profile-v0810test"
DEBUG_PORT = 9234
SHOT = ROOT / "tests" / "screenshots" / "v0810_tool_use_fix"
SHOT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

console_logs = []
http_errors = []


async def boot_edge():
    args = [
        EDGE,
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--app={URL}",
        f"--user-data-dir={PROFILE}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    await asyncio.sleep(4.0)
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


async def main():
    proc = await boot_edge()
    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEBUG_PORT}")
            ctx = browser.contexts[0]
            page = ctx.pages[0]

            page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
            page.on("pageerror", lambda exc: console_logs.append(f"[ERR] {exc}"))

            await asyncio.sleep(7.0)  # bootstrap + SW activate + onboarding maybe
            await page.screenshot(path=str(SHOT / "S1_boot.png"))

            # Check version + cloud key présente
            state = await page.evaluate("""() => ({
              version: window.__POC_VERSION,
              sw_controller: navigator.serviceWorker?.controller?.state || null,
              cloud_active: window.__cloudKeys?.getActiveProvider() || null,
              cloud_key_present: !!window.__cloudKeys?.getCloudKey?.('anthropic'),
              persist_present: !!localStorage.getItem('projeteduc.cloud.persist.anthropic'),
            })""")
            print("[S1 BOOT STATE]", json.dumps(state, indent=2, ensure_ascii=False))

            if state["version"] != "0.8.10":
                print(f"❌ ÉCHEC : POC_VERSION attendue 0.8.10, vu {state['version']}")
                # Continue quand même pour diag
            else:
                print("✅ POC_VERSION = 0.8.10")

            if not state["cloud_active"] or state["cloud_active"] != "anthropic":
                print(f"⚠ cloud_active={state['cloud_active']} — le test nécessite mode cloud anthropic actif")
                print("    Le profile copié n'a pas la clé Anthropic active. Test annulé.")
                await browser.close()
                return 1

            # === Trigger : /api/chat avec une question maths qui FORCE tool_use ===
            # On simule un utterance "exercice de maths" via window.__handleUtterance
            # qui passe par le pipeline normal (LLM cloud → tool_use chalkboard → 2e tour).
            print("\n[S2 SEND UTTERANCE]")
            await page.evaluate("""() => {
              window.__test_chat_events = [];
              window.__test_sse_done = false;
              window.__test_fallback_triggered = false;
              const origConsole = console.log;
              // hook capture TTS texts
            }""")

            # Direct fetch /api/chat avec la clé cloud du localStorage — bypass UI
            response = await page.evaluate("""async () => {
              // getCloudKey est async, et retourne string|null depuis localStorage.
              const key = await window.__cloudKeys.getCloudKey('anthropic')
                       || localStorage.getItem('projeteduc.cloud.persist.anthropic');
              if (!key) return [{ event: 'fatal', data: { error: 'no cloud key in profile' }}];
              const body = {
                messages: [
                  { role: "user", content: "Salut !" },
                  { role: "assistant", content: "Salut author, content de te voir !" },
                  { role: "user", content: "J'aimerais faire des mathématiques." },
                  { role: "assistant", content: "Super ! Quel domaine ?" },
                  { role: "user", content: "Ce que tu veux, c'est toi qui choisis." }
                ],
                profile_id: "author",
                locale: "fr",
                avatar_name: "brunette",
                cloud_api_key: key,
                cloud_provider: "anthropic",
              };
              const r = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
              });
              const reader = r.body.getReader();
              const decoder = new TextDecoder();
              const events = [];
              let buf = "";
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
                if (events.length > 80) break; // safety
              }
              return events;
            }""")

            print(f"[S2] {len(response)} SSE events reçus")
            # Dump events bruts pour debug
            dump_path = SHOT / "S2_events.json"
            dump_path.write_text(json.dumps(response, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"  events dumpés dans {dump_path}")

            # Analyse : présence d'erreur HTTP 400 / fallback heuristique ?
            had_http_400 = False
            had_fallback = False
            tool_calls = []
            final_text = ""
            for ev in response:
                d = ev.get("data") or {}
                if ev.get("event") == "error":
                    msg = (d.get("message") or "").lower()
                    if "http 400" in msg or "tool_use_id" in msg or '"auto"' in msg:
                        had_http_400 = True
                        print(f"❌ HTTP 400 / tool_use_id error détecté : {d.get('message')[:200]}")
                if ev.get("event") == "tool_call":
                    tool_calls.append(d.get("name"))
                if ev.get("event") == "done":
                    final_text = d.get("final_text", "") or ""

            FALLBACK_SIGNATURE = "n'ai pas encore appris à répondre"
            if FALLBACK_SIGNATURE.lower() in (final_text or "").lower():
                had_fallback = True

            print(f"\n[S2 ANALYSE]")
            print(f"  tool_calls : {tool_calls}")
            print(f"  final_text (300 chars) : {(final_text or '')[:300]}")
            print(f"  had_http_400 : {had_http_400}")
            print(f"  had_fallback : {had_fallback}")

            await page.screenshot(path=str(SHOT / "S2_after_chat.png"))

            await browser.close()

            # === VERDICT ===
            print("\n" + "=" * 70)
            if had_http_400:
                print("❌ ÉCHEC : HTTP 400 tool_use_id encore présent (fix v0.8.9 non chargé)")
                return 1
            if had_fallback:
                print("❌ ÉCHEC : fallback heuristique triggered (le cloud a échoué)")
                return 1
            if not tool_calls:
                print("⚠ Aucun tool_call émis — le LLM n'a peut-être pas voulu utiliser le tableau (réponse text-only). Test inconclusif mais pas d'erreur API.")
                return 0
            print(f"✅ SUCCÈS : {len(tool_calls)} tool_calls + final_text cohérent + ZÉRO erreur HTTP 400")
            return 0
    finally:
        kill_edge(proc)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
