/**
 * CloudPastille — mini-indicateur écran enfant (Sprint 6 v0.7.6).
 *
 * Validé : "discret, près du pill profil, visible mais pas intrusif" (author).
 * - Vert  (< 50%) : pas affichée (mode normal, rien à signaler)
 * - Vert  (50-80%) : icône seule 🌿
 * - Orange (80-95%) : icône + pourcentage 🍃 85%
 * - Rouge (95-100%) : icône + alerte ✋ → tap = modal "demande adulte"
 *
 * Refresh : à chaque tour cloud (SSE 'cloud_fallback' ou 'cloud_budget_exceeded')
 *          + au boot + au switch profil.
 */
import { bus } from './status_bus.js';

const STYLE_ID = '__cloud_pastille_styles';
const STYLE_CSS = `
  #cloud-pastille {
    /* v0.8.23 — déplacé top-right pour éviter collision avec kid-llm-pill "Mode magique"
       (rapport author 18/05 screenshot : la pastille 100% se superposait sur Mode magique).
       Position : top-right, sous le HUD h1 ProjetEduc, à gauche du bouton hamburger settings. */
    position: absolute; top: 14px; right: 92px;
    z-index: 285; pointer-events: auto;
    display: none;
    background: rgba(10,10,20,0.55); backdrop-filter: blur(6px);
    padding: 4px 10px 4px 8px; border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.12);
    font-family: system-ui, sans-serif; font-size: 11px;
    cursor: pointer; transition: all 0.2s;
    user-select: none;
  }
  #cloud-pastille.visible { display: inline-flex; align-items: center; gap: 4px; }
  #cloud-pastille:hover { transform: scale(1.05); }
  #cloud-pastille.green  { color: #5cb85c; border-color: rgba(92,184,92,0.4); }
  #cloud-pastille.orange { color: #ffd84a; border-color: rgba(255,216,74,0.5); }
  #cloud-pastille.red    { color: #ff8888; border-color: rgba(255,107,107,0.55);
                           animation: cp-pulse 2s ease-in-out infinite; }
  @keyframes cp-pulse {
    0%, 100% { box-shadow: 0 0 0 0 rgba(255,107,107,0.4); }
    50%      { box-shadow: 0 0 0 6px rgba(255,107,107,0); }
  }
  body.ui-kid #cloud-pastille { /* visible mode kid */ }
  body.ui-dev #cloud-pastille { opacity: 0.7; }
`;

class CloudPastille {
  constructor() {
    this._installStyles();
    this._build();
    this._wire();
    this._lastState = null;
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement('style');
    s.id = STYLE_ID; s.textContent = STYLE_CSS;
    document.head.appendChild(s);
  }

  _build() {
    this.el = document.createElement('div');
    this.el.id = 'cloud-pastille';
    this.el.innerHTML = '<span class="cp-icon">🌿</span><span class="cp-pct"></span>';
    this.el.title = '';
    document.body.appendChild(this.el);
  }

  _wire() {
    this.el.addEventListener('click', () => this._showInfoModal());
    bus.on('profile.changed', () => this.refresh());
    // Refresh périodique (chaque 60s) — peu coûteux
    setInterval(() => this.refresh(), 60_000);
  }

  async refresh() {
    const mgr = window.__profiles;
    const p = mgr?.active;
    if (!p || p.id === '__guest__' || !p.cloudBudget || !p.cloudBudget.amount_usd) {
      this.el.classList.remove('visible');
      return;
    }
    try {
      const cb = p.cloudBudget;
      const url = `/api/cloud_budget_check/${encodeURIComponent(p.id)}`
        + `?amount=${cb.amount_usd}&period=${cb.period || 'month'}&on_exceeded=${cb.on_exceeded || 'fallback_local'}`;
      const r = await fetch(url);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const data = await r.json();
      this._lastState = data;
      const pct = data.pct || 0;
      const iconEl = this.el.querySelector('.cp-icon');
      const pctEl = this.el.querySelector('.cp-pct');
      // Couleur + visibilité selon pct
      this.el.classList.remove('green', 'orange', 'red', 'visible');
      if (pct < 50) {
        // pas visible : rien à signaler
        return;
      } else if (pct < 80) {
        this.el.classList.add('visible', 'green');
        iconEl.textContent = '🌿';
        pctEl.textContent = '';
        this.el.title = `${window.__t('ui.cloud.pastille_kid_available')} · ${window.__t('ui.cloud.pastille_parent_pct').replace('{{pct}}', pct)}`;
      } else if (pct < 95) {
        this.el.classList.add('visible', 'orange');
        iconEl.textContent = '🍃';
        pctEl.textContent = pct + '%';
        this.el.title = window.__t('ui.cloud.pastille_parent_pct').replace('{{pct}}', pct);
      } else {
        this.el.classList.add('visible', 'red');
        iconEl.textContent = '✋';
        pctEl.textContent = pct + '%';
        this.el.title = `${window.__t('ui.cloud.pastille_kid_done')} · ${window.__t('ui.cloud.pastille_parent_pct').replace('{{pct}}', pct)}`;
      }
    } catch (e) {
      console.warn('[cloud-pastille] refresh err', e);
    }
  }

  _showInfoModal() {
    const s = this._lastState;
    if (!s) return;
    const overlay = document.createElement('div');
    overlay.style.cssText = 'position:fixed;inset:0;z-index:680;background:rgba(0,0,0,0.6);'
      + 'backdrop-filter:blur(6px);display:flex;align-items:center;justify-content:center;';
    const isKid = document.body.classList.contains('ui-kid');
    const T = window.__t;
    const msg = (s.pct >= 95) ? `✨ ${T('ui.cloud.pastille_kid_done')}`
              : (s.pct >= 80) ? `🍃 ${T('ui.cloud.pastille_parent_pct').replace('{{pct}}', s.pct)}`
              : `🌿 ${T('ui.cloud.pastille_kid_available')}`;
    const detail = T('ui.cloud.pastille_parent_detail')
      .replace('{{spent}}', (s.current_cost || 0).toFixed(4))
      .replace('{{limit}}', s.limit)
      .replace('{{period}}', T('ui.cloud.period_' + (s.period || 'month')));
    overlay.innerHTML = `
      <div style="background:#131326;border:1px solid rgba(122,223,255,0.3);border-radius:20px;padding:28px;max-width:380px;text-align:center;color:#fff;font-family:system-ui,sans-serif;">
        <div style="font-size:48px;line-height:1;margin-bottom:10px;">💎</div>
        <h2 style="margin:0 0 12px;color:#7adfff;font-size:20px;">${T('ui.kid.mode_magic')}</h2>
        <p style="margin:0 0 12px;color:#ccc;font-size:14px;line-height:1.5;">${msg}</p>
        ${!isKid ? `<p style="margin:0 0 12px;color:#888;font-size:11px;">${detail}</p>` : ''}
        <button id="cp-modal-close" style="background:#7adfff;color:#0a0a14;border:0;padding:10px 22px;border-radius:999px;font-weight:700;cursor:pointer;">OK</button>
      </div>
    `;
    document.body.appendChild(overlay);
    overlay.querySelector('#cp-modal-close').addEventListener('click', () => overlay.remove());
    overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });
  }
}

let _instance = null;
export function mountCloudPastille() {
  if (_instance) return _instance;
  _instance = new CloudPastille();
  if (typeof window !== 'undefined') window.__cloudPastille = _instance;
  return _instance;
}
