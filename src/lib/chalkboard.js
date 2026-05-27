/**
 * Chalkboard — Tableau pédagogique animé que l'avatar manipule pour ENSEIGNER VISUELLEMENT.
 *
 * Vision (demande author 14/05 ~21h50) : un LLM qui parle ne suffit pas. Pour qu'un
 * enfant apprenne, il faut du VISUEL. Quand l'avatar dit "1 + 1 = ?", il doit
 * AFFICHER les tokens dans des bulles, attendre la réponse, puis révéler "2"
 * (ou marquer doucement l'erreur, sans croix agressive).
 *
 * V0 = maths. V1+ = vocabulaire, géo, sciences (extensible via les `kind` de token).
 *
 * Tools backend exposés au LLM :
 *   - chalkboard_show(parts: [{text, kind?}])   → affiche tokens
 *   - chalkboard_reveal(value, correct?)        → remplace dernier "?" par valeur
 *   - chalkboard_clear()                         → efface
 *
 * Côté JS : window.__chalkboard.{show,reveal,clear,...}
 * Couplé au bus pour orchestration future (Phase 6 quiz, etc.).
 */
import { bus } from './status_bus.js';

const STYLE_TAG_ID = '__chalkboard_styles';

const STYLE_CSS = `
  .chalkboard-root {
    position: absolute;
    top: 6%;
    left: 50%;
    transform: translateX(-50%);
    z-index: 12;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 18px;
    pointer-events: none;
    max-width: 92vw;
  }
  .chalkboard-root.hidden { opacity: 0; pointer-events: none; }

  .cb-question {
    background: linear-gradient(135deg, #fff 0%, #f5fbff 100%);
    color: #1a1a2e;
    border-radius: 26px;
    padding: 16px 28px;
    font-family: 'Quicksand', 'Baloo 2', system-ui, sans-serif;
    font-weight: 700;
    font-size: 30px;
    line-height: 1.25;
    max-width: 720px;
    text-align: center;
    box-shadow: 0 10px 36px rgba(0,0,0,0.32), 0 0 0 5px rgba(122,223,255,0.18);
    transform: scale(0) translateY(20px);
    animation: cb-pop 0.36s cubic-bezier(.34,1.6,.64,1) forwards;
    position: relative;
  }
  .cb-question::after {
    content: '';
    position: absolute; bottom: -16px; left: 50%; transform: translateX(-50%);
    width: 0; height: 0;
    border-left: 16px solid transparent; border-right: 16px solid transparent;
    border-top: 16px solid #fff;
    filter: drop-shadow(0 4px 6px rgba(0,0,0,0.18));
  }
  .cb-question.cb-leaving { animation: cb-fade-out 0.4s ease-in forwards; }

  .cb-tokens-row {
    display: flex; flex-direction: row; align-items: center; gap: 14px;
    flex-wrap: wrap; justify-content: center;
  }

  /* Count : groupes d'objets visuels (ex. 3 pommes) */
  .cb-count-group {
    display: flex; align-items: center; gap: 6px; padding: 8px 16px;
    background: rgba(255,255,255,0.92); border-radius: 18px;
    box-shadow: 0 6px 22px rgba(0,0,0,0.25);
  }
  .cb-count-item {
    font-size: 36px;
    transform: scale(0); display: inline-block;
    animation: cb-pop 0.32s cubic-bezier(.34,1.6,.64,1) forwards;
  }

  /* Compare : 2 colonnes côte à côte */
  .cb-compare-row {
    display: flex; flex-direction: row; gap: 20px; align-items: stretch;
  }
  .cb-compare-col {
    background: white; color: #1a1a2e;
    border-radius: 22px; padding: 18px 22px; min-width: 200px;
    box-shadow: 0 8px 28px rgba(0,0,0,0.30);
    text-align: center;
    transform: scale(0) translateY(20px);
    animation: cb-pop 0.38s cubic-bezier(.34,1.6,.64,1) forwards;
  }
  .cb-compare-col .cb-compare-label {
    font-size: 20px; font-weight: 700; color: #56c4eb; margin-bottom: 8px;
  }
  .cb-compare-col .cb-compare-value {
    font-size: 38px; font-weight: 700;
  }
  .cb-compare-col.right { animation-delay: 0.15s; }

  /* Progress bar : ex. exercice 2/5 */
  .cb-progress {
    width: min(640px, 80vw);
    background: rgba(255,255,255,0.92); border-radius: 18px; padding: 12px 18px;
    box-shadow: 0 8px 28px rgba(0,0,0,0.30);
    transform: scale(0); animation: cb-pop 0.36s cubic-bezier(.34,1.6,.64,1) forwards;
  }
  .cb-progress-label {
    font-size: 16px; color: #1a1a2e; font-weight: 600; margin-bottom: 6px;
    display: flex; justify-content: space-between;
  }
  .cb-progress-bar {
    height: 16px; background: #e0e8f0; border-radius: 12px; overflow: hidden;
    position: relative;
  }
  .cb-progress-fill {
    height: 100%; background: linear-gradient(90deg, #7adfff 0%, #56c4eb 100%);
    border-radius: 12px;
    transition: width 0.6s cubic-bezier(.34,1.4,.64,1);
  }

  /* Celebrate : confetti */
  .cb-confetti {
    position: absolute; pointer-events: none;
    font-size: 28px;
    animation: cb-confetti-fall var(--dur, 2.2s) cubic-bezier(.4,0,.7,1) forwards;
    will-change: transform, opacity;
  }
  @keyframes cb-confetti-fall {
    0%   { transform: translateY(-20vh) rotate(0deg);   opacity: 1; }
    100% { transform: translateY(110vh) rotate(720deg); opacity: 0; }
  }

  .cb-token {
    background: white;
    color: #1a1a2e;
    border-radius: 18px;
    padding: 12px 22px;
    font-family: 'Quicksand', 'Baloo 2', system-ui, sans-serif;
    font-weight: 700;
    font-size: 48px;
    min-width: 64px;
    text-align: center;
    box-shadow: 0 8px 26px rgba(0,0,0,0.35), 0 0 0 4px rgba(122,223,255,0.18);
    transform: scale(0) translateY(20px);
    animation: cb-pop 0.36s cubic-bezier(.34,1.6,.64,1) forwards;
    transition: background 0.4s ease, color 0.4s ease, box-shadow 0.4s ease, transform 0.3s ease;
  }
  .cb-token.op {
    background: linear-gradient(135deg, #7adfff 0%, #56c4eb 100%);
    color: white;
    font-size: 44px;
    padding: 10px 18px;
  }
  .cb-token.placeholder {
    background: #fff8e1;
    color: #c98a00;
    animation: cb-pulse 1.6s ease-in-out infinite, cb-pop 0.36s cubic-bezier(.34,1.6,.64,1) forwards;
  }
  .cb-token.revealed-correct {
    background: linear-gradient(135deg, #a8f5b0 0%, #6ed87d 100%);
    color: #14532d;
    box-shadow: 0 8px 26px rgba(0,0,0,0.35), 0 0 0 6px rgba(110,216,125,0.4);
    animation: cb-pop-correct 0.7s cubic-bezier(.34,1.6,.64,1) forwards;
  }
  .cb-token.revealed-wrong {
    /* Doux et non-agressif — pas de croix rouge. Halo ambré + petit shake horizontal. */
    background: linear-gradient(135deg, #ffe7b3 0%, #ffc472 100%);
    color: #7a4a00;
    box-shadow: 0 8px 26px rgba(0,0,0,0.35), 0 0 0 5px rgba(255,170,80,0.45);
    animation: cb-shake-soft 0.55s ease-in-out, cb-pop 0.36s cubic-bezier(.34,1.6,.64,1) forwards;
  }

  @keyframes cb-pop {
    0%   { transform: scale(0) translateY(20px); opacity: 0; }
    70%  { transform: scale(1.12) translateY(-4px); opacity: 1; }
    100% { transform: scale(1) translateY(0); opacity: 1; }
  }
  @keyframes cb-pop-correct {
    0%   { transform: scale(0.9); }
    40%  { transform: scale(1.3) rotate(2deg); }
    100% { transform: scale(1.08) rotate(0); }
  }
  @keyframes cb-shake-soft {
    0%, 100% { transform: translateX(0) scale(1.05); }
    25%      { transform: translateX(-6px) scale(1.05); }
    75%      { transform: translateX(6px) scale(1.05); }
  }
  @keyframes cb-pulse {
    0%, 100% { box-shadow: 0 8px 26px rgba(0,0,0,0.35), 0 0 0 4px rgba(255,170,80,0.25); }
    50%      { box-shadow: 0 8px 26px rgba(0,0,0,0.35), 0 0 0 10px rgba(255,170,80,0.05); }
  }

  .cb-leaving { animation: cb-fade-out 0.4s ease-in forwards; }
  @keyframes cb-fade-out {
    to { transform: scale(0.4) translateY(-20px); opacity: 0; }
  }
`;

