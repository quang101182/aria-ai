/**
 * QuizRegistry — Map centralisée { subject → QuizClass } pour load dynamique.
 *
 * Permet au QuizEngine + LLM + drawer parent de découvrir les matières disponibles
 * et de créer un quiz pour n'importe laquelle sans hardcoder les imports.
 *
 * Pattern : registry singleton. Ajout d'une matière = 1 import + 1 register().
 */
import { QuizMaths }    from './quiz_maths.js';
import { QuizGeo }      from './quiz_geo.js';
import { QuizSciences } from './quiz_sciences.js';
import { QuizFrancais } from './quiz_francais.js';
import { QuizHistoire } from './quiz_histoire.js';

class QuizRegistry {
  constructor() {
    this._map = new Map();
  }
  register(subject, QuizClass, meta = {}) {
    this._map.set(subject, { QuizClass, meta });
  }
  has(subject) { return this._map.has(subject); }
  list() { return Array.from(this._map.keys()); }
  getMeta(subject) { return this._map.get(subject)?.meta || null; }
  /** Instancie une session de quiz pour la matière donnée. */
  create(subject, opts = {}) {
    const entry = this._map.get(subject);
    if (!entry) throw new Error(`QuizRegistry: matière inconnue "${subject}"`);
    return new entry.QuizClass(opts);
  }
}

const registry = new QuizRegistry();

// Register toutes les matières disponibles V0.7.3
registry.register('maths',      QuizMaths,    { emoji: '🧮', label_fr: 'Maths' });
registry.register('geographie', QuizGeo,      { emoji: '🌍', label_fr: 'Géographie' });
registry.register('sciences',   QuizSciences, { emoji: '🔬', label_fr: 'Sciences' });
registry.register('francais',   QuizFrancais, { emoji: '📝', label_fr: 'Français' });
registry.register('histoire',   QuizHistoire, { emoji: '📜', label_fr: 'Histoire' });

if (typeof window !== 'undefined') window.__quizRegistry = registry;

export { registry as quizRegistry };
