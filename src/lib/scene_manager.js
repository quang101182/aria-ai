/**
 * SceneManager — orchestrateur des scènes ProjetEduc.
 *
 * Une "scène" = un univers visuel + comportement (avatar / cosmos / map / classroom / atelier...).
 * Switch scène = transition animée (fade out scène A → fade in scène B).
 *
 * Quand on entre dans une scène "à contenu" (cosmos, map, ...), l'avatar passe
 * automatiquement en mode PiP. Quand on revient à la scène "avatar", il redevient fullscreen.
 *
 * Usage :
 *   import { mountSceneManager } from './lib/scene_manager.js';
 *   const sm = mountSceneManager({ avatarContainer, sceneRoot: document.getElementById('scenes') });
 *   sm.register('cosmos', new CosmosScene(...));
 *   await sm.switchTo('cosmos');
 */

import { bus } from './status_bus.js';

const STYLE_ID = '__scene_manager_styles';
const STYLE_CSS = `
  .scene-root {
    position: absolute; inset: 0;
    z-index: 2;
    pointer-events: none;
  }
  .scene {
    position: absolute; inset: 0;
    opacity: 0;
    transform: scale(1.12);
    transition: opacity 0.6s cubic-bezier(.16,.84,.44,1), transform 0.6s cubic-bezier(.16,.84,.44,1);
    pointer-events: none;
  }
  .scene.active {
    opacity: 1;
    transform: scale(1);
    pointer-events: auto;
  }
  /* Flash de transition au switch */
  .scene-flash {
    position: absolute; inset: 0;
    background: radial-gradient(ellipse at center, rgba(122,223,255,0.35), transparent 70%);
    pointer-events: none;
    z-index: 50;
    opacity: 0;
    animation: scene-flash-anim 0.6s ease-out forwards;
  }
  @keyframes scene-flash-anim {
    0%   { opacity: 0; transform: scale(0.6); }
    40%  { opacity: 1; transform: scale(1.1); }
    100% { opacity: 0; transform: scale(1.3); }
  }
  .scene-placeholder {
    display: flex; align-items: center; justify-content: center;
    font-family: system-ui, sans-serif;
    color: rgba(255,255,255,0.6);
    font-size: 32px;
    background: radial-gradient(ellipse at center, rgba(20,20,40,0.85), rgba(5,5,12,0.95));
  }
  .scene-back-btn {
    position: absolute; top: 16px; left: 50%; transform: translateX(-50%);
    z-index: 100;
    background: rgba(10, 10, 20, 0.85);
    color: #7adfff;
    border: 1px solid rgba(122, 223, 255, 0.6);
    backdrop-filter: blur(6px);
    padding: 8px 16px;
    border-radius: 999px;
    font-family: system-ui, sans-serif;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    pointer-events: auto;
    opacity: 0;
    transform: translateX(-50%) translateY(-12px);
    transition: opacity 0.3s ease 0.4s, transform 0.3s ease 0.4s, background 0.15s ease;
    display: flex; align-items: center; gap: 6px;
  }
  .scene-back-btn:hover {
    background: rgba(29, 53, 87, 0.95);
    border-color: #7adfff;
  }
  .scene.active .scene-back-btn {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
`;

/**
 * Interface Scene (à implémenter par chaque scène concrète) :
 *   - name: string
 *   - element: HTMLElement
 *   - avatarPiPCorner?: 'top-left'|'top-right'|'bottom-left'|'bottom-right'
 *   - async onEnter(): void  -- appelé après que la scene devient active
 *   - async onLeave(): void  -- appelé avant que la scene devienne inactive
 */

export class PlaceholderScene {
  constructor(name, label, opts = {}) {
    this.name = name;
    this.avatarPiPCorner = opts.avatarPiPCorner || 'bottom-right';
    this.element = document.createElement('div');
    this.element.className = 'scene scene-placeholder';
    this.element.dataset.scene = name;
    this.element.innerHTML = `<div>${label}</div>`;
  }
  async onEnter() {}
  async onLeave() {}
}

