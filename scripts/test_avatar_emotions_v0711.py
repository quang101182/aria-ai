"""
Harness Playwright user-réel — v0.7.11 émotions avatar enrichies.

Règle d'or author : simuler un enfant comme s'il utilisait l'app, pas juste tester en isolation.
Tous les scénarios couvrent à la fois les exercices (tool_result) ET la conversation libre (signaux lexicaux).

T1 — Exercice quiz "Bravo ! Tu as réussi !" (2 matches lex + ! = 3 signaux) → celebrating/love
T2 — Conversation libre "Wow regarde, c'est génial !" (2 lex 'wow'+'génial' + ! = 3 signaux) → amazed/happy
T3 — Phrase isolée "wow" (1 lex + 0 punct = 1 signal, pas de tool) → SKIP (insufficient)
T4 — Hystérésis : 2 applies espacés de 1s → 2e SKIP (lock 3s)
T5 — Mode TSA actif → bypass total, head.setMood JAMAIS appelé
T6 — Reset post-tts.end : apply → tts.start/end via bus → wait 3.5s → setMood('neutral') auto
T7 — Conversation libre encouragement "Je suis fière de toi, tu fais des progrès" → proud/happy (sans tool, sans !)
T8 — Phrase neutre "C'est intéressant cette question." → SKIP (0 lex, 0 punct fort)
"""
from __future__ import annotations
import asyncio, json, sys
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
import time
URL = f"http://127.0.0.1:9100/src/index.html?nocache={int(time.time())}"
USER_DATA = ROOT / ".playwright_data_emotions"

INSTALL_PROBE = r"""
() => new Promise((resolve, reject) => {
  let tries = 0;
  const check = () => {
    tries++;
    if (window.head && window.__projeteduc_mood) {
      if (!window.__moodCalls) {
        window.__moodCalls = [];
        const orig = window.head.setMood ? window.head.setMood.bind(window.head) : null;
        window.head.setMood = function(m) {
          window.__moodCalls.push({ mood: m, t: performance.now() });
          if (orig) try { return orig(m); } catch (e) {}
        };
      }
      resolve({ ready: true, tries });
    } else if (tries > 60) reject(new Error('not ready'));
    else setTimeout(check, 500);
  };
  check();
})
"""

# RESET + apply atomique en 1 evaluate pour éviter les race conditions avec le boot loop
RUN_TEST_JS = r"""
(args) => {
  const { text, hasTool, forceTsa } = args;
  // Reset hygiénique
  window.__moodCalls = [];
  const st = window.__projeteduc_mood.state;
  st.lastSetAt = 0;
  st.lastMood = 'neutral';
  if (st.resetTimer) { clearTimeout(st.resetTimer); st.resetTimer = null; }
  document.body.classList.remove('ui-tsa');
  if (forceTsa) document.body.classList.add('ui-tsa');

  const moods = window.__projeteduc_mood.infer(text);
  const sig = window.__projeteduc_mood.signals(moods, text);
  const out = window.__projeteduc_mood.apply(moods, !!hasTool, text);
  return { moods, signals: sig, out, calls: window.__moodCalls.map(c => c.mood) };
}
"""

