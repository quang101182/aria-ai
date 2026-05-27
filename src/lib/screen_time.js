/**
 * ScreenTime — limite temps d'écran par profil (Sprint 5B v0.7.4).
 *
 * Profil enfant a `screenTimeLimit` (minutes, null = illimité).
 * Compteur démarre au switch de profil (ou page load si profil actif).
 * - À T-5min : avatar.confused + toast "Encore 5 min avant la fin"
 * - À T-1min : avatar.amazed + toast "Plus qu'1 min"
 * - À T0 : lock complet — modale "Temps écoulé, demande à un adulte"
 *
 * Stockage : sessionStorage (perdu au refresh = OK, le parent peut redémarrer).
 * Bypass : mode dev (author) + clearLock parent.
 */
import { bus } from './status_bus.js';

const SS_KEY_START = 'projeteduc.screentime.started_at';
const SS_KEY_PID = 'projeteduc.screentime.pid';

let _timer = null;
let _warnedSoon = false;
let _warnedFinal = false;
let _locked = false;
let _lockOverlay = null;

function _now() { return Date.now(); }

export function isActive() {
  // mode dev → jamais actif
  if (!document.body.classList.contains('ui-kid')) return false;
  return _getLimitMs() != null;
}

function _getLimitMs() {
  try {
    const mgr = window.__profiles;
    const p = mgr?.active;
    if (!p) return null;
    const lim = p.screenTimeLimit;
    if (typeof lim !== 'number' || lim <= 0) return null;
    return lim * 60 * 1000;
  } catch (_) { return null; }
}

function _getStartedAt(pid) {
  try {
    const storedPid = sessionStorage.getItem(SS_KEY_PID);
    if (storedPid !== pid) return null;
    const t = parseInt(sessionStorage.getItem(SS_KEY_START) || '0', 10);
    return t || null;
  } catch (_) { return null; }
}

function _setStartedAt(pid, t) {
  try {
    sessionStorage.setItem(SS_KEY_PID, pid);
    sessionStorage.setItem(SS_KEY_START, String(t));
  } catch (_) {}
}

export function resetSession(pid) {
  try {
    sessionStorage.removeItem(SS_KEY_START);
    sessionStorage.removeItem(SS_KEY_PID);
  } catch (_) {}
  _warnedSoon = false;
  _warnedFinal = false;
  if (_lockOverlay) { _lockOverlay.remove(); _lockOverlay = null; }
  _locked = false;
}

export function getRemainingMs() {
  const lim = _getLimitMs();
  if (lim == null) return null;
  const mgr = window.__profiles;
  const pid = mgr?.activeId;
  if (!pid) return null;
  let started = _getStartedAt(pid);
  if (!started) {
    started = _now();
    _setStartedAt(pid, started);
  }
  return lim - (_now() - started);
}

function _showToast(text, color = '#ffd84a') {
  const t = document.createElement('div');
  t.textContent = text;
  t.style.cssText = `
    position: fixed; top: 64px; left: 50%; transform: translateX(-50%);
    z-index: 650; background: ${color}; color: #2d2d4a;
    padding: 10px 22px; border-radius: 999px;
    font-family: system-ui, sans-serif; font-size: 14px; font-weight: 700;
    box-shadow: 0 12px 36px rgba(0,0,0,0.3); transition: opacity 0.4s;
  `;
  document.body.appendChild(t);
  setTimeout(() => { t.style.opacity = '0'; }, 5500);
  setTimeout(() => t.remove(), 6000);
}

function _showLock() {
  if (_lockOverlay) return;
  _locked = true;
  const o = document.createElement('div');
  o.id = 'screentime-lock';
  o.style.cssText = `
    position: fixed; inset: 0; z-index: 700;
    background: rgba(10,10,20,0.92); backdrop-filter: blur(8px);
    display: flex; align-items: center; justify-content: center;
    font-family: system-ui, sans-serif; color: #fff;
  `;
  const T = (window.__t) || ((k) => k);
  o.innerHTML = `
    <div style="background:#131326;border:1px solid rgba(255,216,74,0.6);border-radius:22px;padding:36px;max-width:420px;text-align:center;box-shadow:0 30px 80px rgba(0,0,0,0.6);">
      <div style="font-size:64px;line-height:1;margin-bottom:14px;">⏰</div>
      <h2 style="margin:0 0 12px;color:#ffd84a;font-size:24px;">${T('ui.screentime.lock_title')}</h2>
      <p style="margin:0 0 18px;color:#ccc;font-size:14px;line-height:1.5;">${T('ui.screentime.lock_body')}</p>
      <button id="st-parent" style="background:#7adfff;color:#0a0a14;border:0;padding:10px 22px;border-radius:999px;cursor:pointer;font-weight:700;">${T('ui.parent.adult_here_btn')}</button>
    </div>
  `;
  document.body.appendChild(o);
  _lockOverlay = o;
  o.querySelector('#st-parent').addEventListener('click', async () => {
    // Demande mdp parent OU bouton dev mode
    try {
      const PL = await import('./parent_lock.js');
      const T = (window.__t) || ((k) => k);
      const ok = PL.isPasswordSet() ? await PL.promptForPassword() : confirm(T('ui.parent.adult_confirm'));
      if (ok) {
        resetSession(window.__profiles?.activeId);
        o.remove();
        _lockOverlay = null;
        bus.emit('avatar.celebrating', { duration: 1500 });
      }
    } catch (e) {
      console.error('[screentime] unlock err', e);
    }
  });
  bus.emit('avatar.confused', { duration: 2000 });
  bus.emit('screentime.locked', {});
}

function _tick() {
  if (!isActive()) return;
  const remaining = getRemainingMs();
  if (remaining == null) return;
  if (remaining <= 0) {
    if (!_locked) _showLock();
    return;
  }
  // Avertissements
  const T = (window.__t) || ((k) => k);
  if (remaining <= 60_000 && !_warnedFinal) {
    _warnedFinal = true;
    _showToast(T('ui.screentime.warn_1min'), '#ff8888');
    bus.emit('avatar.amazed', { duration: 1500 });
  } else if (remaining <= 5 * 60_000 && !_warnedSoon) {
    _warnedSoon = true;
    _showToast(T('ui.screentime.warn_5min'), '#ffd84a');
  }
}

export function start() {
  if (_timer) clearInterval(_timer);
  _timer = setInterval(_tick, 15_000);  // check toutes les 15s (économe)
  _tick();
  // Re-check au switch de profil
  bus.on('profile.changed', () => { _warnedSoon = false; _warnedFinal = false; if (_lockOverlay) { _lockOverlay.remove(); _lockOverlay = null; _locked = false; } _tick(); });
  bus.on('ui.mode.changed', () => _tick());
}

export function stop() {
  if (_timer) clearInterval(_timer);
  _timer = null;
}

// Expose pour debug + harness
if (typeof window !== 'undefined') {
  window.__screenTime = { isActive, getRemainingMs, start, stop, resetSession };
}
