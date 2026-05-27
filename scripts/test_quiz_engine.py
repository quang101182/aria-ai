"""Test harness Playwright VISUEL : valide quiz_engine + quiz_maths.

Charge index.html (déjà bootstrappé), importe dynamiquement les modules ESM
quiz, exerce la state machine et vérifie :
  - QuizMaths.start({count:5, difficulty:'cp'}) génère 5 questions distinctes
  - submitAnswer(expected) → correct=true, streak++ via QuizSession
  - submitAnswer(wrong)    → correct=false, streak reset
  - submitAnswer(expected-1) → feedbackKind='close'
  - getSummary() après complete cohérent
  - QuizEngine.start() bind correctement sur chalkboard (tokens affichés)
  - QuizEngine.submitAnswer correcte → reveal sur chalkboard
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:9100/src/index.html"
USER_DATA = ROOT / ".playwright_data"


async def main():
    results = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=str(USER_DATA), headless=False,
            viewport={"width": 1280, "height": 800},
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        console = []
        page.on("console", lambda m: console.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: console.append(f"[PAGEERROR] {e}"))

        print(f"[diag] navigate → {URL}")
        await page.goto(URL, wait_until="domcontentloaded", timeout=15000)
        await asyncio.sleep(1.5)

        # ─── 1) QuizMaths pur (sans engine) — unitaire ───
        out = await page.evaluate("""
        async () => {
            const { QuizMaths } = await import('/src/quiz/quiz_maths.js');
            const q = new QuizMaths({ language: 'fr' });
            q.start({ count: 5, difficulty: 'cp' });
            const collected = [];
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                collected.push({ id: item.id, prompt: item.prompt, expected: item.expected, tokens: item.tokens });
                q.submitAnswer(item.expected); // toujours répondre juste
            }
            return {
                generated: collected.length,
                summary: q.getSummary(),
                progress: q.getProgress(),
                firstQ: collected[0] || null,
            };
        }
        """)
        ok_1 = (out.get("generated") == 5
                and out["summary"].get("score") == 100
                and out["summary"].get("correct") == 5
                and out["progress"].get("streak") == 5)
        print(f"  T1 quiz_maths_all_correct: gen={out['generated']} score={out['summary']['score']} streak={out['progress']['streak']} → {'OK' if ok_1 else 'FAIL'}")
        if out.get("firstQ"):
            print(f"     example: prompt='{out['firstQ']['prompt']}' expected={out['firstQ']['expected']}")
        results.append(("quiz_maths_all_correct", ok_1))

        # ─── 2) QuizMaths : mauvaise réponse → close vs wrong ───
        out2 = await page.evaluate("""
        async () => {
            const { QuizMaths } = await import('/src/quiz/quiz_maths.js');
            const q = new QuizMaths();
            q.start({ count: 3, difficulty: 'cp' });
            const events = [];
            // Q1: répondre +1 → close
            const q1 = q.nextQuestion();
            const o1 = q.submitAnswer(q1.expected + 1);
            events.push({ kind: o1.feedbackKind, correct: o1.correct, expected: q1.expected, given: o1.given });
            // Q2: répondre wildly off → wrong
            const q2 = q.nextQuestion();
            const o2 = q.submitAnswer(q1.expected + 100);
            events.push({ kind: o2.feedbackKind, correct: o2.correct });
            // Q3: répondre juste → correct
            const q3 = q.nextQuestion();
            const o3 = q.submitAnswer(q3.expected);
            events.push({ kind: o3.feedbackKind, correct: o3.correct });
            return { events, progress: q.getProgress() };
        }
        """)
        kinds = [e["kind"] for e in out2["events"]]
        ok_2 = kinds == ["close", "wrong", "correct"] and out2["progress"]["correct"] == 1 and out2["progress"]["incorrect"] == 2
        print(f"  T2 feedback_kinds_correct: kinds={kinds} progress={out2['progress']} → {'OK' if ok_2 else 'FAIL'}")
        results.append(("feedback_kinds_correct", ok_2))

        # ─── 3) QuizMaths : reponse texte ("cinq") ───
        out3 = await page.evaluate("""
        async () => {
            const { QuizMaths } = await import('/src/quiz/quiz_maths.js');
            const q = new QuizMaths();
            q.start({ count: 1, difficulty: 'cp' });
            // Force expected = 5 en bouclant
            let tries = 0;
            while (q.nextQuestion()?.expected !== 5 && tries < 200) {
                q.start({ count: 1, difficulty: 'cp' });
                tries += 1;
            }
            const item = q.nextQuestion();
            if (!item || item.expected !== 5) return { found: false };
            const oWord = q.submitAnswer('cinq');
            return { found: true, correct: oWord.correct, given: oWord.given, expected: item.expected };
        }
        """)
        ok_3 = out3.get("found") and out3.get("correct") is True and out3.get("given") == 5
        print(f"  T3 word_answer_fr 'cinq'=5: {out3} → {'OK' if ok_3 else 'FAIL'}")
        results.append(("word_answer_fr", ok_3))

        # ─── 4) QuizEngine + chalkboard intégration ───
        out4 = await page.evaluate("""
        async () => {
            const { QuizEngine } = await import('/src/quiz/quiz_engine.js');
            const { QuizMaths }  = await import('/src/quiz/quiz_maths.js');
            const engine = new QuizEngine({ chalkboard: window.__chalkboard });
            const events = [];
            const off = window.__bus.on('*', (data, entry) => events.push(entry.event));
            engine.start(new QuizMaths(), { count: 2, difficulty: 'cp' });
            const stateAfterStart = engine.state;
            const snap = engine.snapshot();
            // Lis chalkboard DOM (devrait afficher tokens question 1)
            const root = document.querySelector('.chalkboard-root');
            const tokens = root ? Array.from(root.querySelectorAll('.cb-token')).map(t => t.textContent) : [];
            // Soumet bonne réponse
            const res = engine.submitAnswer(snap.lastQuestion.expected);
            off();
            return {
                stateAfterStart,
                stateAfterAnswer: engine.state,
                tokens,
                tokensCount: tokens.length,
                hadQuizStart: events.includes('quiz.start'),
                hadQuizQuestion: events.includes('quiz.question'),
                hadCorrect: events.includes('quiz.answer.correct'),
                progressAfterCorrect: res.progress,
            };
        }
        """)
        ok_4 = (out4.get("stateAfterStart") == "question"
                and out4.get("tokensCount") >= 4
                and out4.get("hadQuizStart") and out4.get("hadQuizQuestion") and out4.get("hadCorrect")
                and out4["progressAfterCorrect"]["correct"] == 1)
        print(f"  T4 engine_integration_chalkboard: state={out4.get('stateAfterStart')} tokens={out4.get('tokens')} events_ok={out4.get('hadQuizStart')}/{out4.get('hadQuizQuestion')}/{out4.get('hadCorrect')} → {'OK' if ok_4 else 'FAIL'}")
        results.append(("engine_integration_chalkboard", ok_4))

        # ─── 5) QuizMaths anti-répétition : 5 questions toutes distinctes ───
        out5 = await page.evaluate("""
        async () => {
            const { QuizMaths } = await import('/src/quiz/quiz_maths.js');
            const q = new QuizMaths();
            q.start({ count: 5, difficulty: 'cp' });
            const keys = [];
            while (!q.isComplete()) {
                const item = q.nextQuestion();
                if (!item) break;
                keys.push(`${item.meta.a}${item.meta.op}${item.meta.b}`);
                q.submitAnswer(0);
            }
            return { keys, uniq: new Set(keys).size };
        }
        """)
        ok_5 = out5.get("uniq") == 5
        print(f"  T5 anti_repetition: keys={out5.get('keys')} uniq={out5.get('uniq')} → {'OK' if ok_5 else 'FAIL'}")
        results.append(("anti_repetition", ok_5))

        # Sauvegarde rapport
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = ROOT / "tests" / "screenshots" / f"quiz_{ts}_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps({"results": results, "console": console}, ensure_ascii=False, indent=2), encoding="utf-8")
        await page.screenshot(path=str(ROOT / "tests" / "screenshots" / f"quiz_{ts}.png"), full_page=False)
        await ctx.close()

    print("\n" + "=" * 40)
    print("VERDICT")
    print("=" * 40)
    passed = 0
    for name, ok in results:
        print(f"  {'OK' if ok else 'FAIL'} : {name}")
        if ok: passed += 1
    print(f"\n{passed}/{len(results)} passed\n")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
