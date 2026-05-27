/**
 * QuizFrancais — lecture, grammaire, vocabulaire.
 * Adapté CP→Collège (skill_tree alphabet → écriture courte).
 */
import { BaseQuizSession } from './quiz_session.js';

const RHYMES = [
  { word: 'chat',    rhymes: ['rat', 'plat', 'mât'],   noise: ['chien', 'souris', 'banane'] },
  { word: 'lune',    rhymes: ['plume', 'brume'],        noise: ['soleil', 'étoile', 'voiture'] },
  { word: 'rouge',   rhymes: ['bouge', 'douche'],       noise: ['bleu', 'jaune', 'pain'] },
  { word: 'maison',  rhymes: ['saison', 'raison'],      noise: ['voiture', 'chien', 'banane'] },
  { word: 'matin',   rhymes: ['lapin', 'jardin'],       noise: ['soleil', 'piano', 'tarte'] },
];

const SENTENCES_SUBJECT = [
  { sentence: 'Le chat mange une croquette.',           subject: 'Le chat' },
  { sentence: 'Maman lit une histoire.',                subject: 'Maman' },
  { sentence: 'Les oiseaux chantent dans le jardin.',   subject: 'Les oiseaux' },
  { sentence: 'Mon frère joue au foot.',                subject: 'Mon frère' },
  { sentence: 'Le soleil brille fort.',                 subject: 'Le soleil' },
];

const TENSES = [
  { sentence: 'Hier, je suis allé à l\'école.',         tense: 'passé' },
  { sentence: 'Demain, j\'irai à la piscine.',           tense: 'futur' },
  { sentence: 'Maintenant, je mange du gâteau.',         tense: 'présent' },
  { sentence: 'L\'année prochaine, je voyagerai.',       tense: 'futur' },
  { sentence: 'Hier soir, j\'ai vu un film.',            tense: 'passé' },
  { sentence: 'En ce moment, il pleut.',                 tense: 'présent' },
];

const AGREEMENTS = [
  { phrase: 'Un chat ___', word: 'noir',  options: ['noir', 'noire', 'noirs', 'noires'], correct: 'noir' },
  { phrase: 'Une voiture ___', word: 'rouge', options: ['rouge', 'rouges'], correct: 'rouge' },
  { phrase: 'Les enfants ___', word: 'sages', options: ['sage', 'sages'], correct: 'sages' },
  { phrase: 'Une fleur ___', word: 'belle', options: ['beau', 'belle', 'beaux', 'belles'], correct: 'belle' },
  { phrase: 'Des chats ___', word: 'gentils', options: ['gentil', 'gentille', 'gentils', 'gentilles'], correct: 'gentils' },
];

const SYNONYMS = [
  { word: 'content',  synonym: 'heureux',  noise: ['triste', 'fatigué'] },
  { word: 'grand',    synonym: 'immense',  noise: ['petit', 'court'] },
  { word: 'rapide',   synonym: 'véloce',   noise: ['lent', 'mou'] },
  { word: 'gentil',   synonym: 'aimable',  noise: ['méchant', 'froid'] },
  { word: 'beau',     synonym: 'joli',     noise: ['laid', 'sale'] },
];

function _rand(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }
function _shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

export class QuizFrancais extends BaseQuizSession {
  constructor({ language = 'fr' } = {}) { super(); this._language = language; this._difficulty = 'easy'; }
  start({ count = 5, difficulty = 'easy' } = {}) { this._difficulty = difficulty; super.start({ count }); }

  _buildQuestions(count) {
    const generators = [
      () => this._qRhyme(),
      () => this._qSubject(),
      () => this._qTense(),
      () => this._qAgreement(),
      () => this._qSynonym(),
    ];
    for (let i = 0; i < count; i++) {
      this._questions.push(generators[i % generators.length]());
    }
  }

  _qRhyme() {
    const r = RHYMES[_rand(0, RHYMES.length - 1)];
    const expected = r.rhymes[_rand(0, r.rhymes.length - 1)];
    const distractors = _shuffle(r.noise).slice(0, 2);
    return this._mkQ('rhyme', `Quel mot rime avec "${r.word}" ?`, expected, distractors, { word: r.word });
  }
  _qSubject() {
    const s = SENTENCES_SUBJECT[_rand(0, SENTENCES_SUBJECT.length - 1)];
    const expected = s.subject;
    // distractors : autres groupes de la phrase
    const words = s.sentence.replace(/[.,!?]/g, '').split(' ');
    const distractors = _shuffle(words.filter(w => !s.subject.includes(w) && w.length > 2)).slice(0, 2);
    return this._mkQ('sentence_subject', `Dans "${s.sentence}", quel est le sujet ?`, expected, distractors, { sentence: s.sentence });
  }
  _qTense() {
    const t = TENSES[_rand(0, TENSES.length - 1)];
    const expected = t.tense;
    const distractors = ['présent', 'passé', 'futur'].filter(x => x !== expected);
    return this._mkQ('verb_tense', `À quel temps est cette phrase : "${t.sentence}" ?`, expected, distractors, { sentence: t.sentence });
  }
  _qAgreement() {
    const a = AGREEMENTS[_rand(0, AGREEMENTS.length - 1)];
    const expected = a.correct;
    // Distracteurs = autres options sans la bonne
    let distractors = a.options.filter(o => o !== expected);
    if (distractors.length > 2) distractors = _shuffle(distractors).slice(0, 2);
    if (distractors.length < 2) {
      // Manque de distracteurs ? étend avec mots similaires
      distractors.push('xxx');
      distractors = distractors.slice(0, 2);
    }
    return this._mkQ('agreement', `Complète : "${a.phrase}" (le bon mot accordé) :`, expected, distractors, { phrase: a.phrase });
  }
  _qSynonym() {
    const s = SYNONYMS[_rand(0, SYNONYMS.length - 1)];
    const expected = s.synonym;
    const distractors = _shuffle(s.noise).slice(0, 2);
    return this._mkQ('synonym', `Quel mot veut dire la même chose que "${s.word}" ?`, expected, distractors, { word: s.word });
  }

  _mkQ(type, prompt, expected, distractors, meta) {
    const choices = _shuffle([expected, ...distractors]);
    return {
      id: `fr_${type}_${Date.now()}_${_rand(0, 9999)}`,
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
