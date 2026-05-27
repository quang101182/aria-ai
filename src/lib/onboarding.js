/**
 * Onboarding — modale séquentielle au 1er lancement (Sprint 6 v0.7.9).
 *
 * Trigger : si localStorage 'projeteduc.onboarding.done' absent.
 * 5 étapes : bienvenue → choisir avatar → créer profil → mode kid → tip pédago.
 * Skippable à tout moment (bouton "Passer" en haut-droite).
 */
import { bus } from './status_bus.js';

const KEY_DONE = 'projeteduc.onboarding.done';
const STYLE_ID = '__onboarding_styles';

const STYLE_CSS = `
  #onboarding-overlay {
    position: fixed; inset: 0;
    z-index: 720; display: none;
    background: rgba(5,5,15,0.85); backdrop-filter: blur(10px);
    align-items: center; justify-content: center;
    font-family: 'Baloo 2', 'Quicksand', system-ui, sans-serif;
    color: #fff;
  }
  #onboarding-overlay.open { display: flex; }
  .ob-card {
    background: linear-gradient(135deg, #1a1a2e, #131326);
    border: 1px solid rgba(122,223,255,0.35);
    border-radius: 24px;
    padding: 36px 40px;
    width: min(560px, 92vw);
    box-shadow: 0 28px 80px rgba(0,0,0,0.55);
    text-align: center;
    position: relative;
  }
  .ob-skip {
    position: absolute; top: 16px; right: 18px;
    background: transparent; border: 0; color: #888;
    cursor: pointer; font-size: 12px;
  }
  .ob-skip:hover { color: #fff; }
  .ob-progress {
    display: flex; gap: 6px; justify-content: center; margin-bottom: 16px;
  }
  .ob-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: rgba(255,255,255,0.18);
  }
  .ob-dot.active { background: #7adfff; }
  .ob-dot.done { background: #5cb85c; }
  .ob-emoji { font-size: 64px; line-height: 1; margin-bottom: 12px; }
  .ob-title { font-size: 24px; font-weight: 800; color: #7adfff; margin: 0 0 12px; }
  .ob-desc { font-size: 15px; color: #ddd; line-height: 1.6; margin: 0 0 24px; }
  .ob-actions { display: flex; gap: 12px; justify-content: center; }
  .ob-btn {
    padding: 12px 28px; border-radius: 999px;
    cursor: pointer; font-size: 14px; font-weight: 700;
    border: 0; font-family: inherit;
  }
  .ob-btn.primary { background: linear-gradient(135deg, #7adfff, #5273ff); color: #0a0a14; }
  .ob-btn.primary:hover { transform: scale(1.04); }
  .ob-btn.secondary { background: transparent; color: #888; border: 1px solid rgba(255,255,255,0.15); }
  .ob-btn.secondary:hover { color: #ccc; background: rgba(255,255,255,0.04); }
`;

// v0.7.12 — Steps lus dynamiquement depuis i18n bundle au render. La structure
// reste constante (emoji + index), seuls les labels sont traduits.
const STEPS_META = [
  { emoji: '👋', titleKey: 'ui.onboarding.step1_title', descKey: 'ui.onboarding.step1_body' },
  { emoji: '👤', titleKey: 'ui.onboarding.step2_title', descKey: 'ui.onboarding.step2_body' },
  { emoji: '🔒', titleKey: 'ui.onboarding.step3_title', descKey: 'ui.onboarding.step3_body' },
  { emoji: '👶', titleKey: 'ui.onboarding.step4_title', descKey: 'ui.onboarding.step4_body' },
  { emoji: '🎓', titleKey: 'ui.onboarding.step5_title', descKey: 'ui.onboarding.step5_body' },
];

class Onboarding {
  constructor() {
    this._installStyles();
    this._build();
    this._wire();
    this._step = 0;
  }
  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement('style');
    s.id = STYLE_ID; s.textContent = STYLE_CSS;
    document.head.appendChild(s);
  }
  _build() {
    this.root = document.createElement('div');
    this.root.id = 'onboarding-overlay';
    this.root.innerHTML = `
      <div class="ob-card">
        <button class="ob-skip" id="ob-skip">✕</button>
        <div class="ob-progress" id="ob-progress"></div>
        <div class="ob-emoji" id="ob-emoji"></div>
        <h2 class="ob-title" id="ob-title"></h2>
        <p class="ob-desc" id="ob-desc"></p>
        <div class="ob-actions">
          <button class="ob-btn secondary" id="ob-prev">←</button>
          <button class="ob-btn primary" id="ob-next">→</button>
        </div>
      </div>
    `;
    document.body.appendChild(this.root);
  }
  _wire() {
    this.root.querySelector('#ob-skip').addEventListener('click', () => this.close(true));
    this.root.querySelector('#ob-next').addEventListener('click', () => this.next());
    this.root.querySelector('#ob-prev').addEventListener('click', () => this.prev());
    // v0.7.12 — Re-render au changement de locale (onboarding visible)
    bus.on('locale.changed', () => { if (this.root.classList.contains('open')) this._render(); });
  }
  _t(key, fallback) {
    if (typeof window !== 'undefined' && window.__t) return window.__t(key);
    return fallback || key;
  }
  _render() {
    const meta = STEPS_META[this._step];
    if (!meta) return this.close(true);
    const isLast = (this._step === STEPS_META.length - 1);
    this.root.querySelector('#ob-emoji').textContent = meta.emoji;
    this.root.querySelector('#ob-title').textContent = this._t(meta.titleKey);
    this.root.querySelector('#ob-desc').textContent = this._t(meta.descKey);
    const nextBtn = this.root.querySelector('#ob-next');
    nextBtn.textContent = isLast ? this._t('ui.onboarding.finish') : this._t('ui.onboarding.next');
    const prev = this.root.querySelector('#ob-prev');
    prev.style.display = this._step === 0 ? 'none' : '';
    prev.textContent = this._t('ui.onboarding.prev');
    const skip = this.root.querySelector('#ob-skip');
    skip.textContent = '✕ ' + this._t('ui.onboarding.skip');
    // Progress dots
    const prog = this.root.querySelector('#ob-progress');
    prog.innerHTML = '';
    for (let i = 0; i < STEPS_META.length; i++) {
      const d = document.createElement('div');
      d.className = 'ob-dot' + (i === this._step ? ' active' : (i < this._step ? ' done' : ''));
      prog.appendChild(d);
    }
  }
  start() {
    this._step = 0;
    this._render();
    this.root.classList.add('open');
    bus.emit('onboarding.start');
  }
  next() {
    if (this._step >= STEPS_META.length - 1) { this.close(false); return; }
    this._step += 1; this._render();
  }
  prev() {
    if (this._step <= 0) return;
    this._step -= 1; this._render();
  }
  close(skipped) {
    this.root.classList.remove('open');
    try { localStorage.setItem(KEY_DONE, '1'); } catch (_) {}
    bus.emit('onboarding.complete', { skipped });
  }
}

export function mountOnboarding(opts = {}) {
  const ob = new Onboarding();
  // Auto-start si jamais complété (sauf si ?skip_onboarding=1)
  try {
    const urlSkip = new URLSearchParams(location.search).get('skip_onboarding') === '1';
    const done = localStorage.getItem(KEY_DONE) === '1';
    if (!done && !urlSkip && !opts.skipAuto) {
      setTimeout(() => ob.start(), 600);
    }
  } catch (_) {}
  if (typeof window !== 'undefined') window.__onboarding = ob;
  return ob;
}