const OPERATOR_TOKENS = new Set(['+', '-', '×', '*', '÷', '/', '=', '<', '>', '≤', '≥', '≠']);

class Chalkboard {
  constructor(container) {
    this._installStyles();
    this.root = document.createElement('div');
    this.root.className = 'chalkboard-root hidden';
    container.appendChild(this.root);
    // Sous-conteneurs : 1) bulle question (texte), 2) ligne tokens (math/vocab)
    this._questionEl = null;
    this._tokensRow = document.createElement('div');
    this._tokensRow.className = 'cb-tokens-row';
    this.root.appendChild(this._tokensRow);
    this._tokens = [];          // [{el, text, kind, isPlaceholder}]
    this._lastShowTs = 0;
    this._wireBus();
  }

  _installStyles() {
    if (document.getElementById(STYLE_TAG_ID)) return;
    const tag = document.createElement('style');
    tag.id = STYLE_TAG_ID;
    tag.textContent = STYLE_CSS;
    document.head.appendChild(tag);
  }

  _wireBus() {
    // Bus events optionnels (futur orchestration scènes/quiz)
    bus.on('chalkboard.question', (d) => this.question(d?.text));
    bus.on('chalkboard.show', (d) => this.show(d?.parts));
    bus.on('chalkboard.reveal', (d) => this.reveal(d?.value, d?.correct));
    bus.on('chalkboard.count', (d) => this.count(d?.n, d?.symbol));
    bus.on('chalkboard.compare', (d) => this.compare(d?.left, d?.right, d?.label_left, d?.label_right));
    bus.on('chalkboard.progress', (d) => this.progress(d?.current, d?.total, d?.label));
    bus.on('chalkboard.celebrate', () => this.celebrate());
    bus.on('chalkboard.clear', () => this.clear());

    // v0.5.6 — auto-clear "stale" : quand le LLM commence à réfléchir à un NOUVEAU
    // tour user, on programme l'effacement du chalkboard précédent dans 2.5s. Si le LLM
    // appelle chalkboard_show/question pendant son tour, le timer est annulé. Sinon,
    // l'écran reste propre au lieu de garder une question périmée (bug 14/05 — Qwen 7b
    // oublie d'appeler chalkboard_show quand il change d'équation au tour suivant).
    // 2.5s = laisse le temps au LLM de générer ses tool_calls (latence ~1-3s).
    bus.on('avatar.thinking.start', () => {
      if (this.root.classList.contains('hidden')) return;
      if (this._staleClearTimer) clearTimeout(this._staleClearTimer);
      this._staleClearTimer = setTimeout(() => {
        if (!this.root.classList.contains('hidden')) {
          this.clear();
        }
        this._staleClearTimer = null;
      }, 2500);
    });
    // Si un nouveau tool chalkboard arrive (via bus OU appel direct) → annule le timer.
    // Les méthodes show()/question()/count() etc. appelleront _cancelStaleClear() en interne.
  }

