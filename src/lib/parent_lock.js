/**
 * ParentLock — verrouillage du drawer Settings par mot de passe parent.
 * Sprint 5A v0.7.3. Hashing local SHA-256 + salt aléatoire (jamais transmis).
 *
 * Stockage localStorage :
 *   - projeteduc.parent.pwd_hash : "hex string SHA-256(salt + pwd)"
 *   - projeteduc.parent.pwd_salt : "salt hex 16 bytes"
 *   - projeteduc.parent.unlocked : "timestamp ms" (session unlock, expire après 15min idle)
 *
 * Comportement :
 *   - Mode kid + mdp défini + pas unlock récent → prompt mdp à l'ouverture drawer
 *   - Mode dev → bypass (le dev a toujours accès)
 *   - Mdp non défini → drawer ouvert librement (config initiale)
 *   - Reset mdp : besoin du mdp actuel pour le changer
 */
const KEY_HASH = 'projeteduc.parent.pwd_hash';
const KEY_SALT = 'projeteduc.parent.pwd_salt';
const KEY_UNLOCK = 'projeteduc.parent.unlocked';
const UNLOCK_TTL_MS = 15 * 60 * 1000;  // 15 min de session unlock

async function _sha256Hex(text) {
  const enc = new TextEncoder();
  const buf = await crypto.subtle.digest('SHA-256', enc.encode(text));
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
}
function _randSaltHex(n = 16) {
  const arr = new Uint8Array(n);
  crypto.getRandomValues(arr);
  return Array.from(arr).map(b => b.toString(16).padStart(2, '0')).join('');
}

export function isPasswordSet() {
  try { return !!localStorage.getItem(KEY_HASH); } catch (_) { return false; }
}
export function isUnlocked() {
  try {
    const t = parseInt(localStorage.getItem(KEY_UNLOCK) || '0', 10);
    if (!t) return false;
    return (Date.now() - t) < UNLOCK_TTL_MS;
  } catch (_) { return false; }
}
export function markUnlocked() {
  try { localStorage.setItem(KEY_UNLOCK, String(Date.now())); } catch (_) {}
}
export function clearUnlock() {
  try { localStorage.removeItem(KEY_UNLOCK); } catch (_) {}
}

/** Définit (ou change) le mot de passe parent. Si déjà set, requiert oldPwd correct. */
export async function setPassword(newPwd, oldPwd = null) {
  if (!newPwd || newPwd.length < 4) {
    return { ok: false, error: 'Mot de passe trop court (minimum 4 caractères)' };
  }
  if (isPasswordSet()) {
    const ok = await verifyPassword(oldPwd || '');
    if (!ok) return { ok: false, error: 'Ancien mot de passe incorrect' };
  }
  const salt = _randSaltHex(16);
  const hash = await _sha256Hex(salt + newPwd);
  try {
    localStorage.setItem(KEY_SALT, salt);
    localStorage.setItem(KEY_HASH, hash);
    markUnlocked();
    return { ok: true };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
}

export async function verifyPassword(pwd) {
  if (!pwd) return false;
  try {
    const salt = localStorage.getItem(KEY_SALT) || '';
    const expected = localStorage.getItem(KEY_HASH) || '';
    if (!salt || !expected) return false;
    const computed = await _sha256Hex(salt + pwd);
    return computed === expected;
  } catch (_) { return false; }
}

export function removePassword() {
  try {
    localStorage.removeItem(KEY_HASH);
    localStorage.removeItem(KEY_SALT);
    localStorage.removeItem(KEY_UNLOCK);
  } catch (_) {}
}

/** Doit-on demander le mdp avant d'ouvrir le drawer ? */
export function shouldPrompt() {
  // En mode dev → jamais
  if (!document.body.classList.contains('ui-kid')) return false;
  // Pas de mdp configuré → jamais
  if (!isPasswordSet()) return false;
  // Déjà unlocked dans les 15 dernières min → no
  if (isUnlocked()) return false;
  return true;
}

/** Affiche un prompt modal pour demander le mdp parent. Retourne Promise<bool>. */
export function promptForPassword() {
  return new Promise((resolve) => {
    // Style inline rapide (peut être déplacé vers settings_drawer plus tard)
    const overlay = document.createElement('div');
    overlay.style.cssText = `
      position: fixed; inset: 0; z-index: 700;
      background: rgba(0,0,0,0.7); backdrop-filter: blur(8px);
      display: flex; align-items: center; justify-content: center;
      font-family: system-ui, sans-serif;
    `;
    const T = (window.__t) || ((k) => k);
    overlay.innerHTML = `
      <div style="background:#131326;color:#fff;border:1px solid rgba(122,223,255,0.4);border-radius:18px;padding:28px;max-width:380px;box-shadow:0 20px 60px rgba(0,0,0,0.5);">
        <h2 style="margin:0 0 6px;color:#7adfff;font-size:18px;">${T('ui.parent.prompt_title')}</h2>
        <p style="margin:0 0 16px;color:#aaa;font-size:13px;line-height:1.5;">${T('ui.parent.prompt_body')}</p>
        <input type="password" id="pl-pwd" placeholder="${T('ui.parent.prompt_placeholder')}"
               style="width:100%;background:rgba(0,0,0,0.5);color:#fff;border:1px solid rgba(255,255,255,0.15);border-radius:8px;padding:10px 14px;font-size:15px;box-sizing:border-box;">
        <div id="pl-err" style="color:#ff8888;font-size:12px;margin:8px 0 0;min-height:16px;"></div>
        <div style="display:flex;gap:8px;margin-top:18px;justify-content:flex-end;">
          <button id="pl-cancel" style="background:transparent;color:#888;border:1px solid rgba(255,255,255,0.15);padding:8px 16px;border-radius:8px;cursor:pointer;">${T('ui.common.cancel')}</button>
          <button id="pl-ok" style="background:#7adfff;color:#0a0a14;border:0;padding:8px 16px;border-radius:8px;cursor:pointer;font-weight:700;">${T('ui.parent.unlock_btn')}</button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);
    const input = overlay.querySelector('#pl-pwd');
    const err = overlay.querySelector('#pl-err');
    input.focus();
    const close = (result) => { overlay.remove(); resolve(result); };
    overlay.querySelector('#pl-cancel').addEventListener('click', () => close(false));
    overlay.querySelector('#pl-ok').addEventListener('click', async () => {
      const ok = await verifyPassword(input.value);
      if (ok) { markUnlocked(); close(true); }
      else {
        err.textContent = T('ui.parent.pwd_incorrect');
        input.value = '';
        input.focus();
      }
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') overlay.querySelector('#pl-ok').click();
      if (e.key === 'Escape') close(false);
    });
  });
}

// Expose pour debug + harness
if (typeof window !== 'undefined') {
  window.__parentLock = {
    isPasswordSet, isUnlocked, markUnlocked, clearUnlock,
    setPassword, verifyPassword, removePassword,
    shouldPrompt, promptForPassword,
  };
}
