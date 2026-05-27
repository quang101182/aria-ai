/**
 * AnimLayer — couche d'animations 2D au-dessus du canvas TalkingHead.
 *
 * Gère les éléments visuels NON-3D :
 *   - Bulles de pensée (BD-style) au-dessus de l'avatar
 *   - Indicateurs de recherche / loading
 *   - Particules de récompense
 *   - Bulles d'émotion (✨, ?, ❤️)
 *
 * Couplé au StatusBus pour réagir aux évènements globaux.
 *
 * Conventions :
 *   - Container : div absolute par-dessus le canvas avatar, pointer-events: none par défaut.
 *   - Position bulle : au-dessus de l'avatar (top: 8% du viewport, centré horizontalement).
 *     (Phase 1 simplification — Phase 2 calculera la projection 3D réelle de la tête.)
 *   - Toutes les anims CSS keyframes, pas de JS rAF lourd.
 */

import { bus } from './status_bus.js';

const STYLE_TAG_ID = '__anim_layer_styles';

// Positionnement : v0.4.2 (15/05) — bulles déplacées DROITE DE LA TÊTE de l'avatar
// (zone ~30-42% du haut, ~62-78% de la largeur) pour ne plus chevaucher le chalkboard
// pédagogique qui occupe le top de l'écran (author feedback).
const STYLE_CSS = `
  .anim-layer-root {
    position: absolute; inset: 0; pointer-events: none;
    z-index: 5; overflow: hidden;
  }
  .thought-bubble {
    position: absolute; top: 30%; left: 68%; transform: scale(0);
    transform-origin: bottom left;
    background: white; color: #333;
    border-radius: 24px; padding: 12px 22px; min-width: 70px;
    font-family: system-ui, sans-serif; font-size: 20px; font-weight: 600;
    box-shadow: 0 6px 30px rgba(0,0,0,0.35), 0 0 0 4px white;
    animation: bubble-pop 0.28s cubic-bezier(.34,1.6,.64,1) forwards;
    display: flex; align-items: center; gap: 4px;
  }
  /* Queue de la bulle pointant vers la tête (bas-gauche) */
  .thought-bubble::after {
    content: ''; position: absolute; bottom: 8px; left: -14px;
    width: 0; height: 0;
    border-top: 12px solid transparent; border-bottom: 12px solid transparent;
    border-right: 14px solid white;
    filter: drop-shadow(-2px 4px 4px rgba(0,0,0,0.15));
  }
  .thought-bubble .dot {
    width: 8px; height: 8px; border-radius: 50%; background: #555;
    animation: dot-bounce 1.2s ease-in-out infinite;
  }
  .thought-bubble .dot:nth-child(2) { animation-delay: 0.2s; }
  .thought-bubble .dot:nth-child(3) { animation-delay: 0.4s; }
  .thought-bubble.leaving { animation: bubble-pop-out 0.22s ease-in forwards; }

  @keyframes bubble-pop {
    0%   { transform: scale(0) translateY(10px); opacity: 0; }
    70%  { transform: scale(1.08) translateY(-2px); opacity: 1; }
    100% { transform: scale(1) translateY(0); opacity: 1; }
  }
  @keyframes bubble-pop-out {
    0%   { transform: scale(1); opacity: 1; }
    100% { transform: scale(0) translateY(-20px); opacity: 0; }
  }
  @keyframes dot-bounce {
    0%, 60%, 100% { transform: translateY(0); }
    30%           { transform: translateY(-8px); }
  }

  /* Emotion burst : à côté de la tête (gauche ou droite, alterné) */
  .emotion-burst {
    position: absolute; top: 28%; left: 70%; transform: scale(0);
    font-size: 56px;
    animation: burst 1.6s cubic-bezier(.34,1.6,.64,1) forwards;
    pointer-events: none;
    filter: drop-shadow(0 4px 12px rgba(0,0,0,0.4));
  }
  @keyframes burst {
    0%   { transform: scale(0) rotate(-20deg); opacity: 0; }
    25%  { transform: scale(1.4) rotate(8deg); opacity: 1; }
    100% { transform: scale(1) rotate(0deg) translateY(-30px); opacity: 0; }
  }

  /* Search orbit : tournant à droite de la tête */
  .search-orbit {
    position: absolute; top: 32%; left: 72%;
    width: 56px; height: 56px;
    border: 3px solid transparent;
    border-top-color: #7adfff; border-right-color: #7adfff;
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
    box-shadow: 0 0 20px rgba(122,223,255,0.5);
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* Mode PiP (avatar petit en coin) — bulles compactes près de l'avatar */
  .avatar-container.pip ~ .anim-layer-root .thought-bubble,
  body.has-pip .thought-bubble { top: 70%; left: 22%; font-size: 16px; padding: 8px 14px; }
  body.has-pip .emotion-burst  { top: 68%; left: 24%; font-size: 36px; }
  body.has-pip .search-orbit   { top: 72%; left: 26%; width: 40px; height: 40px; }
`;

