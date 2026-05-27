/**
 * QuizGeo — implémentation de QuizSession pour la géographie.
 *
 * 3 types de questions (variées pour éviter monotonie) :
 *   - capital_of : "Quelle est la capitale de France ?" → "Paris"
 *   - country_of_capital : "De quel pays Tokyo est-elle la capitale ?" → "Japon"
 *   - continent_of : "Sur quel continent se trouve le Brésil ?" → "Amérique du Sud"
 *
 * Niveaux :
 *   - easy : pays Europe + grandes nations
 *   - medium : tous les pays du dataset
 *   - hard : continents physiques + océans
 *
 * Validé par vote 3-LLM (Q2 14/05) : QCM 3-4 choix, format adapté enfant.
 */

import { BaseQuizSession } from './quiz_session.js';

// Pool pays — sous-ensemble du world.html (pays connus enfants 8+)
const COUNTRIES_POOL = [
  { code: 'fr', name: 'France',         capital: 'Paris',         flag: '🇫🇷', continent: 'Europe',           level: 'easy' },
  { code: 'uk', name: 'Royaume-Uni',    capital: 'Londres',       flag: '🇬🇧', continent: 'Europe',           level: 'easy' },
  { code: 'de', name: 'Allemagne',      capital: 'Berlin',        flag: '🇩🇪', continent: 'Europe',           level: 'easy' },
  { code: 'it', name: 'Italie',         capital: 'Rome',          flag: '🇮🇹', continent: 'Europe',           level: 'easy' },
  { code: 'es', name: 'Espagne',        capital: 'Madrid',        flag: '🇪🇸', continent: 'Europe',           level: 'easy' },
  { code: 'cn', name: 'Chine',          capital: 'Pékin',         flag: '🇨🇳', continent: 'Asie',             level: 'medium' },
  { code: 'jp', name: 'Japon',          capital: 'Tokyo',         flag: '🇯🇵', continent: 'Asie',             level: 'medium' },
  { code: 'in', name: 'Inde',           capital: 'New Delhi',     flag: '🇮🇳', continent: 'Asie',             level: 'medium' },
  { code: 'kr', name: 'Corée du Sud',   capital: 'Séoul',         flag: '🇰🇷', continent: 'Asie',             level: 'medium' },
  { code: 'th', name: 'Thaïlande',      capital: 'Bangkok',       flag: '🇹🇭', continent: 'Asie',             level: 'medium' },
  { code: 'eg', name: 'Égypte',         capital: 'Le Caire',      flag: '🇪🇬', continent: 'Afrique',          level: 'medium' },
  { code: 'za', name: 'Afrique du Sud', capital: 'Pretoria',      flag: '🇿🇦', continent: 'Afrique',          level: 'hard' },
  { code: 'ma', name: 'Maroc',          capital: 'Rabat',         flag: '🇲🇦', continent: 'Afrique',          level: 'medium' },
  { code: 'us', name: 'États-Unis',     capital: 'Washington',    flag: '🇺🇸', continent: 'Amérique du Nord', level: 'easy' },
  { code: 'ca', name: 'Canada',         capital: 'Ottawa',        flag: '🇨🇦', continent: 'Amérique du Nord', level: 'medium' },
  { code: 'mx', name: 'Mexique',        capital: 'Mexico',        flag: '🇲🇽', continent: 'Amérique du Nord', level: 'medium' },
  { code: 'br', name: 'Brésil',         capital: 'Brasília',      flag: '🇧🇷', continent: 'Amérique du Sud',  level: 'medium' },
  { code: 'ar', name: 'Argentine',      capital: 'Buenos Aires',  flag: '🇦🇷', continent: 'Amérique du Sud',  level: 'medium' },
  { code: 'pe', name: 'Pérou',          capital: 'Lima',          flag: '🇵🇪', continent: 'Amérique du Sud',  level: 'hard' },
  { code: 'au', name: 'Australie',      capital: 'Canberra',      flag: '🇦🇺', continent: 'Océanie',          level: 'medium' },
  { code: 'nz', name: 'Nouvelle-Zélande', capital: 'Wellington',  flag: '🇳🇿', continent: 'Océanie',          level: 'hard' },
];

