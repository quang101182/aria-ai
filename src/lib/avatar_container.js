/**
 * AvatarContainer — gère le mode d'affichage de l'avatar TalkingHead.
 *
 * 2 modes :
 *   - fullscreen : avatar plein viewport (par défaut)
 *   - pip       : avatar dans une bulle ronde déplaçable (Picture-in-Picture)
 *
 * Transition CSS fluide entre les deux. Position PiP persistée localStorage.
 *
 * Usage :
 *   import { mountAvatarContainer } from './lib/avatar_container.js';
 *   const ac = mountAvatarContainer(document.getElementById('avatar'));
 *   ac.toPiP();        // bascule en PiP en bas-droite
 *   ac.toFullscreen(); // retour fullscreen
 *   ac.setPiPCorner('bottom-left'); // bottom-left | bottom-right | top-left | top-right
 */

import { bus } from './status_bus.js';

const STYLE_ID = '__avatar_container_styles';

const STYLE_CSS = `
  .ac-wrap {
    position: absolute;
    transition:
      top 0.45s cubic-bezier(.34,1.2,.64,1),
      left 0.45s cubic-bezier(.34,1.2,.64,1),
      width 0.45s cubic-bezier(.34,1.2,.64,1),
      height 0.45s cubic-bezier(.34,1.2,.64,1),
      border-radius 0.45s ease,
      box-shadow 0.45s ease,
      transform 0.3s ease;
    overflow: hidden;
    background: #0a0a14;
  }
  .ac-wrap.fullscreen {
    top: 0; left: 0; right: 0; bottom: 0;
    width: 100%; height: 100%;
    border-radius: 0;
    box-shadow: none;
  }
  .ac-wrap.pip {
    width: 220px; height: 220px;
    border-radius: 50%;
    box-shadow: 0 12px 40px rgba(0,0,0,0.55), 0 0 0 4px rgba(122,223,255,0.4);
    cursor: grab;
    border: 3px solid rgba(122,223,255,0.7);
    animation: pip-glow 3.5s ease-in-out infinite;
    /* v0.7.0 — z-index élevé : doit être visible au-dessus des scènes (cosmos/world)
       mais sous le drawer settings (z=250) et le carrousel/diagnostic (z=350+). */
    z-index: 200;
  }
  @keyframes pip-glow {
    0%, 100% { box-shadow: 0 12px 40px rgba(0,0,0,0.55), 0 0 0 4px rgba(122,223,255,0.30), 0 0 24px rgba(122,223,255,0.25); }
    50%      { box-shadow: 0 12px 40px rgba(0,0,0,0.55), 0 0 0 4px rgba(122,223,255,0.55), 0 0 40px rgba(122,223,255,0.55); }
  }
  .ac-wrap.pip.dragging {
    cursor: grabbing;
    transform: scale(1.04);
    animation: none;
    box-shadow: 0 18px 56px rgba(0,0,0,0.7), 0 0 0 4px rgba(122,223,255,0.9), 0 0 60px rgba(122,223,255,0.8);
  }
  .ac-wrap.pip:hover:not(.dragging) {
    transform: scale(1.03);
  }
  .ac-pip-hint {
    position: absolute; bottom: -32px; left: 50%; transform: translateX(-50%);
    background: rgba(10,10,20,0.9); color: #7adfff;
    padding: 4px 10px; border-radius: 999px; font-size: 11px;
    font-family: system-ui, sans-serif; white-space: nowrap;
    animation: hint-fade 4s ease-in-out forwards;
    pointer-events: none;
    border: 1px solid rgba(122,223,255,0.4);
  }
  @keyframes hint-fade {
    0% { opacity: 0; transform: translateX(-50%) translateY(-6px); }
    15%, 75% { opacity: 1; transform: translateX(-50%) translateY(0); }
    100% { opacity: 0; transform: translateX(-50%) translateY(6px); }
  }
  /* En PiP, le HUD interne de TalkingHead reste mais on cadre sur la tête */
  .ac-wrap.pip canvas {
    /* TalkingHead expose son canvas dans le wrapper */
    transform: scale(1.5);
    transform-origin: 50% 35%;
  }
  .ac-drag-handle {
    position: absolute; top: 0; left: 0; right: 0; bottom: 0;
    z-index: 2; user-select: none;
  }
`;

const STORAGE_KEY = 'projeteduc.pip.pos';

class AvatarContainer {
  constructor(originalNode) {
    this._installStyles();
    // On encapsule l'élément avatar dans un wrapper qu'on peut translater
    const parent = originalNode.parentElement;
    this.wrap = document.createElement('div');
    this.wrap.className = 'ac-wrap fullscreen';
    this.wrap.id = 'avatar-wrap';
    parent.insertBefore(this.wrap, originalNode);
    this.wrap.appendChild(originalNode);

    // Garde la node avatar dans le wrapper, taille 100%
    originalNode.style.width = '100%';
    originalNode.style.height = '100%';
    originalNode.style.position = 'absolute';
    originalNode.style.inset = '0';

    this.mode = 'fullscreen';
    this._pipPos = this._loadPos() || { left: null, top: null };
    this._installDrag();
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const t = document.createElement('style');
    t.id = STYLE_ID;
    t.textContent = STYLE_CSS;
    document.head.appendChild(t);
  }