/**
 * IFrameScene — encapsule une scène autonome dans un iframe.
 * Pattern Jarvis (cosmos POC 4244 LOC isolé).
 * Avantages : isolation CSS/JS, crash isolé, lazy-load.
 * Communication parent ↔ scene via postMessage (à ajouter Phase 2.5+).
 */
export class IFrameScene {
  constructor(name, url, opts = {}) {
    this.name = name;
    this.url = url;
    this.avatarPiPCorner = opts.avatarPiPCorner || 'bottom-right';
    this.element = document.createElement('div');
    this.element.className = 'scene';
    this.element.dataset.scene = name;
    this._iframe = null;
    this._loaded = false;
    this._sceneReady = false; // postMessage 'cosmos-poc-ready' reçu
    this._exposedTools = []; // tools exposés par la scène (annoncés au ready)
    this._cmdCounter = 0;
    this._pendingCmds = new Map(); // cmdId → {resolve, reject, timeout}
    this._keepWarm = opts.keepWarm !== false;
    this._installMessageListener();
  }

  _installMessageListener() {
    if (this._msgHandler) return;
    this._msgHandler = (ev) => {
      // Source check : event doit venir de notre iframe
      if (!this._iframe || ev.source !== this._iframe.contentWindow) return;
      const m = ev.data;
      if (!m || typeof m !== 'object') return;

      // Ready ping : la scène signale qu'elle est prête + annonce ses tools
      if (m.type === 'cosmos-poc-ready' || m.type === 'scene-ready') {
        this._sceneReady = true;
        this._exposedTools = m.tools || [];
        bus.emit('scene.ready', { scene: this.name, tools: this._exposedTools, version: m.version });
        return;
      }

      // Réponse à une commande
      if (m.type === 'cosmos-cmd-result' || m.type === 'scene-cmd-result') {
        const pending = this._pendingCmds.get(m.cmdId);
        if (!pending) return;
        this._pendingCmds.delete(m.cmdId);
        clearTimeout(pending.timeout);
        if (m.error) pending.reject(new Error(m.error));
        else pending.resolve(m.result);
        return;
      }

      // Event spontané de la scène (ex: story-beat)
      if (m.type && m.type.startsWith('cosmos-')) {
        bus.emit(`scene.${this.name}.${m.type}`, m);
      }
    };
    window.addEventListener('message', this._msgHandler);
  }

  /** Envoie une commande à l'iframe et retourne une Promise sur le résultat. */
  command(tool, ...args) {
    return new Promise((resolve, reject) => {
      if (!this._iframe || !this._iframe.contentWindow) {
        return reject(new Error('iframe pas montée'));
      }
      const cmdId = `${this.name}_${++this._cmdCounter}_${Date.now()}`;
      const timeout = setTimeout(() => {
        if (this._pendingCmds.has(cmdId)) {
          this._pendingCmds.delete(cmdId);
          reject(new Error(`cmd ${tool} timeout after 8s`));
        }
      }, 8000);
      this._pendingCmds.set(cmdId, { resolve, reject, timeout });
      this._iframe.contentWindow.postMessage(
        { type: 'cosmos-cmd', tool, args, cmdId }, '*'
      );
    });
  }

  get isSceneReady() { return this._sceneReady; }
  get exposedTools() { return [...this._exposedTools]; }

  async onEnter() {
    if (!this._iframe) {
      this._iframe = document.createElement('iframe');
      this._iframe.src = this.url;
      this._iframe.allow = 'autoplay; clipboard-write; fullscreen';
      this._iframe.style.cssText = 'border: 0; width: 100%; height: 100%; display: block; background: #000;';
      this._iframe.title = `Scene ${this.name}`;
      this.element.appendChild(this._iframe);
      // Attendre le load avec timeout 8s
      await new Promise((resolve) => {
        let done = false;
        const timer = setTimeout(() => { if (!done) { done = true; resolve(); } }, 8000);
        this._iframe.addEventListener('load', () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          this._loaded = true;
          resolve();
        }, { once: true });
      });
    }
  }

  async onLeave() {
    if (!this._keepWarm && this._iframe) {
      this._iframe.remove();
      this._iframe = null;
      this._loaded = false;
    }
  }

  // Envoyer une commande à la scène (pattern cosmos_focus, cosmos_planet_story, etc.)
  postMessage(msg) {
    if (this._iframe && this._iframe.contentWindow) {
      try { this._iframe.contentWindow.postMessage(msg, '*'); } catch (e) {}
    }
  }
}

