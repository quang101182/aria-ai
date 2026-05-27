/**
 * AvatarCarousel — overlay plein écran qui présente les avatars en grand format,
 * sans jargon technique. UX validée par vote 3-LLM UNANIME (14/05) : tap sur
 * l'avatar 3D actuel → carrousel apparaît → tap sur un avatar pour switcher.
 *
 * Cible enfant 6-10 ans : pas de lecture nécessaire (visuel + prénom seulement),
 * tap = changer, swipe = naviguer (geste internalisé via TikTok / YouTube Kids).
 *
 * Permissions : respecte `change-avatar` via le helper Permissions. Si OFF :
 * - le tap sur 3D n'ouvre PAS le carrousel + message "demande à un adulte"
 * - le carrousel n'est pas accessible par UI publique
 */
import { bus } from './status_bus.js';
import * as Permissions from './permissions.js';

const STYLE_ID = '__avatar_carousel_styles';

const STYLE_CSS = `
  #avatar-carousel {
    position: fixed; inset: 0;
    z-index: 350; display: none;
    background: rgba(5, 5, 15, 0.82); backdrop-filter: blur(10px);
    align-items: center; justify-content: center;
    font-family: 'Baloo 2', 'Quicksand', system-ui, sans-serif;
  }
  #avatar-carousel.open { display: flex; }

  .ac-close {
    position: absolute; top: 20px; right: 20px;
    width: 56px; height: 56px; border-radius: 50%;
    background: rgba(255,255,255,0.12); color: #fff; border: 0;
    cursor: pointer; font-size: 28px; transition: all 0.2s;
    backdrop-filter: blur(6px);
  }
  .ac-close:hover { background: rgba(255,107,107,0.5); transform: scale(1.05); }

  .ac-title {
    position: absolute; top: 28px; left: 50%; transform: translateX(-50%);
    color: #fff; font-size: 28px; font-weight: 700;
    text-shadow: 0 2px 10px rgba(0,0,0,0.6);
    letter-spacing: 0.5px;
  }

  .ac-cards-wrap {
    display: flex; gap: 22px; align-items: center; justify-content: center;
    max-width: 96vw; padding: 24px; overflow-x: auto;
    scroll-snap-type: x mandatory;
    scrollbar-width: none;
  }
  .ac-cards-wrap::-webkit-scrollbar { display: none; }

  .ac-card {
    flex: 0 0 240px; height: 320px;
    border-radius: 28px; cursor: pointer;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    gap: 14px; padding: 24px 12px;
    border: 4px solid transparent;
    box-shadow: 0 18px 50px rgba(0,0,0,0.45);
    transform: scale(1); transition: transform 0.25s, border-color 0.2s, box-shadow 0.25s;
    scroll-snap-align: center;
    position: relative; overflow: hidden;
  }
  .ac-card.active {
    border-color: #ffd84a;
    box-shadow: 0 0 0 6px rgba(255,216,74,0.25), 0 22px 60px rgba(0,0,0,0.55);
  }
  .ac-card:hover { transform: scale(1.04); }
  .ac-card:active { transform: scale(0.98); }

  /* Couleurs par avatar — palette joyeuse jeune public */
  .ac-card[data-key="brunette"]  { background: linear-gradient(160deg, #ff8bd0 0%, #d264a8 100%); }
  .ac-card[data-key="avaturn"]   { background: linear-gradient(160deg, #ffc36b 0%, #ff7eb3 100%); }
  .ac-card[data-key="mpfb"]      { background: linear-gradient(160deg, #79c8ff 0%, #5273ff 100%); }
  .ac-card[data-key="avatarsdk"] { background: linear-gradient(160deg, #93f0c4 0%, #2db585 100%); }
  .ac-card[data-key="vroid"]     { background: linear-gradient(160deg, #c8aaff 0%, #8062e6 100%); }

  .ac-emoji {
    font-size: 110px; line-height: 1; filter: drop-shadow(0 4px 10px rgba(0,0,0,0.25));
  }
  .ac-name {
    font-size: 32px; font-weight: 800; color: #fff;
    text-shadow: 0 2px 6px rgba(0,0,0,0.35); letter-spacing: 0.5px;
  }
  .ac-active-badge {
    position: absolute; top: 14px; right: 14px;
    background: #ffd84a; color: #3d2c00;
    width: 36px; height: 36px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 18px; font-weight: 800;
    box-shadow: 0 4px 10px rgba(0,0,0,0.3);
  }

  /* Mode kid : signal visuel sur l'avatar pour indiquer "tap moi" */
  body.ui-kid #avatar { cursor: pointer; }
  body.ui-kid #avatar::after {
    content: ''; pointer-events: none;
  }
`;

