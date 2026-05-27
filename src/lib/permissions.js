/**
 * Permissions — helper central pour les restrictions parent → enfant en mode kid.
 *
 * Validé par vote 3-LLM (Groq + DeepSeek + Kimi UNANIMES 14/05) : approche (b)
 * = `disabled=true` sur inputs + guard early-return JS dans chaque handler.
 * Hide CSS seul est insuffisant (DevTools), backend signé est over-engineering
 * pour un MVP TikTok-first local-first.
 *
 * Storage : localStorage `projeteduc.perm.<key>`. Valeur "1"=autorisé, "0"=interdit.
 * Defaults : voir PERM_DEFAULTS — par défaut on autorise les actions "douces"
 * (switch profil, change avatar, volume) et on bloque les actions "destructives"
 * (create-profile, delete-profile) jusqu'à ce que le parent les active.
 *
 * Le mode dev IGNORE toutes les permissions (le dev a toujours accès complet).
 */
import { bus } from './status_bus.js';

const PERM_KEYS = ['switch-profile', 'create-profile', 'delete-profile', 'change-avatar', 'adjust-volume'];

const PERM_DEFAULTS = {
  'switch-profile':  true,
  'create-profile':  false,
  'delete-profile':  false,
  'change-avatar':   true,
  'adjust-volume':   true,
};

const LS_PREFIX = 'projeteduc.perm.';

function _isKidMode() {
  return document.body.classList.contains('ui-kid');
}

/**
 * Retourne true si l'action est autorisée DANS LE CONTEXTE COURANT.
 * - Si mode dev → toujours true (le dev peut tout faire).
 * - Si mode kid → consulte localStorage + defaults.
 */
export function can(action) {
  if (!PERM_KEYS.includes(action)) {
    console.warn('[permissions] unknown action:', action);
    return true;
  }
  if (!_isKidMode()) return true;
  let stored;
  try { stored = localStorage.getItem(LS_PREFIX + action); } catch (_) {}
  if (stored === null || stored === undefined) return !!PERM_DEFAULTS[action];
  return stored === '1';
}

/**
 * Set d'une permission (utilisé par le drawer parent).
 * Émet `parental.permission.changed` pour que les UIs se re-sync.
 */
export function set(action, allowed) {
  if (!PERM_KEYS.includes(action)) return false;
  try { localStorage.setItem(LS_PREFIX + action, allowed ? '1' : '0'); } catch (_) {}
  bus.emit('parental.permission.changed', { key: action, value: !!allowed });
  return true;
}

export function getAll() {
  const out = {};
  PERM_KEYS.forEach(k => { out[k] = can(k); });
  return out;
}

/**
 * Affiche un message "demande à un adulte" éphémère.
 * Centralise le rendu pour cohérence entre tous les call sites.
 */
let _msgEl = null;
let _msgTimer = null;
export function showDeniedMessage(text = '👨‍👩 Demande à un adulte') {
  if (_msgEl) { _msgEl.remove(); _msgEl = null; }
  if (_msgTimer) { clearTimeout(_msgTimer); _msgTimer = null; }
  const t = document.createElement('div');
  t.id = 'perm-denied-msg';
  t.textContent = text;
  t.style.cssText = `
    position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
    z-index: 600; background: rgba(10,10,20,0.95); color: #7adfff;
    border: 1px solid rgba(122,223,255,0.45); padding: 14px 22px;
    border-radius: 999px; font-size: 16px; font-weight: 600;
    font-family: system-ui, sans-serif; backdrop-filter: blur(8px);
    box-shadow: 0 14px 40px rgba(0,0,0,0.5);
    transition: opacity 0.3s, transform 0.4s;
    opacity: 0; pointer-events: none;
  `;
  document.body.appendChild(t);
  _msgEl = t;
  requestAnimationFrame(() => {
    t.style.opacity = '1';
    t.style.transform = 'translate(-50%, -50%) scale(1.05)';
  });
  _msgTimer = setTimeout(() => {
    t.style.opacity = '0';
    setTimeout(() => { t.remove(); _msgEl = null; }, 400);
  }, 1600);
}

/**
 * Met à jour le `disabled` et la classe CSS d'un élément selon une permission.
 * Permet aux composants de réagir aux changements de permission sans logique répétée.
 */
export function applyToElement(el, action) {
  if (!el) return;
  const allowed = can(action);
  el.disabled = !allowed;
  el.classList.toggle('perm-denied', !allowed);
  el.setAttribute('aria-disabled', !allowed ? 'true' : 'false');
}

/**
 * Garde un handler de click/input avec early-return + message.
 * Usage : btn.addEventListener('click', guard('change-avatar', () => switchAvatar(k)));
 */
export function guard(action, fn) {
  return function (event) {
    if (!can(action)) {
      if (event) {
        event.stopPropagation();
        event.preventDefault();
      }
      showDeniedMessage();
      return;
    }
    return fn.apply(this, arguments);
  };
}

// CSS classe partagée pour les éléments avec permission denied
(function injectStyles() {
  const id = '__permissions_styles';
  if (document.getElementById(id)) return;
  const s = document.createElement('style');
  s.id = id;
  s.textContent = `
    .perm-denied { opacity: 0.35 !important; cursor: not-allowed !important; }
    .perm-denied:hover { transform: none !important; }
    /* Mode kid : si change-avatar est OFF, on cache aussi le persona panel */
    body.ui-kid.no-perm-change-avatar #persona-panel { display: none !important; }
  `;
  document.head.appendChild(s);
})();

// Expose pour harness CDP + console debug
if (typeof window !== 'undefined') {
  window.__permissions = { can, set, getAll, showDeniedMessage, applyToElement, guard, PERM_KEYS, PERM_DEFAULTS };
}
