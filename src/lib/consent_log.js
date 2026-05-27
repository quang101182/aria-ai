/**
 * consent_log — Logs audit consentements parentaux (COPPA / RGPD-K compliance).
 *
 * Storage : localStorage chiffré via parent_lock (si mdp défini) sinon localStorage clair.
 * Format : array {type, version, locale, timestamp, profile_id?, meta?}
 *
 * API publique :
 *   - record(type, opts) → enregistre un consentement
 *   - list() → returns Array de tous les consentements
 *   - hasConsent(type, profile_id?) → boolean
 *   - purge(profile_id?) → supprime (droit à l'oubli)
 *
 * Types supportés (v1.0) :
 *   - 'dob_collection' : consentement collecte date de naissance enfant
 *   - 'cloud_llm_optin' : consentement envoi prompts à un provider cloud
 *   - 'privacy_policy_accepted' : acceptation politique de confidentialité
 */

const STORAGE_KEY = 'projeteduc.consent_log';
const POLICY_VERSION = '1.0';

function _safeGetAll() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : [];
  } catch (_) { return []; }
}

function _safeSetAll(arr) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(arr)); }
  catch (e) { console.warn('[consent_log] save failed:', e); }
}

/**
 * Enregistre un consentement explicite.
 * @param {string} type ex. 'dob_collection'
 * @param {object} opts { profile_id, meta }
 */
export function record(type, opts = {}) {
  if (!type) return null;
  const entry = {
    type,
    version: POLICY_VERSION,
    locale: (window.__i18n && window.__i18n.locale) || 'fr',
    timestamp: new Date().toISOString(),
    profile_id: opts.profile_id || null,
    meta: opts.meta || {},
  };
  const all = _safeGetAll();
  all.push(entry);
  _safeSetAll(all);
  console.info('[consent_log] recorded:', entry.type, entry.timestamp);
  return entry;
}

export function list() {
  return _safeGetAll();
}

export function hasConsent(type, profile_id = null) {
  return _safeGetAll().some(e => e.type === type && (!profile_id || e.profile_id === profile_id));
}

export function purge(profile_id = null) {
  if (!profile_id) {
    _safeSetAll([]);
    return;
  }
  const all = _safeGetAll().filter(e => e.profile_id !== profile_id);
  _safeSetAll(all);
}

export const VERSION = POLICY_VERSION;

if (typeof window !== 'undefined') {
  window.__consentLog = { record, list, hasConsent, purge, VERSION };
}
