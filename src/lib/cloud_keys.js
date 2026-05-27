/**
 * CloudKeys — Stockage clé API cloud (v0.8.8 — SIMPLIFIÉ, plus de chiffrement).
 *
 * Décision author 2026-05-15 : élimination complète du chiffrement AES-GCM/PBKDF2.
 * - Ancien design : clé chiffrée localStorage + mdp parent obligatoire pour activer/restaurer
 *   → bug récurrent silencieux (setItem throws swallowed, decrypt OperationError, etc.)
 * - Nouveau design : clé stockée EN CLAIR dans localStorage. Plus de mdp à saisir.
 *   Le mdp parent garde sa fonction de gating du drawer Settings (empêcher l'enfant
 *   de modifier la config), mais ne sert plus à chiffrer la clé.
 *
 * Trade-off accepté : app local-first, pas d'input HTML user, mdp parent protège le drawer
 * → risque XSS marginal. V1 release publique pourra ajouter checkbox "Sécurité forte"
 * opt-in qui reactive le chiffrement.
 *
 * API publique :
 *   - setCloudKey(provider, apiKey) → enregistre + cache session, sync
 *   - getCloudKey(provider) → return la clé (sync, depuis localStorage)
 *   - getCachedKey(provider) → idem, alias pour compat avec ancien code
 *   - hasCloudKey(provider) → bool
 *   - hasLegacyEncryptedKey(provider) → bool (clé encore en ancien format chiffré)
 *   - clearCloudKey(provider) → delete (toutes versions)
 *   - getActiveProvider() → 'anthropic' | 'openai' | 'mistral' | null
 *   - restorePersistedKeys() → copie localStorage → sessionStorage (compat) au boot
 */

const LS_PREFIX_LEGACY = 'projeteduc.cloud.';        // ancien format chiffré (v0.8.7-)
const PERSIST_PREFIX   = 'projeteduc.cloud.persist.'; // nouveau format clair (v0.8.8+)
const SS_PREFIX        = 'projeteduc.cloud.session.'; // cache sessionStorage (compat)
// v0.8.26 — Flag user-choice mode local : quand user pick "Local" dans le drawer, on
// active ce flag. getActiveProvider() le respecte et retourne null malgre la cle persistee.
// Permet de switcher cloud<->local sans supprimer la cle. Bug observe (author 24/05) :
// switch en local restait bloque sur cloud car PERSIST_PREFIX = source de cle active.
const FORCE_LOCAL_KEY  = 'projeteduc.cloud.forceLocal';

const PROVIDERS = ['anthropic', 'openai', 'mistral'];

/**
 * Détecte si une valeur localStorage est un ancien blob chiffré v1.
 * Format legacy : { v: 1, salt: "b64", iv: "b64", ct: "b64" }
 */
function _isLegacyEncryptedBlob(raw) {
  if (!raw) return false;
  try {
    const obj = JSON.parse(raw);
    return obj && obj.v === 1 && obj.salt && obj.iv && obj.ct;
  } catch (_) { return false; }
}

/**
 * Enregistre la clé API en clair dans localStorage + sessionStorage.
 * Le 2e/3e argument (anciennement parentPwd) est ignoré pour rétrocompat.
 * @returns {Promise<{ok:boolean, error?:string}>} (async pour compat ancien code)
 */
