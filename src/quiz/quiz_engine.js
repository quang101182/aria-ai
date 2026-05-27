/**
 * QuizEngine — state machine pilotant une QuizSession + UI (chalkboard + bus).
 *
 * Mode B (exercice scripté) : pas d'appel LLM avec tools. Le QuizEngine pilote
 * directement le chalkboard via les méthodes window.__chalkboard.* et émet des
 * événements sur StatusBus pour l'avatar (encouragement, célébration…).
 *
 * Le LLM est utilisé UNIQUEMENT en paraphrase 1-phrase (encouragement après correct,
 * remediation après wrong). Toutes les questions sont locales = 0 fuite tools + latence faible.
 *
 * States :
 *   IDLE           : aucune session en cours
 *   QUESTION       : question affichée, en attente d'une réponse
 *   FEEDBACK       : feedback affiché (correct / wrong / close)
 *   DONE           : quiz terminé, summary disponible
 *
 * Events émis sur bus :
 *   quiz.start           {session, count, difficulty}
 *   quiz.question        {question, progress}
 *   quiz.answer.correct  {question, outcome, progress}
 *   quiz.answer.wrong    {question, outcome, progress}
 *   quiz.answer.close    {question, outcome, progress}
 *   quiz.answer.invalid  {question, outcome}
 *   quiz.complete        {summary}
 *   quiz.abort           {reason}
 */
import { bus } from '../lib/status_bus.js';

const STATE = {
  IDLE: 'idle',
  QUESTION: 'question',
  FEEDBACK: 'feedback',
  DONE: 'done',
};

export class QuizEngine {
  constructor({ chalkboard = null } = {}) {
    this._state = STATE.IDLE;
    this._session = null;
    this._chalkboard = chalkboard || (typeof window !== 'undefined' ? window.__chalkboard : null);
    this._lastQuestion = null;
  }

  get state() { return this._state; }
  get session() { return this._session; }

  start(session, opts = {}) {
    if (!session || typeof session.start !== 'function') {
      throw new Error('QuizEngine.start: session invalide');
    }
    this._session = session;
    this._session.start(opts);
    this._state = STATE.QUESTION;
    bus.emit('quiz.start', {
      session: session.constructor?.name || 'QuizSession',
      count: opts.count ?? null,
      difficulty: opts.difficulty ?? null,
    });
    this._presentNext();
    return this.snapshot();
  }

  _presentNext() {
    if (!this._session) return;
    if (this._session.isComplete()) {
      this._state = STATE.DONE;
      const summary = this._session.getSummary();
      this._clearBoard();
      bus.emit('quiz.complete', { summary });
      // v0.6.3 — Humeur fin de quiz : amazed + celebrating si bon score (≥75%), confused sinon
      if (summary && typeof summary.score === 'number') {
        if (summary.score >= 75) {
          bus.emit('avatar.amazed', { duration: 1800 });
          setTimeout(() => bus.emit('avatar.celebrating', { duration: 2200 }), 600);
        } else if (summary.score >= 50) {
          bus.emit('avatar.amazed', { duration: 1500 });
        } else {
          bus.emit('avatar.confused', { duration: 1500 });
        }
      }
      return;
    }
    const q = this._session.nextQuestion();
    if (!q) {
      this._state = STATE.DONE;
      bus.emit('quiz.complete', { summary: this._session.getSummary() });
      return;
    }
    this._lastQuestion = q;
    this._state = STATE.QUESTION;
    this._showOnBoard(q);
    bus.emit('quiz.question', { question: q, progress: this._session.getProgress() });
  }

  submitAnswer(raw) {
    if (this._state !== STATE.QUESTION) {
      return { ok: false, error: `state=${this._state} (attendu QUESTION)` };
    }
    const outcome = this._session.submitAnswer(raw);
    const progress = this._session.getProgress();
    if (outcome.feedbackKind === 'invalid') {
      bus.emit('quiz.answer.invalid', { question: this._lastQuestion, outcome });
      return { ok: false, outcome, progress, state: this._state };
    }
    this._state = STATE.FEEDBACK;
    if (outcome.correct) {
      this._revealBoard(outcome.expected);
      bus.emit('quiz.answer.correct', { question: this._lastQuestion, outcome, progress });
      // v0.6.3 — Humeur avatar pour feedback enfant (vote 3-LLM : feedback corporel + bulle)
      bus.emit('avatar.celebrating', { duration: 1400 });
    } else if (outcome.feedbackKind === 'close') {
      bus.emit('quiz.answer.close', { question: this._lastQuestion, outcome, progress });
      bus.emit('avatar.confused', { duration: 900 });
    } else {
      bus.emit('quiz.answer.wrong', { question: this._lastQuestion, outcome, progress });
      bus.emit('avatar.confused', { duration: 1200 });
    }
    setTimeout(() => this._presentNext(), 1200);
    return { ok: true, outcome, progress, state: this._state };
  }

  abort(reason = 'user_cancel') {
    if (this._state === STATE.IDLE) return;
    this._state = STATE.IDLE;
    this._clearBoard();
    bus.emit('quiz.abort', { reason });
  }

  snapshot() {
    return {
      state: this._state,
      progress: this._session ? this._session.getProgress() : null,
      lastQuestion: this._lastQuestion,
      complete: this._session ? this._session.isComplete() : false,
    };
  }

  _showOnBoard(q) {
    if (!this._chalkboard || typeof this._chalkboard.show !== 'function') return;
    try {
      this._chalkboard.show(q.tokens);
      if (typeof this._chalkboard.question === 'function' && q.prompt) {
        this._chalkboard.question(q.prompt);
      }
    } catch (e) {
      console.error('[quiz] chalkboard.show err', e);
    }
  }

  _revealBoard(value) {
    if (!this._chalkboard || typeof this._chalkboard.reveal !== 'function') return;
    try { this._chalkboard.reveal(String(value)); } catch (e) { console.error('[quiz] reveal err', e); }
  }

  _clearBoard() {
    if (!this._chalkboard || typeof this._chalkboard.clear !== 'function') return;
    try { this._chalkboard.clear(); } catch (e) { /* ignore */ }
  }
}

// Expose pour harness CDP + debug
if (typeof window !== 'undefined') {
  window.QuizEngine = QuizEngine;
}