  _cancelStaleClear() {
    if (this._staleClearTimer) {
      clearTimeout(this._staleClearTimer);
      this._staleClearTimer = null;
    }
  }

  /**
   * Affiche une question en grosse bulle au-dessus (l'enfant lit la question sans
   * avoir besoin de se souvenir de la phrase prononcée). Limité ~80 chars idéalement.
   */
  question(text) {
    this._cancelStaleClear();
    text = (text == null ? '' : String(text)).trim();
    if (!text) { this._clearQuestion(true); return; }
    this._clearQuestion(true);
    const el = document.createElement('div');
    el.className = 'cb-question';
    el.textContent = text;
    // Insère AVANT la ligne tokens (bulle en haut)
    this.root.insertBefore(el, this._tokensRow);
    this._questionEl = el;
    this.root.classList.remove('hidden');
    this._lastShowTs = performance.now();
  }

  _clearQuestion(immediate = false) {
    if (!this._questionEl) return;
    const q = this._questionEl;
    this._questionEl = null;
    if (immediate) { q.remove(); return; }
    q.classList.add('cb-leaving');
    setTimeout(() => q.remove(), 420);
  }

  /**
   * Affiche une séquence de tokens. Format flexible :
   *   show([1, '+', 1, '=', '?'])
   *   show([{text: '1'}, {text: '+', kind: 'op'}, {text: '?', kind: 'placeholder'}])
   *   show("1 + 1 = ?")  → auto-split
   */
  show(parts) {
    this._cancelStaleClear();
    this.clear(true);  // immediate, pas d'anim leaving
    if (!parts) return;
    // Normalize → list of {text, kind}
    let list = parts;
    if (typeof parts === 'string') {
      list = parts.trim().split(/\s+/).filter(Boolean);
    }
    if (!Array.isArray(list)) {
      console.warn('[chalkboard] show() expected array or string, got', typeof parts);
      return;
    }
    list.forEach((item, i) => {
      let text, kind;
      if (typeof item === 'object' && item !== null) {
        text = String(item.text ?? item.value ?? '');
        kind = item.kind || null;
      } else {
        text = String(item);
        kind = null;
      }
      if (!text) return;
      // Auto-detect kind
      if (!kind) {
        if (text === '?') kind = 'placeholder';
        else if (OPERATOR_TOKENS.has(text)) kind = 'op';
      }
      const el = document.createElement('div');
      el.className = 'cb-token' + (kind ? ' ' + kind : '');
      el.style.animationDelay = (i * 0.09) + 's';
      el.textContent = text;
      this._tokensRow.appendChild(el);
      this._tokens.push({ el, text, kind, isPlaceholder: kind === 'placeholder' });
    });
    this.root.classList.remove('hidden');
    this._lastShowTs = performance.now();
  }

