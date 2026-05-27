"""Test harness : QuizSciences + QuizFrancais + QuizHistoire + QuizRegistry."""
from __future__ import annotations
import asyncio, sys
from pathlib import Path

try: sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent


async def main():
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(ROOT / '.playwright_data'),
            headless=False, viewport={'width':1280,'height':800})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto('http://127.0.0.1:9100/src/index.html', wait_until='domcontentloaded')
        await asyncio.sleep(2)

        # ─── TEST 1 : QuizRegistry liste 5 matières ───
        out = await page.evaluate("""async () => {
            await import('/src/quiz/quiz_registry.js');
            return { subjects: window.__quizRegistry.list(),
                     hasGeo: window.__quizRegistry.has('geographie'),
                     metaMaths: window.__quizRegistry.getMeta('maths') };
        }""")
        ok = (len(out['subjects']) >= 5 and out['hasGeo']
              and out['metaMaths'] is not None and out['metaMaths'].get('emoji') == '🧮')
        results.append(('registry_lists_5_subjects', ok, out))

        # ─── TEST 2 : QuizSciences 5q toutes correctes ───
        out = await page.evaluate("""async () => {
            await import('/src/quiz/quiz_registry.js');
            const q = window.__quizRegistry.create('sciences');
            q.start({ count: 5 });
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                q.submitAnswer(item.expected);
            }
            const summary = q.getSummary();
            // Cherche au moins 2 types différents
            return { score: summary.score, total: summary.total, byDiff: summary.byDifficulty };
        }""")
        ok = (out['score'] == 100 and out['total'] == 5)
        results.append(('quiz_sciences_all_correct', ok, out))

        # ─── TEST 3 : QuizFrancais 5q toutes correctes ───
        out = await page.evaluate("""async () => {
            await import('/src/quiz/quiz_registry.js');
            const q = window.__quizRegistry.create('francais');
            q.start({ count: 5 });
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                q.submitAnswer(item.expected);
            }
            return { score: q.getSummary().score };
        }""")
        ok = (out['score'] == 100)
        results.append(('quiz_francais_all_correct', ok, out))

        # ─── TEST 4 : QuizHistoire 5q toutes correctes ───
        out = await page.evaluate("""async () => {
            await import('/src/quiz/quiz_registry.js');
            const q = window.__quizRegistry.create('histoire');
            q.start({ count: 5 });
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                q.submitAnswer(item.expected);
            }
            return { score: q.getSummary().score };
        }""")
        ok = (out['score'] == 100)
        results.append(('quiz_histoire_all_correct', ok, out))

        # ─── TEST 5 : Chaque quiz a choices avec expected ───
        out = await page.evaluate("""async () => {
            await import('/src/quiz/quiz_registry.js');
            const subjects = ['sciences', 'francais', 'histoire', 'geographie', 'maths'];
            const issues = [];
            for (const s of subjects) {
                const q = window.__quizRegistry.create(s);
                q.start({ count: 3 });
                while (!q.isComplete()) {
                    const item = q.nextQuestion();
                    if (!item) break;
                    // maths quiz n'utilise pas choices (réponse libre), skip check
                    if (s !== 'maths' && (!item.choices || !item.choices.includes(item.expected))) {
                        issues.push({ s, id: item.id, expected: item.expected, choices: item.choices });
                    }
                    q.submitAnswer(item.expected);
                }
            }
            return { issuesCount: issues.length, issues: issues.slice(0, 5) };
        }""")
        ok = (out['issuesCount'] == 0)
        results.append(('all_quiz_choices_contain_expected', ok, out))

        await ctx.close()

    print('\n' + '=' * 60)
    print('VERDICT — Sprint 4E+4F+4G+4H Quiz multi-matières (v0.7.3)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok: print(f'     ↳ {str(detail)[:300]}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} tests Quiz multi OK')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