  _loadPos() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }

  _savePos() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(this._pipPos)); } catch (e) {}
  }

  _installDrag() {
    let dragging = false;
    let offsetX = 0, offsetY = 0;

    const onDown = (e) => {
      if (this.mode !== 'pip') return;
      const ev = e.touches ? e.touches[0] : e;
      dragging = true;
      this.wrap.classList.add('dragging');
      this.wrap.style.transition = 'none'; // pas de smoothing pendant drag
      const r = this.wrap.getBoundingClientRect();
      offsetX = ev.clientX - r.left;
      offsetY = ev.clientY - r.top;
      e.preventDefault();
    };
    const onMove = (e) => {
      if (!dragging) return;
      const ev = e.touches ? e.touches[0] : e;
      const w = this.wrap.offsetWidth;
      const h = this.wrap.offsetHeight;
      const maxX = window.innerWidth - w;
      const maxY = window.innerHeight - h;
      const left = Math.max(0, Math.min(maxX, ev.clientX - offsetX));
      const top = Math.max(0, Math.min(maxY, ev.clientY - offsetY));
      this.wrap.style.left = left + 'px';
      this.wrap.style.top = top + 'px';
      this._pipPos = { left, top };
    };
    const onUp = () => {
      if (!dragging) return;
      dragging = false;
      this.wrap.classList.remove('dragging');
      this.wrap.style.transition = '';
      this._savePos();
      bus.emit('avatar.pip.moved', { ...this._pipPos });
    };

    this.wrap.addEventListener('mousedown', onDown);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    this.wrap.addEventListener('touchstart', onDown, { passive: false });
    window.addEventListener('touchmove', onMove, { passive: false });
    window.addEventListener('touchend', onUp);
  }

  toPiP(corner = null) {
    if (this.mode === 'pip') return;
    this.mode = 'pip';
    this.wrap.classList.remove('fullscreen');
    this.wrap.classList.add('pip');
    // v0.8.4 — flag body.has-pip pour CSS anti-collision (zones UI réservées)
    document.body.classList.add('has-pip');

    let pos = this._pipPos;
    if (corner) pos = this._cornerPos(corner);
    if (!pos || pos.left === null) pos = this._cornerPos('bottom-right');

    this.wrap.style.left = pos.left + 'px';
    this.wrap.style.top = pos.top + 'px';
    this._pipPos = pos;
    this._savePos();

    // Hint "drag-moi" au tout premier passage en PiP (persistance localStorage)
    try {
      if (!localStorage.getItem('projeteduc.pip.hintShown')) {
        const hint = document.createElement('div');
        hint.className = 'ac-pip-hint';
        hint.textContent = '✋ déplaçable';
        this.wrap.appendChild(hint);
        setTimeout(() => hint.remove(), 4200);
        localStorage.setItem('projeteduc.pip.hintShown', '1');
      }
    } catch (e) {}

    bus.emit('avatar.mode.changed', { mode: 'pip', pos });
  }

  toFullscreen() {
    if (this.mode === 'fullscreen') return;
    this.mode = 'fullscreen';
    this.wrap.classList.remove('pip');
    this.wrap.classList.add('fullscreen');
    this.wrap.style.left = '';
    this.wrap.style.top = '';
    // v0.8.4 — Cleanup flag body.has-pip
    document.body.classList.remove('has-pip');
    bus.emit('avatar.mode.changed', { mode: 'fullscreen' });
  }

  toggle() {
    if (this.mode === 'fullscreen') this.toPiP();
    else this.toFullscreen();
  }

  _cornerPos(corner) {
    const w = 220, h = 220, margin = 24;
    const W = window.innerWidth, H = window.innerHeight;
    switch (corner) {
      case 'top-left':     return { left: margin,         top: margin };
      case 'top-right':    return { left: W - w - margin, top: margin };
      case 'bottom-left':  return { left: margin,         top: H - h - margin };
      case 'bottom-right':
      default:             return { left: W - w - margin, top: H - h - margin };
    }
  }

  setPiPCorner(corner) {
    const pos = this._cornerPos(corner);
    this._pipPos = pos;
    if (this.mode === 'pip') {
      this.wrap.style.left = pos.left + 'px';
      this.wrap.style.top = pos.top + 'px';
    }
    this._savePos();
  }

  get isPiP() { return this.mode === 'pip'; }
}

export function mountAvatarContainer(node) {
  const ac = new AvatarContainer(node);
  if (typeof window !== 'undefined') window.__avatarContainer = ac;
  return ac;
}