  /**
   * Remplace le dernier token "placeholder" (?) par la valeur, avec anim correct/incorrect.
   * Si aucun placeholder → append le token directement.
   */
  reveal(value, correct = true) {
    this._cancelStaleClear();
    const txt = String(value ?? '');
    // Trouve le dernier placeholder
    let target = null;
    for (let i = this._tokens.length - 1; i >= 0; i--) {
      if (this._tokens[i].isPlaceholder) { target = this._tokens[i]; break; }
    }
    if (target) {
      target.el.textContent = txt;
      target.el.classList.remove('placeholder');
      target.el.classList.add(correct ? 'revealed-correct' : 'revealed-wrong');
      target.isPlaceholder = false;
      target.text = txt;
    } else {
      // Pas de placeholder, append un nouveau token
      const el = document.createElement('div');
      el.className = 'cb-token ' + (correct ? 'revealed-correct' : 'revealed-wrong');
      el.textContent = txt;
      this._tokensRow.appendChild(el);
      this._tokens.push({ el, text: txt, kind: null, isPlaceholder: false });
    }
    // PAS d'auto-clear (author 15/05) : le tableau reste affiché jusqu'à la prochaine
    // question (qui appellera show() → clear auto via show.clear(true) au début).
    // L'enfant peut prendre le temps de regarder, recompter, comparer avec le reveal.
  }

  /**
   * Affiche un groupe de N objets visuels identiques.
   * Ex: count(3, '🍎') → 3 pommes en ligne. Utile pour matérialiser un calcul.
   */
  count(n, symbol = '⭐') {
    this._cancelStaleClear();
    const num = Math.max(0, Math.min(20, Math.floor(Number(n) || 0)));  // cap 20 pour ne pas saturer
    const grp = document.createElement('div');
    grp.className = 'cb-count-group';
    for (let i = 0; i < num; i++) {
      const it = document.createElement('span');
      it.className = 'cb-count-item';
      it.style.animationDelay = (i * 0.06) + 's';
      it.textContent = symbol;
      grp.appendChild(it);
    }
    this._tokensRow.appendChild(grp);
    this._tokens.push({ el: grp, text: `count:${num}`, kind: 'count', isPlaceholder: false });
    this.root.classList.remove('hidden');
    this._lastShowTs = performance.now();
  }

