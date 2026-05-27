/**
 * QuizSession — interface (duck-typing) commune à toutes les matières.
 *
 * Une matière (maths, géo, langues…) implémente :
 *   start(opts) -> void               : initialise l'état
 *   nextQuestion() -> Question | null : null si plus de questions
 *   submitAnswer(raw) -> Outcome      : évalue + avance l'état
 *   getProgress() -> Progress
 *   isComplete() -> boolean
 *   getSummary() -> Summary
 *
 * Types :
 *   Question = {
 *     id: string,
 *     prompt: string,        // texte oral lu par l'avatar
 *     tokens: Array<{text:string, kind:'op'|'placeholder'|''}>,  // pour chalkboard.show()
 *     expected: number|string,
 *     difficulty: 'cp'|'ce1'|'ce2'|'cm1'|'custom',
 *     meta?: Object,
 *   }
 *   Outcome = {
 *     correct: boolean,
 *     expected: any,
 *     given: any,
 *     feedbackKind: 'correct'|'close'|'wrong'|'invalid',
 *     hint?: string,
 *   }
 *   Progress = { current, total, correct, incorrect, streak }
 *   Summary  = { score, total, correct, incorrect, durationMs, byDifficulty: {cp:..., ce1:...} }
 */

export class BaseQuizSession {
  constructor() {
    this._questions = [];
    this._current = 0;
    this._correct = 0;
    this._incorrect = 0;
    this._streak = 0;
    this._started_at = 0;
    this._history = [];
  }

  start({ count = 5 } = {}) {
    this._questions = [];
    this._current = 0;
    this._correct = 0;
    this._incorrect = 0;
    this._streak = 0;
    this._started_at = Date.now();
    this._history = [];
    this._buildQuestions(count);
  }

  _buildQuestions(_count) {
    throw new Error('subclass must override _buildQuestions');
  }

  nextQuestion() {
    if (this.isComplete()) return null;
    return this._questions[this._current];
  }

  submitAnswer(raw) {
    const q = this._questions[this._current];
    if (!q) return { correct: false, expected: null, given: raw, feedbackKind: 'invalid' };
    const outcome = this._evaluate(q, raw);
    if (outcome.correct) {
      this._correct += 1;
      this._streak += 1;
    } else if (outcome.feedbackKind !== 'invalid') {
      this._incorrect += 1;
      this._streak = 0;
    }
    if (outcome.feedbackKind !== 'invalid') {
      this._history.push({ question: q, outcome });
      this._current += 1;
    }
    return outcome;
  }

  _evaluate(_question, _raw) {
    throw new Error('subclass must override _evaluate');
  }

  getProgress() {
    return {
      current: this._current,
      total: this._questions.length,
      correct: this._correct,
      incorrect: this._incorrect,
      streak: this._streak,
    };
  }

  isComplete() {
    return this._current >= this._questions.length;
  }

  getSummary() {
    const byDifficulty = {};
    for (const h of this._history) {
      const d = h.question.difficulty || 'custom';
      byDifficulty[d] = byDifficulty[d] || { correct: 0, incorrect: 0 };
      if (h.outcome.correct) byDifficulty[d].correct += 1;
      else byDifficulty[d].incorrect += 1;
    }
    const total = this._questions.length;
    const score = total > 0 ? Math.round((this._correct / total) * 100) : 0;
    return {
      score,
      total,
      correct: this._correct,
      incorrect: this._incorrect,
      durationMs: Date.now() - this._started_at,
      byDifficulty,
    };
  }
}
