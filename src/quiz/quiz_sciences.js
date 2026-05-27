/**
 * QuizSciences — corps humain, animaux, planètes, matière, plantes.
 * Pool fixe par sous-thème, distractors plausibles dans le même thème.
 */
import { BaseQuizSession } from './quiz_session.js';

const ANIMALS = [
  { name: 'dauphin',   class: 'mammifère' },
  { name: 'lion',      class: 'mammifère' },
  { name: 'éléphant',  class: 'mammifère' },
  { name: 'aigle',     class: 'oiseau' },
  { name: 'pingouin',  class: 'oiseau' },
  { name: 'autruche',  class: 'oiseau' },
  { name: 'requin',    class: 'poisson' },
  { name: 'thon',      class: 'poisson' },
  { name: 'serpent',   class: 'reptile' },
  { name: 'tortue',    class: 'reptile' },
  { name: 'crocodile', class: 'reptile' },
  { name: 'fourmi',    class: 'insecte' },
  { name: 'papillon',  class: 'insecte' },
  { name: 'abeille',   class: 'insecte' },
  { name: 'grenouille',class: 'amphibien' },
];
const ANIMAL_CLASSES = ['mammifère', 'oiseau', 'poisson', 'reptile', 'insecte', 'amphibien'];

const BODY = [
  { organ: 'cœur',     function: 'pomper le sang' },
  { organ: 'poumons',  function: 'respirer' },
  { organ: 'cerveau',  function: 'penser' },
  { organ: 'estomac',  function: 'digérer la nourriture' },
  { organ: 'reins',    function: 'filtrer le sang' },
  { organ: 'foie',     function: 'nettoyer le sang' },
  { organ: 'yeux',     function: 'voir' },
  { organ: 'oreilles', function: 'entendre' },
];

const PLANETS = [
  { name: 'Mercure', order: 1, fact: 'plus proche du Soleil' },
  { name: 'Vénus',   order: 2, fact: 'planète la plus chaude' },
  { name: 'Terre',   order: 3, fact: 'notre planète' },
  { name: 'Mars',    order: 4, fact: 'planète rouge' },
  { name: 'Jupiter', order: 5, fact: 'la plus grande planète' },
  { name: 'Saturne', order: 6, fact: 'planète avec les anneaux' },
  { name: 'Uranus',  order: 7, fact: 'planète bleu-vert' },
  { name: 'Neptune', order: 8, fact: 'la plus éloignée du Soleil' },
];

const MATTER = [
  { item: 'glaçon',          state: 'solide' },
  { item: 'eau du robinet',  state: 'liquide' },
  { item: 'vapeur',          state: 'gaz' },
  { item: 'pierre',          state: 'solide' },
  { item: 'huile',           state: 'liquide' },
  { item: 'air',             state: 'gaz' },
  { item: 'lait',            state: 'liquide' },
  { item: 'fumée',           state: 'gaz' },
];

const PLANT_NEEDS = ['eau', 'soleil', 'terre', 'air'];

function _rand(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }
function _shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}
function _pickDistractors(pool, exclude, n) {
  return _shuffle(pool.filter(x => x !== exclude)).slice(0, n);
}

export class QuizSciences extends BaseQuizSession {
  constructor({ language = 'fr' } = {}) { super(); this._language = language; this._difficulty = 'easy'; }

  start({ count = 5, difficulty = 'easy' } = {}) {
    this._difficulty = difficulty;
    super.start({ count });
  }

  _buildQuestions(count) {
    const generators = [
      () => this._qAnimalClass(),
      () => this._qBodyOrgan(),
      () => this._qPlanetFact(),
      () => this._qMatterState(),
      () => this._qPlantNeed(),
    ];
    for (let i = 0; i < count; i++) {
      const gen = generators[i % generators.length];
      this._questions.push(gen());
    }
  }

  _qAnimalClass() {
    const a = ANIMALS[_rand(0, ANIMALS.length - 1)];
    const expected = a.class;
    const distractors = _pickDistractors(ANIMAL_CLASSES, expected, 2);
    return this._mkQ('animal_class', `Le ${a.name} est un...`, expected, distractors, { animal: a.name });
  }
  _qBodyOrgan() {
    const b = BODY[_rand(0, BODY.length - 1)];
    const expected = b.organ;
    const distractors = _pickDistractors(BODY.map(x => x.organ), expected, 2);
    return this._mkQ('body_organ', `Quel organe sert à ${b.function} ?`, expected, distractors, { function: b.function });
  }
  _qPlanetFact() {
    const p = PLANETS[_rand(0, PLANETS.length - 1)];
    const expected = p.name;
    const distractors = _pickDistractors(PLANETS.map(x => x.name), expected, 2);
    return this._mkQ('solar_planet', `Quelle planète est ${p.fact} ?`, expected, distractors, { fact: p.fact });
  }
  _qMatterState() {
    const m = MATTER[_rand(0, MATTER.length - 1)];
    const expected = m.state;
    const distractors = _pickDistractors(['solide', 'liquide', 'gaz'], expected, 2);
    return this._mkQ('matter_state', `Dans quel état est : "${m.item}" ?`, expected, distractors, { item: m.item });
  }
  _qPlantNeed() {
    // Question piège : "Que NE faut-il PAS à une plante ?" parmi 4 éléments
    const noise = ['chocolat', 'pizza', 'téléphone', 'pile électrique', 'argent'];
    const distractor = noise[_rand(0, noise.length - 1)];
    const expected = distractor;  // la BONNE réponse à "qu'est-ce qui n'aide PAS la plante"
    const correctNeeds = _shuffle(PLANT_NEEDS).slice(0, 2);
    const choices = _shuffle([expected, ...correctNeeds]);
    return this._mkQ('plant_need', `Que ne faut-il PAS à une plante pour pousser ?`, expected,
                     correctNeeds, { distractor }, choices);
  }

  _mkQ(type, prompt, expected, distractors, meta, choices = null) {
    if (!choices) choices = _shuffle([expected, ...distractors]);
    return {
      id: `sci_${type}_${Date.now()}_${_rand(0, 9999)}`,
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