const AVATAR_EMOJI = {
  brunette:   '👩‍🦱',
  avaturn:    '👱‍♀️',
  mpfb:       '👱‍♀️',  // v0.7.10 — femme queue-de-cheval (correction nommage 14/05)
  avatarsdk:  '🧔',
  vroid:      '👧',
};

class AvatarCarousel {
  constructor({ getAvatars, getCurrent, onSelect } = {}) {
    this.getAvatars = getAvatars || (() => []);
    this.getCurrent = getCurrent || (() => null);
    this.onSelect = onSelect || (() => {});
    this._installStyles();
    this._build();
    this._wire();
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const t = document.createElement('style');
    t.id = STYLE_ID;
    t.textContent = STYLE_CSS;
    document.head.appendChild(t);
  }

  _build() {
    this.root = document.createElement('div');
    this.root.id = 'avatar-carousel';
    this.root.innerHTML = `
      <button class="ac-close" id="ac-close" aria-label="Fermer">✕</button>
      <div class="ac-title">Choisis ton ami !</div>
      <div class="ac-cards-wrap" id="ac-cards"></div>
    `;
    document.body.appendChild(this.root);
  }

  _wire() {
    this.root.querySelector('#ac-close').addEventListener('click', () => this.close());
    this.root.addEventListener('click', (e) => {
      if (e.target === this.root) this.close();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.isOpen()) this.close();
    });
    bus.on('avatar.switched', () => { if (this.isOpen()) this._renderCards(); });
  }

  _renderCards() {
    const wrap = this.root.querySelector('#ac-cards');
    wrap.innerHTML = '';
    const cur = this.getCurrent();
    const avs = this.getAvatars().filter(a => a.key !== 'vroid'); // vroid désactivé
    avs.forEach(a => {
      const isActive = (cur === a.key);
      const card = document.createElement('div');
      card.className = 'ac-card' + (isActive ? ' active' : '');
      card.dataset.key = a.key;
      const emoji = AVATAR_EMOJI[a.key] || (a.gender === 'F' ? '👩' : '🧑');
      const name = a.defaultName || a.key;
      card.innerHTML = `
        <div class="ac-emoji">${emoji}</div>
        <div class="ac-name">${name}</div>
        ${isActive ? '<div class="ac-active-badge" aria-label="actif">★</div>' : ''}
      `;
      card.addEventListener('click', () => {
        // Permission guard centralisé
        if (!Permissions.can('change-avatar')) {
          Permissions.showDeniedMessage();
          return;
        }
        this.onSelect(a.key);
        // v0.6.3 — émerveillement léger à chaque changement d'avatar (l'enfant a un nouvel ami)
        bus.emit('avatar.amazed', { duration: 1300 });
        // Petit feedback visuel : pulse l'élément choisi, puis close
        card.style.transform = 'scale(1.12)';
        setTimeout(() => this.close(), 280);
      });
      wrap.appendChild(card);
    });
  }

  open() {
    // Permission check à l'ouverture : si OFF, on ne montre pas
    if (!Permissions.can('change-avatar')) {
      Permissions.showDeniedMessage();
      return;
    }
    this._renderCards();
    this.root.classList.add('open');
  }
  close() { this.root.classList.remove('open'); }
  toggle() { this.isOpen() ? this.close() : this.open(); }
  isOpen() { return this.root.classList.contains('open'); }
}

export function mountAvatarCarousel(opts) {
  const c = new AvatarCarousel(opts);
  if (typeof window !== 'undefined') window.__avatarCarousel = c;
  return c;
}