const CONTINENTS_LIST = [
  'Europe', 'Asie', 'Afrique', 'Amérique du Nord', 'Amérique du Sud', 'Océanie', 'Antarctique',
];

const PHRASING_FR = {
  capital_of:        (c) => `Quelle est la capitale de ${c.name} ?`,
  country_of_capital:(c) => `${c.capital} est la capitale de quel pays ?`,
  continent_of:      (c) => `${c.name} se trouve sur quel continent ?`,
  flag_of:           (c) => `À quel pays appartient le drapeau ${c.flag} ?`,
};

function _rand(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min; }
function _shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

export class QuizGeo extends BaseQuizSession {
  constructor({ language = 'fr' } = {}) {
    super();
    this._language = language;
    this._difficulty = 'easy';
  }

  start({ count = 5, difficulty = 'easy' } = {}) {
    if (!['easy', 'medium', 'hard'].includes(difficulty)) difficulty = 'easy';
    this._difficulty = difficulty;
    super.start({ count });
  }

  _buildQuestions(count) {
    // Filtre selon difficulté (cumulatif : medium inclut easy, hard inclut tout)
    let pool = COUNTRIES_POOL.slice();
    if (this._difficulty === 'easy') {
      pool = pool.filter(c => c.level === 'easy');
      // Si moins de countries que count, élargit
      if (pool.length < count) pool = COUNTRIES_POOL.filter(c => c.level !== 'hard');
    } else if (this._difficulty === 'medium') {
      pool = pool.filter(c => c.level !== 'hard');
    }
    // Pioche `count` pays sans répétition
    const picked = _shuffle(pool).slice(0, count);
    const types = ['capital_of', 'country_of_capital', 'continent_of', 'flag_of'];
    picked.forEach((c, i) => {
      const type = types[i % types.length];
      this._questions.push(this._formatQuestion(c, type));
    });
  }

  _formatQuestion(country, type) {
    const prompt = PHRASING_FR[type](country);
    let expected, distractors;
    // Helper : si moins de N distractors dispo dans le même continent, étend à tous les pays
    const pickDistractors = (preferredPool, fallbackPool, n) => {
      let d = _shuffle(preferredPool).slice(0, n);
      if (d.length < n) {
        const need = n - d.length;
        const set = new Set(d);
        const extras = _shuffle(fallbackPool.filter(x => !set.has(x))).slice(0, need);
        d = d.concat(extras);
      }
      return d.slice(0, n);
    };

    if (type === 'capital_of') {
      expected = country.capital;
      distractors = pickDistractors(
        COUNTRIES_POOL.filter(x => x.continent === country.continent && x.code !== country.code).map(x => x.capital),
        COUNTRIES_POOL.filter(x => x.code !== country.code).map(x => x.capital),
        2,
      );
    } else if (type === 'country_of_capital') {
      expected = country.name;
      distractors = pickDistractors(
        COUNTRIES_POOL.filter(x => x.continent === country.continent && x.code !== country.code).map(x => x.name),
        COUNTRIES_POOL.filter(x => x.code !== country.code).map(x => x.name),
        2,
      );
    } else if (type === 'continent_of') {
      expected = country.continent;
      distractors = _shuffle(CONTINENTS_LIST.filter(c => c !== country.continent)).slice(0, 2);
    } else { // flag_of
      expected = country.name;
      distractors = _shuffle(
        COUNTRIES_POOL.filter(x => x.code !== country.code).map(x => x.name)
      ).slice(0, 2);
    }
    const choices = _shuffle([expected, ...distractors]);
    return {
      id: `geo_${type}_${country.code}_${Date.now()}_${_rand(0, 999)}`,
      prompt,
      tokens: [],  // pas de chalkboard maths pour geo
      expected,
      choices,
      difficulty: this._difficulty,
      meta: { type, country: country.code, language: this._language },
    };
  }

  _evaluate(question, raw) {
    if (raw === null || raw === undefined || raw === '') {
      return { correct: false, expected: question.expected, given: raw, feedbackKind: 'invalid' };
    }
    const normalized = String(raw).trim().toLowerCase();
    const expected = String(question.expected).trim().toLowerCase();
    const correct = (normalized === expected);
    return {
      correct,
      expected: question.expected,
      given: raw,
      feedbackKind: correct ? 'correct' : 'wrong',
    };
  }
}
