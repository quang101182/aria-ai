"""Test harness : QuizGeo (Sprint 4D v0.7.2).

Vérifie :
  - 5 questions générées, types variés (capital/country/continent/flag)
  - submitAnswer correct = correct=true
  - submitAnswer wrong = correct=false, feedbackKind='wrong'
  - choices contient toujours expected (3 choix au total)
  - getSummary score cohérent
"""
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

        # ─── TEST 1 : 5 questions générées avec types variés ───
        out = await page.evaluate("""async () => {
            const { QuizGeo } = await import('/src/quiz/quiz_geo.js');
            const q = new QuizGeo();
            q.start({ count: 4, difficulty: 'medium' });
            const types = [];
            const choicesCounts = [];
            const promptsSample = [];
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                types.push(item.meta.type);
                choicesCounts.push(item.choices.length);
                promptsSample.push(item.prompt.slice(0, 60));
                q.submitAnswer(item.expected);  // tous corrects
            }
            return { types, choicesCounts, promptsSample, summary: q.getSummary() };
        }""")
        ok = (out['summary']['score'] == 100
              and len(out['types']) == 4
              and all(c == 3 for c in out['choicesCounts']))
        results.append(('quiz_geo_4q_all_correct', ok, out))

        # ─── TEST 2 : Wrong answer → feedbackKind=wrong ───
        out = await page.evaluate("""async () => {
            const { QuizGeo } = await import('/src/quiz/quiz_geo.js');
            const q = new QuizGeo();
            q.start({ count: 1, difficulty: 'easy' });
            const item = q.nextQuestion();
            const wrongChoice = item.choices.find(c => c !== item.expected);
            const r = q.submitAnswer(wrongChoice);
            return { correct: r.correct, feedbackKind: r.feedbackKind, expected: r.expected };
        }""")
        ok = (out['correct'] is False and out['feedbackKind'] == 'wrong')
        results.append(('quiz_geo_wrong_answer', ok, out))

        # ─── TEST 3 : Tous les choices contiennent expected ───
        out = await page.evaluate("""async () => {
            const { QuizGeo } = await import('/src/quiz/quiz_geo.js');
            const q = new QuizGeo();
            q.start({ count: 8, difficulty: 'medium' });
            let allHaveExpected = true;
            const failures = [];
            for (let i = 0; i < 8; i++) {
                const item = q.nextQuestion();
                if (!item) break;
                if (!item.choices.includes(item.expected)) {
                    allHaveExpected = false;
                    failures.push({ id: item.id, expected: item.expected, choices: item.choices });
                }
                q.submitAnswer(item.expected);
            }
            return { allHaveExpected, failures };
        }""")
        ok = out['allHaveExpected']
        results.append(('all_questions_have_expected_in_choices', ok, out))

        # ─── TEST 4 : Type de question varié (au moins 2 types différents sur 4 questions) ───
        # (déjà géré par test 1 mais on vérifie explicitement la rotation)
        out = await page.evaluate("""async () => {
            const { QuizGeo } = await import('/src/quiz/quiz_geo.js');
            const q = new QuizGeo();
            q.start({ count: 4, difficulty: 'medium' });
            const types = new Set();
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                types.add(item.meta.type);
                q.submitAnswer(item.expected);
            }
            return { uniqueTypes: types.size, types: Array.from(types) };
        }""")
        ok = out['uniqueTypes'] >= 3  # au moins 3 types différents sur 4
        results.append(('multiple_question_types', ok, out))

        await ctx.close()

    print()
    print('=' * 60)
    print('VERDICT — Sprint 4D QuizGeo (v0.7.2)')
    print('=' * 60)
    passed = 0
    for name, ok, detail in results:
        v = '✅' if ok else '❌'
        print(f'  {v} {name}')
        if not ok: print(f'     ↳ {str(detail)[:250]}')
        if ok: passed += 1
    print(f'\n{passed}/{len(results)} tests QuizGeo OK')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