class AnimLayer {
  constructor(container) {
    this._installStyles();
    this.root = document.createElement('div');
    this.root.className = 'anim-layer-root';
    container.appendChild(this.root);
    this._currentBubble = null;
    this._currentSearch = null;
    this._wireBus();
  }

  _installStyles() {
    if (document.getElementById(STYLE_TAG_ID)) return;
    const tag = document.createElement('style');
    tag.id = STYLE_TAG_ID;
    tag.textContent = STYLE_CSS;
    document.head.appendChild(tag);
  }

  _isTsa() {
    // v0.7.11 — Mode TSA = avatar figé, zéro bulle/burst (charge sensorielle)
    return typeof document !== 'undefined' && document.body && document.body.classList.contains('ui-tsa');
  }

  _wireBus() {
    bus.on('avatar.thinking.start', (d) => { if (this._isTsa()) return; this.showThinking(d.duration); });
    bus.on('avatar.thinking.stop', () => this.hideThinking());
    bus.on('avatar.searching.start', () => { if (this._isTsa()) return; this.showSearching(); });
    bus.on('avatar.searching.stop', () => this.hideSearching());
    bus.on('avatar.amazed', (d) => { if (this._isTsa()) return; this.burst('✨', d.duration); });
    bus.on('avatar.confused', () => { if (this._isTsa()) return; this.burst('❓', 1500); });
    bus.on('avatar.celebrating', () => { if (this._isTsa()) return; this.celebrate(); });
  }

  // ── Bulle de pensée "..." ──
  showThinking(duration = null) {
    this.hideThinking(true);
    const bubble = document.createElement('div');
    bubble.className = 'thought-bubble';
    bubble.innerHTML = '<span class="dot"></span><span class="dot"></span><span class="dot"></span>';
    this.root.appendChild(bubble);
    this._currentBubble = bubble;
    if (duration) {
      setTimeout(() => this.hideThinking(), duration);
    }
  }

  hideThinking(immediate = false) {
    if (!this._currentBubble) return;
    const b = this._currentBubble;
    this._currentBubble = null;
    if (immediate) { b.remove(); return; }
    b.classList.add('leaving');
    setTimeout(() => b.remove(), 230);
  }

  // ── Indicateur de recherche externe ──
  showSearching() {
    this.hideSearching();
    const s = document.createElement('div');
    s.className = 'search-orbit';
    this.root.appendChild(s);
    this._currentSearch = s;
  }

  hideSearching() {
    if (this._currentSearch) { this._currentSearch.remove(); this._currentSearch = null; }
  }

  // ── Bulle d'émotion ponctuelle ──
  burst(emoji, durationMs = 1600) {
    const el = document.createElement('div');
    el.className = 'emotion-burst';
    el.textContent = emoji;
    this.root.appendChild(el);
    setTimeout(() => el.remove(), durationMs + 200);
  }

  celebrate() {
    // Burst plusieurs étoiles décalées dans le temps
    ['🎉','⭐','✨','🌟','💫'].forEach((emoji, i) => {
      setTimeout(() => this.burst(emoji, 1400), i * 120);
    });
  }
}

export function mountAnimLayer(container) {
  const layer = new AnimLayer(container);
  if (typeof window !== 'undefined') window.__animLayer = layer;
  return layer;
}