async def main():
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=True,
            viewport={'width': 1280, 'height': 800},
            args=['--autoplay-policy=no-user-gesture-required'])
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        page.on('console', lambda msg: None)
        await page.goto(URL, wait_until='domcontentloaded', timeout=15000)
        await page.evaluate(INSTALL_PROBE)
        # Attendre que le boot greet finisse (peut générer des appels mood)
        await asyncio.sleep(3.5)

        # T1
        r = await page.evaluate(RUN_TEST_JS, {'text': "Bravo ! Tu as réussi !", 'hasTool': False, 'forceTsa': False})
        results.append({
            'name': 'T1_quiz_celebrating',
            'text': "Bravo ! Tu as réussi !",
            'detected': r['moods'], 'signals': r['signals'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is True
                     and r['out'].get('mood') == 'celebrating'
                     and r['out'].get('headMood') == 'love'
                     and 'love' in r['calls']),
        })

        # T2 — Conversation libre
        r = await page.evaluate(RUN_TEST_JS, {'text': "Wow, regarde c'est génial !", 'hasTool': False, 'forceTsa': False})
        results.append({
            'name': 'T2_conv_libre_amazed',
            'text': "Wow, regarde c'est génial !",
            'detected': r['moods'], 'signals': r['signals'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is True
                     and r['out'].get('mood') == 'amazed'
                     and r['out'].get('headMood') == 'happy'
                     and 'happy' in r['calls']),
        })

        # T3 — 1 indice seul → skip
        r = await page.evaluate(RUN_TEST_JS, {'text': "wow", 'hasTool': False, 'forceTsa': False})
        results.append({
            'name': 'T3_single_signal_SKIP',
            'text': "wow",
            'detected': r['moods'], 'signals': r['signals'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is False
                     and r['out'].get('reason') == 'insufficient_signals'
                     and r['calls'] == []),
        })

        # T4 — Hystérésis : 1er apply OK, 2e à 1s SKIP
        r1 = await page.evaluate(RUN_TEST_JS, {'text': "Bravo ! Tu as réussi !", 'hasTool': False, 'forceTsa': False})
        await asyncio.sleep(1.0)
        # 2e sans reset (on veut tester l'hystérésis sur le state préservé)
        r2 = await page.evaluate(r"""
          (text) => {
            const moods = window.__projeteduc_mood.infer(text);
            const out = window.__projeteduc_mood.apply(moods, false, text);
            return { moods, out, calls: window.__moodCalls.map(c => c.mood) };
          }
        """, "Bravo ! Tu as réussi !")
        results.append({
            'name': 'T4_hysteresis_1s',
            'first': r1['out'], 'second': r2['out'], 'setMoodCalls': r2['calls'],
            'pass': (r1['out'].get('applied') is True
                     and r2['out'].get('applied') is False
                     and r2['out'].get('reason') == 'hysteresis'
                     and r2['calls'].count('love') == 1),
        })

        # T5 — TSA bypass
        r = await page.evaluate(RUN_TEST_JS, {'text': "Bravo ! Tu as réussi !", 'hasTool': True, 'forceTsa': True})
        results.append({
            'name': 'T5_tsa_bypass',
            'detected': r['moods'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is False
                     and r['out'].get('reason') == 'tsa'
                     and r['calls'] == []),
        })

        # T6 — Reset 3s post-tts.end
        await page.evaluate(RUN_TEST_JS, {'text': "Bravo ! Tu as réussi !", 'hasTool': False, 'forceTsa': False})
        # Maintenant simule le cycle TTS via bus
        await page.evaluate(r"""
          async () => {
            const bus = await import('./lib/status_bus.js').then(m => m.bus);
            bus.emit('tts.start', { text: 'test' });
            await new Promise(r => setTimeout(r, 200));
            bus.emit('tts.end');
          }
        """)
        await asyncio.sleep(3.6)
        r = await page.evaluate("() => ({ calls: window.__moodCalls.map(c => c.mood), lastMood: window.__projeteduc_mood.state.lastMood })")
        results.append({
            'name': 'T6_reset_neutral_post_tts',
            'setMoodCalls': r['calls'], 'lastMood': r['lastMood'],
            'pass': ('love' in r['calls'] and 'neutral' in r['calls'] and r['lastMood'] == 'neutral'),
        })

        # T7 — Conversation libre proud (sans ! sans tool, 2 matches lex)
        r = await page.evaluate(RUN_TEST_JS, {'text': "Je suis fière de toi, tu fais des progrès.", 'hasTool': False, 'forceTsa': False})
        results.append({
            'name': 'T7_conv_libre_proud_2lex_no_punct',
            'text': "Je suis fière de toi, tu fais des progrès.",
            'detected': r['moods'], 'signals': r['signals'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is True
                     and r['out'].get('mood') == 'proud'
                     and r['out'].get('headMood') == 'happy'),
        })

        # T8 — Phrase neutre → skip
        r = await page.evaluate(RUN_TEST_JS, {'text': "C'est intéressant cette idée.", 'hasTool': False, 'forceTsa': False})
        results.append({
            'name': 'T8_neutral_SKIP',
            'text': "C'est intéressant cette idée.",
            'detected': r['moods'], 'signals': r['signals'], 'apply': r['out'], 'setMoodCalls': r['calls'],
            'pass': (r['out'].get('applied') is False and r['calls'] == []),
        })

        await ctx.close()

    summary = {
        'total': len(results),
        'pass': sum(1 for r in results if r['pass']),
        'fail': sum(1 for r in results if not r['pass']),
        'results': results,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