export async function setCloudKey(provider, apiKey, _ignoredOldPwd) {
  if (!provider || !apiKey) {
    return { ok: false, error: 'provider et apiKey requis' };
  }
  try {
    // Nouveau format clair
    localStorage.setItem(PERSIST_PREFIX + provider, apiKey);
    sessionStorage.setItem(SS_PREFIX + provider, apiKey);
    // Cleanup legacy chiffré si présent
    try { localStorage.removeItem(LS_PREFIX_LEGACY + provider); } catch (_) {}
    // Verify que le setItem a bien marché (défensif vs Edge --app storage quirks)
    const verify = localStorage.getItem(PERSIST_PREFIX + provider);
    if (verify !== apiKey) {
      return { ok: false, error: 'localStorage write failed silently' };
    }
    return { ok: true };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
}

/**
 * Retourne la clé API en clair (lecture sync depuis localStorage).
 * Le 2e argument (anciennement parentPwd) est ignoré pour rétrocompat.
 * @returns {Promise<string|null>} (async pour compat ancien code)
 */
export async function getCloudKey(provider, _ignoredOldPwd) {
  return localStorage.getItem(PERSIST_PREFIX + provider)
      || sessionStorage.getItem(SS_PREFIX + provider)
      || null;
}

/** Retourne la clé depuis localStorage ou sessionStorage cache. */
export function getCachedKey(provider) {
  return sessionStorage.getItem(SS_PREFIX + provider)
      || localStorage.getItem(PERSIST_PREFIX + provider)
      || null;
}

/** Met en cache session une clé déjà connue (no-op si vide). */
export function cacheKey(provider, apiKey) {
  if (!apiKey) return;
  try { sessionStorage.setItem(SS_PREFIX + provider, apiKey); } catch (_) {}
}

/** True si une clé est stockée (nouveau format OU legacy chiffré). */
export function hasCloudKey(provider) {
  return !!(localStorage.getItem(PERSIST_PREFIX + provider)
         || localStorage.getItem(LS_PREFIX_LEGACY + provider));
}

/** True si une clé legacy chiffrée est stockée mais pas migrée en clair. */
export function hasLegacyEncryptedKey(provider) {
  const legacyRaw = localStorage.getItem(LS_PREFIX_LEGACY + provider);
  const hasNew = !!localStorage.getItem(PERSIST_PREFIX + provider);
  return _isLegacyEncryptedBlob(legacyRaw) && !hasNew;
}

/** Liste les providers ayant une clé legacy non migrée. */
export function listLegacyEncryptedProviders() {
  return PROVIDERS.filter(p => hasLegacyEncryptedKey(p));
}

/** Retire la clé d'un provider (toutes versions + cache session). */
export function clearCloudKey(provider) {
  try { localStorage.removeItem(LS_PREFIX_LEGACY + provider); } catch (_) {}
  try { localStorage.removeItem(PERSIST_PREFIX + provider); } catch (_) {}
  try { sessionStorage.removeItem(SS_PREFIX + provider); } catch (_) {}
}

/** Retourne le 1er provider avec clé active (cache session ou persist clair).
 *  v0.8.26 — Respecte le flag FORCE_LOCAL_KEY : si user a pick "Local" dans drawer,
 *  on retourne null meme si une cle est persistee. Permet de garder la cle en
 *  localStorage tout en utilisant Ollama local. */
export function getActiveProvider() {
  try {
    if (localStorage.getItem(FORCE_LOCAL_KEY) === '1') return null;
  } catch (_) {}
  for (const p of PROVIDERS) {
    if (getCachedKey(p)) return p;
  }
  return null;
}

/** v0.8.26 — Force le mode local (user pick "Local" dans drawer). */
export function setForceLocal(enabled) {
  try {
    if (enabled) localStorage.setItem(FORCE_LOCAL_KEY, '1');
    else localStorage.removeItem(FORCE_LOCAL_KEY);
  } catch (_) {}
}

/** v0.8.26 — Lit l'etat du flag force-local. */
export function isForceLocal() {
  try { return localStorage.getItem(FORCE_LOCAL_KEY) === '1'; }
  catch (_) { return false; }
}

/** Vide tout cache session (utilisé au switch "Local" dans le drawer). */
export function clearAllCachedKeys() {
  for (let i = sessionStorage.length - 1; i >= 0; i--) {
    const k = sessionStorage.key(i);
    if (k && k.startsWith(SS_PREFIX)) {
      try { sessionStorage.removeItem(k); } catch (_) {}
    }
  }
}

/**
 * Au boot du module : copie le storage persist clair → sessionStorage cache.
 * Garantit que getActiveProvider() retourne immédiatement le provider sans saisie.
 * @returns {string[]} providers restaurés
 */
export function restorePersistedKeys() {
  const restored = [];
  for (const p of PROVIDERS) {
    const persisted = localStorage.getItem(PERSIST_PREFIX + p);
    if (persisted) {
      try {
        sessionStorage.setItem(SS_PREFIX + p, persisted);
        restored.push(p);
      } catch (_) {}
    }
  }
  return restored;
}

if (typeof window !== 'undefined') {
  window.__cloudKeys = {
    setCloudKey, getCloudKey, getCachedKey, cacheKey, hasCloudKey,
    clearCloudKey, clearAllCachedKeys, restorePersistedKeys, getActiveProvider,
    hasLegacyEncryptedKey, listLegacyEncryptedProviders,
    setForceLocal, isForceLocal,
  };
  // Auto-restore au chargement du module (avant tout pipeline LLM)
  try { restorePersistedKeys(); } catch (_) {}
}
