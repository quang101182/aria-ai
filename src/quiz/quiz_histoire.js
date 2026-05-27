/**
 * QuizHistoire — chronologie, personnages, périodes.
 * Adapté primary_high → high (skill_tree préhistoire → guerres mondiales).
 */
import { BaseQuizSession } from './quiz_session.js';

const EVENTS = [
  { event: 'Découverte de l\'Amérique',  year: 1492,  period: 'Renaissance',   who: 'Christophe Colomb' },
  { event: 'Révolution française',         year: 1789,  period: 'Lumières',      who: 'le peuple parisien' },
  { event: 'Première Guerre mondiale',     year: 1914,  period: 'XXe siècle',    who: 'les puissances européennes' },
  { event: 'Fin de la Seconde Guerre mondiale', year: 1945, period: 'XXe siècle', who: 'Alliés / Axe' },
  { event: 'Premier homme sur la Lune',    year: 1969,  period: 'XXe siècle',    who: 'Neil Armstrong' },
  { event: 'Construction des pyramides de Gizeh', year: -2500, period: 'Antiquité', who: 'les Égyptiens' },
  { event: 'Fondation de Rome',             year: -753,  period: 'Antiquité',    who: 'Romulus (légende)' },
  { event: 'Sacre de Charlemagne',          year: 800,   period: 'Moyen Âge',    who: 'le pape Léon III' },
  { event: 'Guerre de Cent Ans (fin)',     year: 1453,  period: 'Moyen Âge',    who: 'France et Angleterre' },
];

const PERSONAGES = [
  { name: 'Jules César',           role: 'général romain' },
  { name: 'Cléopâtre',              role: 'reine d\'Égypte' },
  { name: 'Léonard de Vinci',       role: 'peintre et inventeur' },
  { name: 'Napoléon Bonaparte',     role: 'empereur français' },
  { name: 'Marie Curie',            role: 'scientifique (radioactivité)' },
  { name: 'Albert Einstein',        role: 'physicien (relativité)' },
  { name: 'Mahatma Gandhi',         role: 'leader de l\'indépendance indienne' },
  { name: 'Louis XIV',              role: 'roi de France (le Roi-Soleil)' },
];

const PERIODS_ORDER = ['Préhistoire', 'Antiquité', 'Moyen Âge', 'Renaissance', 'XVIIIe siècle', 'XIXe siècle', 'XXe siècle', 'XXIe siècle'];

function _rand(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }
function _shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

export class QuizHistoire extends BaseQuizSession {
  constructor({ language = 'fr' } = {}) { super(); this._language = language; this._difficulty = 'medium'; }
  start({ count = 5, difficulty = 'medium' } = {}) { this._difficulty = difficulty; super.start({ count }); }

  _buildQuestions(count) {
    const generators = [
      () => this._qEventDate(),
      () => this._qEventPeriod(),
      () => this._qPersonageRole(),
      () => this._qDateEvent(),
    ];
    for (let i = 0; i < count; i++) {
      this._questions.push(generators[i % generators.length]());
    }
  }

  _qEventDate() {
    const e = EVENTS[_rand(0, EVENTS.length - 1)];
    const expected = String(e.year);
    // Distracteurs : 2 dates plausibles dans le même siècle
    const offsets = [-50, +30, -150, +100, -25];
    const distractors = _shuffle(offsets).slice(0, 2).map(o => String(e.year + o));
    return this._mkQ('event_date', `En quelle année a eu lieu : "${e.event}" ?`, expected, distractors, { event: e.event });
  }
  _qEventPeriod() {
    const e = EVENTS[_rand(0, EVENTS.length - 1)];
    const expected = e.period;
    const distractors = _shuffle(PERIODS_ORDER.filter(p => p !== expected)).slice(0, 2);
    return this._mkQ('event_period', `À quelle période historique appartient : "${e.event}" ?`, expected, distractors, { event: e.event });
  }
  _qPersonageRole() {
    const p = PERSONAGES[_rand(0, PERSONAGES.length - 1)];
    const expected = p.role;
    const distractors = _shuffle(PERSONAGES.filter(x => x.name !== p.name).map(x => x.role)).slice(0, 2);
    return this._mkQ('personage_role', `Qui était ${p.name} ?`, expected, distractors, { name: p.name });
  }
  _qDateEvent() {
    const e = EVENTS[_rand(0, EVENTS.length - 1)];
    const expected = e.event;
    const distractors = _shuffle(EVENTS.filter(x => x.event !== expected).map(x => x.event)).slice(0, 2);
    return this._mkQ('date_event', `Que s'est-il passé en ${e.year} ?`, expected, distractors, { year: e.year });
  }

  _mkQ(type, prompt, expected, distractors, meta) {
    const choices = _shuffle([expected, ...distractors]);
    return {
      id: `hist_${type}_${Date.now()}_${_rand(0, 9999)}`,
      prompt, expected, choices,
      tokens: [], difficulty: this._difficulty,
      meta: { type, ...meta },
    };
  }

  _evaluate(question, raw) {
    if (raw === null || raw === undefined || raw === '') {
      return { correct: false, expected: question.expected, given: raw, feedbackKind: 'invalid' };
    }
    const correct = String(raw).trim().toLowerCase() === String(question.expected).trim().toLowerCase();
    return { correct, expected: question.expected, given: raw, feedbackKind: correct ? 'correct' : 'wrong' };
  }
}
