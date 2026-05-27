"""
Harness E2E user-réel — flow complet du chat avec stub /api/chat (sans dep Ollama).

Simule un enfant qui tape "Combien font 7 + 8 ?" → backend stubbé renvoie un SSE
contenant un finalText avec ponctuation forte → vérifie que le pipeline complet
applyMoodOnAvatar se déclenche via handleViaLLM (pas appel direct API mood).
"""
from __future__ import annotations
import asyncio, json, sys, time
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}"
USER_DATA = ROOT / ".playwright_data_e2e_emotions"


FINAL = "Bravo ! Tu as réussi, super travail ! 7 + 8 = 15."
SSE_BODY = (
    "data: " + json.dumps({"type": "meta", "mode": "local", "provider": None}) + "\n\n"
    "data: " + json.dumps({"type": "text", "delta": FINAL}) + "\n\n"
    "data: " + json.dumps({"type": "done", "final_text": FINAL}) + "\n\n"
)

INSTALL_PROBE = r"""
() => new Promise((res, rej) => {
  let t = 0;
  const c = () => {
    t++;
    if (window.head && window.__projeteduc_mood) {
      window.__moodCalls = [];
      const orig = window.head.setMood.bind(window.head);
      window.head.setMood = function(m){ window.__moodCalls.push({mood:m,t:Date.now()}); return orig(m); };
      res();
    } else if (t > 60) rej('not ready');
    else setTimeout(c, 500);
  };
  c();
})
"""

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width':1280,'height':800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        async def route_chat(route):
            await route.fulfill(
                status=200,
                headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"},
                body=SSE_BODY,
            )
        await ctx.route("**/api/chat", route_chat)
        await ctx.route("http://127.0.0.1:9100/api/chat", route_chat)

        WAV_HEADER = b'RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80>\x00\x00\x00}\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00'
        async def route_tts(route):
            await route.fulfill(status=200, headers={"Content-Type": "audio/wav"}, body=WAV_HEADER)
        await ctx.route("**/api/tts", route_tts)

        logs = []
        page.on('console', lambda msg: logs.append(f"[{msg.type}] {msg.text}"))
        page.on('pageerror', lambda e: logs.append(f"[pageerror] {e}"))
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await page.evaluate(INSTALL_PROBE)
        await asyncio.sleep(3.5)

        # Find the actual input + submit button
        ids = await page.evaluate("""() => {
          const inp = document.getElementById('say-input');
          return {
            inputExists: !!inp,
            placeholder: inp ? inp.placeholder : null,
          };
        }""")
        print("input info:", ids)

        # Reset trackers right before triggering
        await page.evaluate("""() => {
          window.__moodCalls = [];
          if (window.__projeteduc_mood) {
            window.__projeteduc_mood.state.lastSetAt = 0;
            window.__projeteduc_mood.state.lastMood = 'neutral';
          }
        }""")

        # Le chat est déclenché par le mic (STT) ou window.__handleUtterance directement.
        # On simule comme si l'enfant venait de parler "Combien font 7+8 ?"
        await page.evaluate("() => window.__handleUtterance('Combien font 7 plus 8 ?')")

        await asyncio.sleep(8)
        r = await page.evaluate("""() => ({
          calls: (window.__moodCalls||[]).map(c=>c.mood),
          state: window.__projeteduc_mood ? window.__projeteduc_mood.state : null,
          history: (window.chatHistory||[]).slice(-3).map(m => ({role:m.role, content:String(m.content||'').slice(0,200)})),
        })""")
        print("after submit:", json.dumps(r, ensure_ascii=False, indent=2))
        # Filter logs related to mood / chat / SSE
        rel = [l for l in logs if any(k in l.lower() for k in ['mood','chat','fallback','llm','utterance','tts','sse','reply'])]
        print("relevant logs:")
        for l in rel[-25:]: print(" ", l[:280])

        await ctx.close()
        passed = 'love' in r.get('calls', [])
        print("E2E PASS" if passed else "E2E FAIL")
        return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
