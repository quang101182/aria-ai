/**
 * TranscriptCaption — Bulles éphémères bas-centre style Jarvis/Halo.
 *
 * Affiche les 2 derniers tours (requête user + réponse aria) sous forme de
 * bulles compactes au bas-centre de l'écran. Utile en :
 *  - mode kid (HUD caché) → l'enfant lit ce qu'il a dit + la réponse
 *  - mode dev → confirmation visuelle live
 *  - mode démo → sous-titres rassurants
 *
 * Pattern Halo `transcript-eph-bubble` : max 2 bulles, fade 5.5s, click dismiss.
 *
 * API :
 *   transcript.pushUser(text)    → bulle "user" cyan claire (à gauche-aligné)
 *   transcript.pushAria(text)    → bulle "aria" blanche (à droite-aligné)
 *   transcript.clearAll()        → efface
 *
 * Bus :
 *   bus.on('transcript.user', d => pushUser(d.text))
 *   bus.on('transcript.aria', d => pushAria(d.text))
 */
import { bus } from './status_bus.js';

const STYLE_TAG_ID = '__transcript_caption_styles';
const FADE_DURATION_MS = 7000;
const MAX_BUBBLES = 4;
const ENABLED_KEY = 'projeteduc.transcript_enabled';

const STYLE_CSS = `
  .tc-root {
    position: fixed; bottom: 12%; left: 50%;
    transform: translateX(-50%);
    z-index: 30;
    width: min(720px, 90vw);
    display: flex; flex-direction: column;
    align-items: stretch; gap: 8px;
    pointer-events: none;
  }
  .tc-bubble {
    pointer-events: auto;
    max-width: 100%;
    padding: 10px 18px;
    border-radius: 18px;
    font-family: 'Quicksand', 'Baloo 2', system-ui, sans-serif;
    font-size: 16px;
    font-weight: 600;
    line-height: 1.35;
    box-shadow: 0 6px 22px rgba(0,0,0,0.35);
    opacity: 0;
    transform: translateY(20px) scale(0.92);
    animation: tc-in 0.32s cubic-bezier(.34,1.4,.64,1) forwards;
    transition: opacity 0.35s ease;
    cursor: pointer;
    user-select: text;
    word-wrap: break-word;
  }
  .tc-bubble.user {
    background: linear-gradient(135deg, rgba(122,223,255,0.92) 0%, rgba(86,196,235,0.92) 100%);
    color: #06294a;
    align-self: flex-end;
    border-bottom-right-radius: 4px;
    max-width: 72%;
  }
  .tc-bubble.aria {
    background: linear-gradient(135deg, rgba(255,255,255,0.96) 0%, rgba(245,251,255,0.96) 100%);
    color: #1a1a2e;
    align-self: flex-start;
    border-bottom-left-radius: 4px;
    max-width: 72%;
  }
  .tc-bubble .tc-label {
    display: block;
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    opacity: 0.65;
    margin-bottom: 2px;
  }
  .tc-bubble.leaving {
    opacity: 0 !important;
    transform: translateY(-10px) scale(0.98);
  }

  @keyframes tc-in {
    to { opacity: 1; transform: translateY(0) scale(1); }
  }

  /* En mode démo TikTok : cache pour ne pas polluer la vidéo */
  body.demo .tc-root { display: none !important; }

  /* Toggle utilisateur : cache si désactivé */
  body.tc-disabled .tc-root { display: none !important; }

  /* En mode PiP (avatar petit en coin) : remonter pour ne pas chevaucher */
  body.has-pip .tc-root { bottom: 22%; }
`;

class TranscriptCaption {
  constructor(container) {
    this._installStyles();
    this.root = document.createElement('div');
    this.root.className = 'tc-root';
    (container || document.body).appendChild(this.root);
    this._bubbles = [];  // [{el, kind, ts, timer}]
    this._enabled = this._loadEnabled();
    this._applyEnabledClass();
    this._wireBus();
  }

  _loadEnabled() {
    try {
      const v = localStorage.getItem(ENABLED_KEY);
      return v === null ? true : v === 'true';  // default ON
    } catch (e) { return true; }
  }

  setEnabled(on) {
    this._enabled = !!on;
    try { localStorage.setItem(ENABLED_KEY, String(this._enabled)); } catch (e) {}
    this._applyEnabledClass();
    if (!this._enabled) this.clearAll();
  }

  isEnabled() { return this._enabled; }

  _applyEnabledClass() {
    document.body.classList.toggle('tc-disabled', !this._enabled);
  }

  _installStyles() {
    if (document.getElementById(STYLE_TAG_ID)) return;
    const tag = document.createElement('style');
    tag.id = STYLE_TAG_ID;
    tag.textContent = STYLE_CSS;
    document.head.appendChild(tag);
  }

  _wireBus() {
    bus.on('transcript.user', (d) => this.pushUser(d?.text));
    bus.on('transcript.aria', (d) => this.pushAria(d?.text));
    bus.on('transcript.clear', () => this.clearAll());
  }

  _push(kind, text, labelText) {
    if (!this._enabled) return;
    text = (text == null ? '' : String(text)).trim();
    if (!text) return;
    const el = document.createElement('div');
    el.className = `tc-bubble ${kind}`;
    if (labelText) {
      const lbl = document.createElement('span');
      lbl.className = 'tc-label';
      lbl.textContent = labelText;
      el.appendChild(lbl);
    }
    const content = document.createElement('span');
    content.textContent = text;
    el.appendChild(content);
    el.addEventListener('click', () => this._dismiss(el));
    this.root.appendChild(el);

    const entry = { el, kind, ts: performance.now(), timer: null };
    this._bubbles.push(entry);
    // Cap : retire les plus anciens si > MAX_BUBBLES
    while (this._bubbles.length > MAX_BUBBLES) {
      const old = this._bubbles.shift();
      this._dismiss(old.el, true);
    }
    // Auto-fade après FADE_DURATION_MS
    entry.timer = setTimeout(() => this._dismiss(el), FADE_DURATION_MS);
  }

  pushUser(text) {
    this._push('user', text, 'Toi');
  }

  pushAria(text) {
    this._push('aria', text, 'Aria');
  }

  _dismiss(el, immediate = false) {
    if (!el || !el.parentNode) return;
    const entry = this._bubbles.find(b => b.el === el);
    if (entry && entry.timer) { clearTimeout(entry.timer); entry.timer = null; }
    this._bubbles = this._bubbles.filter(b => b.el !== el);
    if (immediate) { el.remove(); return; }
    el.classList.add('leaving');
    setTimeout(() => el.remove(), 360);
  }

  clearAll() {
    [...this._bubbles].forEach(b => this._dismiss(b.el, true));
  }
}

export function mountTranscriptCaption(container) {
  const tc = new TranscriptCaption(container);
  if (typeof window !== 'undefined') window.__transcript = tc;
  return tc;
}