  /**
   * Affiche 2 colonnes côte à côte pour comparaison (ex: 2 planètes, 2 mots, 2 nombres).
   */
  compare(left, right, labelLeft = '', labelRight = '') {
    this._cancelStaleClear();
    this.clear(true);
    const row = document.createElement('div');
    row.className = 'cb-compare-row';
    const mk = (val, lbl, side) => {
      const col = document.createElement('div');
      col.className = 'cb-compare-col ' + side;
      if (lbl) {
        const l = document.createElement('div');
        l.className = 'cb-compare-label';
        l.textContent = lbl;
        col.appendChild(l);
      }
      const v = document.createElement('div');
      v.className = 'cb-compare-value';
      v.textContent = String(val ?? '');
      col.appendChild(v);
      return col;
    };
    row.appendChild(mk(left, labelLeft, 'left'));
    row.appendChild(mk(right, labelRight, 'right'));
    this._tokensRow.appendChild(row);
    this._tokens.push({ el: row, text: 'compare', kind: 'compare', isPlaceholder: false });
    this.root.classList.remove('hidden');
    this._lastShowTs = performance.now();
  }

  /**
   * Barre de progression d'exercice (ex: question 2/5).
   */
  progress(current, total, label = '') {
    this._cancelStaleClear();
    this.clear(true);
    const cur = Math.max(0, Number(current) || 0);
    const tot = Math.max(1, Number(total) || 1);
    const pct = Math.max(0, Math.min(100, (cur / tot) * 100));
    const wrap = document.createElement('div');
    wrap.className = 'cb-progress';
    wrap.innerHTML = `
      <div class="cb-progress-label">
        <span>${label || 'Progression'}</span>
        <span>${cur} / ${tot}</span>
      </div>
      <div class="cb-progress-bar"><div class="cb-progress-fill" style="width:0%"></div></div>
    `;
    this._tokensRow.appendChild(wrap);
    // Anim fill width
    requestAnimationFrame(() => {
      const fill = wrap.querySelector('.cb-progress-fill');
      if (fill) fill.style.width = pct + '%';
    });
    this._tokens.push({ el: wrap, text: 'progress', kind: 'progress', isPlaceholder: false });
    this.root.classList.remove('hidden');
    this._lastShowTs = performance.now();
  }

  /**
   * Confetti pour fin d'exercice réussi. Spawn 40 emojis aléatoires en cascade.
   */
  celebrate() {
    this._cancelStaleClear();
    const emojis = ['🎉', '⭐', '✨', '🌟', '💫', '🎊'];
    for (let i = 0; i < 40; i++) {
      const c = document.createElement('div');
      c.className = 'cb-confetti';
      c.textContent = emojis[Math.floor(Math.random() * emojis.length)];
      c.style.left = (Math.random() * 100) + 'vw';
      c.style.top = '0';
      c.style.setProperty('--dur', (1.5 + Math.random() * 1.5) + 's');
      c.style.animationDelay = (Math.random() * 0.6) + 's';
      document.body.appendChild(c);
      setTimeout(() => c.remove(), 3500);
    }
  }

  clear(immediate = false) {
    this._clearQuestion(immediate);
    if (!this._tokens.length) {
      this.root.classList.add('hidden');
      return;
    }
    if (immediate) {
      this._tokens.forEach(t => t.el.remove());
      this._tokens = [];
      this.root.classList.add('hidden');
      return;
    }
    this._tokens.forEach((t, i) => {
      t.el.classList.add('cb-leaving');
      t.el.style.animationDelay = (i * 0.04) + 's';
    });
    setTimeout(() => {
      this._tokens.forEach(t => t.el.remove());
      this._tokens = [];
      this.root.classList.add('hidden');
    }, 420 + this._tokens.length * 40);
  }
}

export function mountChalkboard(container) {
  const cb = new Chalkboard(container);
  if (typeof window !== 'undefined') window.__chalkboard = cb;
  return cb;
}
