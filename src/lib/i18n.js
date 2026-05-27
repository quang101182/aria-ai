/**
 * i18n — gestionnaire de langues simple pour ProjetEduc.
 *
 * Locales dispos : FR (default), EN. Extensible (ES/PT/DE/IT prévus Phase 6).
 *
 * Usage :
 *   import { i18n, t } from './lib/i18n.js';
 *   await i18n.init();              // charge la locale persistée ou 'fr'
 *   await i18n.setLocale('en');     // change live + emit bus locale.changed
 *   t('ui.buttons.say')             // → "▶ Faire parler" (ou EN)
 *   t('ui.status.loading_avatar', {key: 'brunette'})
 *
 * Notation : clés en dot-path. Interpolation {{var}}.
 *
 * Les composants UI peuvent s'abonner à 'locale.changed' via le bus
 * pour se re-render dynamiquement.
 */

import { bus } from './status_bus.js';

const STORAGE_KEY = 'projeteduc.locale';
// Ajouter une langue = (1) créer src/i18n/{locale}.json avec champs `locale`, `name`,
// `defaultVoice` (modèle Piper côté serveur), `lipsyncModule` (FR/EN/AUTO supporté TalkingHead),
// (2) ajouter le code locale dans SUPPORTED ci-dessous, (3) s'assurer que le modèle Piper
// correspondant est dispo dans halo/models/piper/ et mappé dans serve.py VOICE_MAP.
// v0.7.11 — Multi-langue complet (mandat 15/05). Voix Piper toutes téléchargées :
//   fr (fr-siwis/upmc/mls/tom/gilles) · en (en-lessac) · es (es-sharvard)
//   pt (pt-faber) · de (de-thorsten) · it (it-paola)
const SUPPORTED = ['fr', 'en', 'es', 'pt', 'de', 'it'];
const DEFAULT = 'fr';

class I18n {
  constructor() {
    this.locale = DEFAULT;
    this.bundle = null;
    this._cache = new Map();
  }

  async init() {
    let saved;
    try { saved = localStorage.getItem(STORAGE_KEY); } catch (e) { saved = null; }
    const loc = SUPPORTED.includes(saved) ? saved : DEFAULT;
    // v0.7.12 — Émettre locale.changed APRÈS init pour que les composants déjà montés
    // (drawer, onboarding, pastilles) puissent appliquer leur applyI18n() / rebuild cards.
    // Sans cet event, le drawer monté AVANT i18n.init() reste avec ses clés brutes affichées.
    await this.setLocale(loc, { silent: false });
  }

  async setLocale(locale, opts = {}) {
    if (!SUPPORTED.includes(locale)) {
      console.warn(`[i18n] locale non supportée: ${locale} (fallback ${DEFAULT})`);
      locale = DEFAULT;
    }
    if (this._cache.has(locale)) {
      this.bundle = this._cache.get(locale);
    } else {
      const url = `/src/i18n/${locale}.json`;
      const r = await fetch(url);
      if (!r.ok) throw new Error(`i18n fetch failed: ${url}`);
      this.bundle = await r.json();
      this._cache.set(locale, this.bundle);
    }
    this.locale = locale;
    try { localStorage.setItem(STORAGE_KEY, locale); } catch (e) {}
    if (!opts.silent) bus.emit('locale.changed', { locale });
  }

  t(key, params = {}) {
    if (!this.bundle) return key;
    const parts = key.split('.');
    let cur = this.bundle;
    for (const p of parts) {
      if (cur && typeof cur === 'object' && p in cur) cur = cur[p];
      else return key;
    }
    if (typeof cur !== 'string') return key;
    return cur.replace(/\{\{(\w+)\}\}/g, (_, name) => params[name] ?? `{{${name}}}`);
  }

  get(key) {
    // Pour les arrays comme quick_phrases
    if (!this.bundle) return null;
    const parts = key.split('.');
    let cur = this.bundle;
    for (const p of parts) {
      if (cur && typeof cur === 'object' && p in cur) cur = cur[p];
      else return null;
    }
    return cur;
  }

  list() { return SUPPORTED.slice(); }
}

export const i18n = new I18n();
export const t = (key, params) => i18n.t(key, params);

if (typeof window !== 'undefined') {
  window.__i18n = i18n;
  window.__t = t;
}
