/**
 * QuizMaths — implémentation de QuizSession pour les maths jeune public.
 *
 * Difficultés (alignées Éducation nationale FR) :
 *   - cp   : additions/soustractions 1-10 résultat ≤ 10
 *   - ce1  : additions/soustractions 1-20, multiplications 2/5/10
 *   - ce2  : additions/soustractions 1-100, multiplications table 1-10
 *   - cm1  : 4 opérations, divisions exactes table 1-10
 *
 * Anti-répétition : conserve les 5 dernières expressions, refuse les exacts doublons.
 * Phrasing : pool de templates FR avec emojis pour varier (rotation tour-par-tour).
 */

const PHRASING_FR = [
  ({a,op,b}) => `Combien font ${a} ${op} ${b} ?`,
  ({a,op,b}) => `Calcule ${a} ${op} ${b}.`,
  ({a,op,b}) => `Quel est le résultat de ${a} ${op} ${b} ?`,
  ({a,op,b}) => `${a} ${op} ${b}, ça fait combien ?`,
  ({a,op,b}) => `Si tu fais ${a} ${op} ${b}, qu'est-ce que tu trouves ?`,
];

const VISUAL_OBJECTS = ['🍎', '🐰', '⭐', '🚗', '🌸', '🐟', '🍪', '🎈'];

const OP_TO_SYMBOL = { add: '+', sub: '-', mul: '×', div: '÷' };

function _rand(min, max) {
  return Math.floor(Math.random() * (max - min + 1)) + min;
}

function _generateAddition(maxResult) {
  let a = _rand(1, maxResult - 1);
  let b = _rand(1, maxResult - a);
  return { a, b, op: 'add', expected: a + b };
}

function _generateSubtraction(maxA) {
  let a = _rand(2, maxA);
  let b = _rand(1, a - 1);
  return { a, b, op: 'sub', expected: a - b };
}

function _generateMultiplication(tables) {
  const t = tables[_rand(0, tables.length - 1)];
  const b = _rand(2, 10);
  return { a: t, b, op: 'mul', expected: t * b };
}

function _generateDivision(maxTable) {
  const divisor = _rand(2, maxTable);
  const quotient = _rand(2, 10);
  return { a: divisor * quotient, b: divisor, op: 'div', expected: quotient };
}

const DIFFICULTY_GENERATORS = {
  cp: () => {
    return Math.random() < 0.6 ? _generateAddition(10) : _generateSubtraction(10);
  },
  ce1: () => {
    const r = Math.random();
    if (r < 0.45) return _generateAddition(20);
    if (r < 0.85) return _generateSubtraction(20);
    return _generateMultiplication([2, 5, 10]);
  },
  ce2: () => {
    const r = Math.random();
    if (r < 0.30) return _generateAddition(100);
    if (r < 0.55) return _generateSubtraction(100);
    return _generateMultiplication([2,3,4,5,6,7,8,9,10]);
  },
  cm1: () => {
    const r = Math.random();
    if (r < 0.25) return _generateAddition(1000);
    if (r < 0.45) return _generateSubtraction(1000);
    if (r < 0.75) return _generateMultiplication([2,3,4,5,6,7,8,9,10]);
    return _generateDivision(10);
  },
};

import { BaseQuizSession } from './quiz_session.js';

export class QuizMaths extends BaseQuizSession {
  constructor({ language = 'fr' } = {}) {
    super();
    this._language = language;
    this._difficulty = 'cp';
    this._objectIdx = 0;
    this._templateIdx = 0;
  }

  start({ count = 5, difficulty = 'cp' } = {}) {
    if (!DIFFICULTY_GENERATORS[difficulty]) {
      throw new Error(`difficulty inconnue: ${difficulty}`);
    }
    this._difficulty = difficulty;
    this._objectIdx = _rand(0, VISUAL_OBJECTS.length - 1);
    this._templateIdx = _rand(0, PHRASING_FR.length - 1);
    super.start({ count });
  }

  _buildQuestions(count) {
    const gen = DIFFICULTY_GENERATORS[this._difficulty];
    const seen = new Set();
    const safety = count * 10;
    let attempts = 0;
    while (this._questions.length < count && attempts < safety) {
      attempts += 1;
      const q = gen();
      const key = `${q.a}${q.op}${q.b}`;
      if (seen.has(key)) continue;
      seen.add(key);
      this._questions.push(this._formatQuestion(q));
    }
    if (this._questions.length === 0) {
      throw new Error('quiz_maths: 0 question générée');
    }
  }

  _formatQuestion(q) {
    const symbol = OP_TO_SYMBOL[q.op];
    const template = PHRASING_FR[this._templateIdx % PHRASING_FR.length];
    this._templateIdx += 1;
    const prompt = template({ a: q.a, op: symbol, b: q.b });
    const tokens = [
      { text: String(q.a), kind: '' },
      { text: symbol, kind: 'op' },
      { text: String(q.b), kind: '' },
      { text: '=', kind: 'op' },
      { text: '?', kind: 'placeholder' },
    ];
    const obj = VISUAL_OBJECTS[this._objectIdx % VISUAL_OBJECTS.length];
    this._objectIdx += 1;
    return {
      id: `m_${q.a}${q.op}${q.b}_${Date.now()}_${Math.floor(Math.random()*1000)}`,
      prompt,
      tokens,
      expected: q.expected,
      difficulty: this._difficulty,
      meta: { op: q.op, a: q.a, b: q.b, visualSymbol: obj, language: this._language },
    };
  }

  _evaluate(question, raw) {
    if (raw === null || raw === undefined || raw === '') {
      return { correct: false, expected: question.expected, given: raw, feedbackKind: 'invalid' };
    }
    const parsed = this._parseAnswer(raw);
    if (parsed === null) {
      return { correct: false, expected: question.expected, given: raw, feedbackKind: 'invalid', hint: 'reponse non numerique' };
    }
    const correct = parsed === question.expected;
    let feedbackKind;
    if (correct) feedbackKind = 'correct';
    else if (Math.abs(parsed - question.expected) <= 1) feedbackKind = 'close';
    else feedbackKind = 'wrong';
    return { correct, expected: question.expected, given: parsed, feedbackKind };
  }

  _parseAnswer(raw) {
    if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
    const s = String(raw).trim().toLowerCase();
    if (!s) return null;
    const direct = Number(s.replace(/\s+/g, '').replace(',', '.'));
    if (Number.isFinite(direct)) return direct;
    const WORDS_FR = {
      'zero':0,'zéro':0,'un':1,'une':1,'deux':2,'trois':3,'quatre':4,'cinq':5,
      'six':6,'sept':7,'huit':8,'neuf':9,'dix':10,'onze':11,'douze':12,
      'treize':13,'quatorze':14,'quinze':15,'seize':16,'vingt':20,'trente':30,
      'quarante':40,'cinquante':50,'soixante':60,'cent':100,'mille':1000,
    };
    if (s in WORDS_FR) return WORDS_FR[s];
    return null;
  }
}