class SceneManager {
  constructor({ avatarContainer, sceneRoot }) {
    this._installStyles();
    this.avatar = avatarContainer;
    this.root = sceneRoot || this._buildRoot();
    this.scenes = new Map();
    this.current = 'avatar'; // scène implicite "avatar" = pas de scène = fullscreen avatar
    this._backLabel = 'Retour avatar';
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const t = document.createElement('style');
    t.id = STYLE_ID;
    t.textContent = STYLE_CSS;
    document.head.appendChild(t);
  }

  _buildRoot() {
    const r = document.createElement('div');
    r.className = 'scene-root';
    r.id = 'scenes';
    document.body.appendChild(r);
    return r;
  }

  register(scene) {
    if (!scene || !scene.name || !scene.element) throw new Error('Scene invalide');
    this.scenes.set(scene.name, scene);
    if (!scene.element.parentElement) this.root.appendChild(scene.element);
  }

  _showFlash() {
    const flash = document.createElement('div');
    flash.className = 'scene-flash';
    this.root.appendChild(flash);
    setTimeout(() => flash.remove(), 700);
  }

  _ensureBackButton(sceneEl, label) {
    if (sceneEl.querySelector('.scene-back-btn')) return;
    const btn = document.createElement('button');
    btn.className = 'scene-back-btn';
    btn.innerHTML = `← ${label || 'Retour avatar'}`;
    btn.addEventListener('click', () => this.switchTo('avatar'));
    sceneEl.appendChild(btn);
  }

  async switchTo(name) {
    if (this.current === name) return;
    const from = this.current;
    const to = name;
    bus.emit('scene.transition.start', { from, to });

    // Quitter scène actuelle
    if (from !== 'avatar') {
      const s = this.scenes.get(from);
      if (s) {
        try { await s.onLeave(); } catch (e) { console.error('onLeave err', e); }
        s.element.classList.remove('active');
      }
    }

    // v0.8.2 — Toggle body.has-scene-<name> pour les CSS anti-collision (zones UI réservées)
    document.body.classList.forEach((c) => {
      if (c.startsWith('has-scene-')) document.body.classList.remove(c);
    });

    // Si on retourne au mode "avatar" (= pas de scène), avatar fullscreen
    if (to === 'avatar') {
      this.avatar.toFullscreen();
      this.current = 'avatar';
      bus.emit('scene.transition.complete', { scene: 'avatar' });
      return;
    }

    // Sinon, activer la nouvelle scène
    const next = this.scenes.get(to);
    if (!next) {
      console.error(`[sm] scène inconnue: ${to}`);
      bus.emit('scene.transition.error', { from, to, reason: 'unknown' });
      return;
    }

    // Avatar passe en PiP dans le coin demandé par la scène
    this.avatar.toPiP(next.avatarPiPCorner || 'bottom-right');

    // Bouton retour avatar (un par scène, créé à la 1re activation)
    this._ensureBackButton(next.element, this._backLabel);

    // Flash de transition (cosmétique, ne bloque pas)
    this._showFlash();

    // Activer visuel (transition CSS)
    next.element.classList.add('active');
    // v0.8.2 — Classe body anti-collision (zones UI réservées doc projeteduc_ui_zones.md)
    document.body.classList.add('has-scene-' + to);

    try { await next.onEnter(); } catch (e) { console.error('onEnter err', e); }

    this.current = to;
    bus.emit('scene.transition.complete', { scene: to });
  }

  /** Permet d'i18n-iser le label du bouton retour depuis l'extérieur. */
  setBackLabel(label) { this._backLabel = label; }

  list() { return [...this.scenes.keys()]; }
}

export function mountSceneManager(opts) {
  const sm = new SceneManager(opts);
  if (typeof window !== 'undefined') window.__sceneManager = sm;
  return sm;
}
