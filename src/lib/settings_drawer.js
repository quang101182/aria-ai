/**
 * SettingsDrawer — drawer config slide-in droite.
 *
 * Inspiré du pattern Jarvis `#log-panel` mais polyvalent : onglets multiples
 * (Logs / Persona / Scènes / Avatar + Mode UI).
 *
 * Toggle via :
 *   - Bouton ⚙ permanent top-right
 *   - Raccourci clavier `S` ou `,`
 *   - URL `?settings=1` au boot
 *
 * Le drawer est INVISIBLE en mode kid (interface épurée jeune public).
 * Seul le bouton ⚙ reste accessible discrètement (parent peut accéder à la config).
 */

import { bus } from './status_bus.js';
import { t as i18nT, i18n as i18nInst } from './i18n.js';
import * as Permissions from './permissions.js';
import * as ParentLock from './parent_lock.js';
import * as CloudKeys from './cloud_keys.js';

// v0.7.11 — Helper i18n local. Si la clé n'existe pas dans le bundle, fallback FR (français = master).
// applyI18n parcourt tous les éléments [data-i18n] dans le scope et applique t(key) à leur textContent.
// Pour les attributs (placeholder, title), utiliser data-i18n-placeholder / data-i18n-title.
function applyI18n(rootEl) {
  if (!rootEl) return;
  rootEl.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.dataset.i18n;
    if (key) el.textContent = i18nT(key);
  });
  rootEl.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const key = el.dataset.i18nPlaceholder;
    if (key) el.placeholder = i18nT(key);
  });
  rootEl.querySelectorAll('[data-i18n-title]').forEach(el => {
    const key = el.dataset.i18nTitle;
    if (key) el.title = i18nT(key);
  });
  rootEl.querySelectorAll('[data-i18n-html]').forEach(el => {
    const key = el.dataset.i18nHtml;
    if (key) el.innerHTML = i18nT(key);
  });
}

const STYLE_ID = '__settings_drawer_styles';

const STYLE_CSS = `
  /* Bouton ⚙ permanent (top-right, discret) */
  #settings-toggle {
    position: absolute; top: 14px; right: 14px; z-index: 300;
    width: 36px; height: 36px; border-radius: 50%;
    background: rgba(10,10,20,0.5); color: rgba(255,255,255,0.55);
    border: 1px solid rgba(255,255,255,0.15);
    cursor: pointer; backdrop-filter: blur(4px);
    display: flex; align-items: center; justify-content: center;
    font-size: 18px; transition: all 0.2s;
  }
  #settings-toggle:hover { background: rgba(29,53,87,0.85); color: #7adfff; border-color: #7adfff; transform: rotate(45deg); }

  /* Drawer slide-in droite */
  #settings-drawer {
    position: absolute; top: 0; right: 0; bottom: 0;
    width: min(420px, 92vw); max-width: 92vw;
    background: rgba(10,10,20,0.96);
    backdrop-filter: blur(12px);
    border-left: 1px solid rgba(122,223,255,0.25);
    z-index: 250;
    transform: translateX(100%);
    transition: transform 0.32s cubic-bezier(.16,.84,.44,1);
    display: flex; flex-direction: column;
    color: #e0e0e0; font-family: system-ui, sans-serif;
  }
  #settings-drawer.open { transform: translateX(0); }

  .sd-header {
    padding: 14px 18px; border-bottom: 1px solid rgba(255,255,255,0.08);
    display: flex; align-items: center; justify-content: space-between;
  }
  .sd-title { font-size: 14px; color: #7adfff; letter-spacing: 1px; text-transform: uppercase; font-weight: 600; }
  .sd-close { background: none; border: 0; color: rgba(255,255,255,0.6); font-size: 22px; cursor: pointer; line-height: 1; padding: 0 4px; }
  .sd-close:hover { color: #7adfff; }

  .sd-tabs { display: flex; gap: 2px; padding: 8px 12px 0; border-bottom: 1px solid rgba(255,255,255,0.06); }
  .sd-tab {
    background: transparent; color: #888; border: 0;
    padding: 8px 12px; cursor: pointer; font-size: 12px;
    border-bottom: 2px solid transparent;
    transition: all 0.15s;
  }
  .sd-tab:hover { color: #ccc; }
  .sd-tab.active { color: #7adfff; border-bottom-color: #7adfff; }

  /* v0.5.8 — Permissions parent (onglet 👨‍👩 Parent) */
  .sd-perm-row {
    display: flex; flex-direction: column; gap: 2px;
    padding: 8px 0; border-bottom: 1px solid rgba(255,255,255,0.05);
  }
  .sd-perm-row:last-child { border-bottom: 0; }
  .sd-perm-row label {
    display: flex; align-items: center; gap: 8px;
    font-size: 13px; color: #ddd; cursor: pointer;
  }
  .sd-perm-row input[type=checkbox] { width: 16px; height: 16px; cursor: pointer; accent-color: #7adfff; }
  .sd-perm-hint { font-size: 10px; color: #888; margin-left: 24px; }

  /* v0.5.10 — Profils enfants (liste CRUD dans onglet Parent) */
  .sd-profile-item {
    display: flex; align-items: center; gap: 8px;
    padding: 8px 10px; border-radius: 8px; background: rgba(255,255,255,0.04);
    margin-bottom: 6px; border: 1px solid rgba(255,255,255,0.06);
  }
  .sd-profile-item.active { border-color: rgba(122,223,255,0.45); background: rgba(122,223,255,0.10); }
  .sd-profile-icon {
    width: 30px; height: 30px; border-radius: 50%;
    background: rgba(122,223,255,0.3); color: #0a0a14;
    display: flex; align-items: center; justify-content: center;
    font-weight: 700; font-size: 12px;
  }
  .sd-profile-name { flex: 1; color: #ddd; font-size: 13px; font-weight: 600; }
  .sd-profile-badge { font-size: 10px; color: #7adfff; margin-right: 4px; }
  .sd-profile-actions { display: flex; gap: 4px; }
  .sd-profile-actions button {
    background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.1);
    color: #aaa; padding: 4px 8px; border-radius: 6px; cursor: pointer;
    font-size: 11px; transition: all 0.15s;
  }
  .sd-profile-actions button:hover { background: rgba(122,223,255,0.15); color: #7adfff; border-color: #7adfff; }
  .sd-profile-actions button.danger:hover { background: rgba(255,107,107,0.2); color: #ff6b6b; border-color: #ff6b6b; }

  .sd-body { flex: 1; overflow-y: auto; padding: 14px 18px; }
  .sd-tab-panel { display: none; }
  .sd-tab-panel.active { display: block; }

  /* Logs tab */
  .sd-log-controls { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; align-items: center; }
  .sd-log-filter {
    background: rgba(255,255,255,0.05); color: #aaa; border: 1px solid rgba(255,255,255,0.1);
    padding: 3px 9px; border-radius: 999px; font-size: 11px; cursor: pointer;
  }
  .sd-log-filter:hover { background: rgba(122,223,255,0.15); color: #7adfff; }
  .sd-log-filter.active { background: #1d3557; color: #7adfff; border-color: #7adfff; }
  .sd-log-meta { font-size: 10px; color: #666; margin-left: auto; }
  .sd-log-action { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.1); color: #aaa; padding: 4px 10px; border-radius: 6px; cursor: pointer; font-size: 11px; }
  .sd-log-action:hover { background: #2d4f7a; color: #fff; }

  .sd-log-box {
    background: rgba(0,0,0,0.5); border-radius: 6px; padding: 8px 10px;
    font-family: ui-monospace, monospace; font-size: 10px;
    max-height: calc(100vh - 240px); overflow-y: auto;
  }
  .sd-log-entry { margin: 1px 0; line-height: 1.4; word-break: break-word; }
  .sd-log-info { color: #aaa; } .sd-log-ok { color: #5cb85c; } .sd-log-err { color: #ff6b6b; } .sd-log-warn { color: #f5d76e; }

  /* Section titles */
  .sd-section { margin-bottom: 16px; }
  .sd-section-title { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #888; margin: 0 0 8px; }
  .sd-row { display: flex; align-items: center; gap: 10px; padding: 6px 0; }
  .sd-row label { flex: 1; font-size: 13px; color: #ccc; }

  /* Mode toggle UI */
  .sd-mode-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .sd-mode-card {
    background: rgba(255,255,255,0.04); border: 2px solid transparent;
    border-radius: 8px; padding: 10px; cursor: pointer; text-align: center;
    transition: all 0.15s;
  }
  .sd-mode-card:hover { background: rgba(255,255,255,0.08); }
  .sd-mode-card.active { border-color: #7adfff; background: rgba(29,53,87,0.6); }
  .sd-mode-card .sd-mode-name { font-weight: 600; font-size: 13px; margin-bottom: 4px; }
  .sd-mode-card .sd-mode-desc { font-size: 11px; color: #888; }

  /* Mode kid : masque drawer mais garde le bouton ⚙ accessible */
  body.ui-kid #hud, body.ui-kid #persona-panel,
  body.ui-kid #scene-panel, body.ui-kid #say-panel,
  body.ui-kid #log { display: none !important; }
  body.ui-kid #settings-toggle { opacity: 0.18; }
  body.ui-kid #settings-toggle:hover { opacity: 1; }
`;

const UI_MODES = [
  { key: 'dev',    name: '🛠 Dev',    desc: 'Tous les panels visibles, debug complet' },
  { key: 'kid',    name: '👶 Kid',    desc: 'Interface épurée, juste avatar (config via ⚙)' },
];

// v0.7.9 — modes accessibilité (additifs, peuvent être combinés avec dev/kid)
const A11Y_MODES = [
  { key: 'dyslexia', name: '🔤 Dyslexie', desc: "Police OpenDyslexic, espacement large, fond pastel" },
  { key: 'tsa',      name: '🧩 TSA',       desc: "Interface ultra-épurée, pictogrammes, transitions douces" },
  { key: 'normal',   name: '✨ Normal',    desc: "Affichage standard" },
];

const STORAGE_MODE_KEY = 'projeteduc.uiMode';

// v0.8.2 — Mode dev VERROUILLÉ par défaut. Activable UNIQUEMENT via URL `?devmode=1`
// (author peut créer un raccourci "ProjetEduc-Dev" séparé qui ajoute ce flag).
// Sans le flag : (a) boot toujours en mode kid forcé, (b) card "Mode dev" du drawer cachée.
// Évite qu'un parent / enfant curieux découvre le mode dev par tâtonnement.
function isDevModeAllowed() {
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.get('devmode') === '1') {
      // Persiste l'autorisation dev pour la session courante (sessionStorage)
      try { sessionStorage.setItem('projeteduc.devmode_allowed', '1'); } catch (_) {}
      return true;
    }
    return sessionStorage.getItem('projeteduc.devmode_allowed') === '1';
  } catch (_) { return false; }
}

class SettingsDrawer {
  constructor() {
    this._installStyles();
    this._build();
    this._wireEvents();
    this._applyStoredMode();
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const t = document.createElement('style');
    t.id = STYLE_ID;
    t.textContent = STYLE_CSS;
    document.head.appendChild(t);
  }

  _build() {
    // Bouton ⚙
    this.toggleBtn = document.createElement('button');
    this.toggleBtn.id = 'settings-toggle';
    this.toggleBtn.title = 'Settings (S)';
    this.toggleBtn.textContent = '⚙';
    document.body.appendChild(this.toggleBtn);

    // Drawer
    this.drawer = document.createElement('div');
    this.drawer.id = 'settings-drawer';
    this.drawer.innerHTML = `
      <div class="sd-header">
        <div class="sd-title" data-i18n="ui.drawer.title">⚙ Réglages</div>
        <button class="sd-close" id="sd-close" data-i18n-title="ui.drawer.close" title="Fermer">×</button>
      </div>
      <div class="sd-tabs" id="sd-tabs">
        <button class="sd-tab active" data-tab="general" data-i18n="ui.drawer.tab_general">⚙ Général</button>
        <button class="sd-tab" data-tab="voice" data-i18n="ui.drawer.tab_voice">🎤 Voix</button>
        <button class="sd-tab" data-tab="parent" data-i18n="ui.drawer.tab_parent">👨‍👩 Parent</button>
        <button class="sd-tab" data-tab="logs" data-i18n="ui.drawer.tab_logs">📋 Logs</button>
        <button class="sd-tab" data-tab="about" data-i18n="ui.drawer.tab_about">ℹ À propos</button>
      </div>
      <div class="sd-body">
        <div class="sd-tab-panel active" data-panel="general">
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_mode">Mode interface</h3>
            <div class="sd-mode-grid" id="sd-mode-grid"></div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_lang">🌐 Langue / Language</h3>
            <p style="font-size: 11px; color: #888; margin: 0 0 8px;" data-i18n="ui.drawer.section_lang_hint">
              Change l'interface, les phrases de l'avatar et la voix. Persisté localement.
            </p>
            <div class="sd-mode-grid" id="sd-lang-grid"></div>
            <p style="font-size: 10px; color: #666; margin: 8px 0 0;" data-i18n="ui.drawer.section_lang_more">
              D'autres langues à venir.
            </p>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_a11y">♿ Accessibilité</h3>
            <p style="font-size: 11px; color: #888; margin: 0 0 8px;" data-i18n="ui.drawer.section_a11y_hint">Adapte l'affichage à des besoins spécifiques.</p>
            <div class="sd-mode-grid" id="sd-a11y-grid"></div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_mic">🎤 Micro (push-to-talk)</h3>
            <div class="sd-mode-grid" id="sd-mic-mode-grid"></div>
            <div class="sd-row" style="margin-top: 8px;">
              <label data-i18n="ui.drawer.mic_key_label">Touche raccourci</label>
              <button class="sd-log-action" id="sd-mic-key-btn" data-i18n="ui.drawer.mic_key_default">Espace</button>
              <span style="font-size: 10px; color: #666;" data-i18n="ui.drawer.mic_key_hint">Clique puis appuie</span>
            </div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_links">Liens rapides</h3>
            <div class="sd-row">
              <button class="sd-log-action" id="sd-reset-pip" data-i18n="ui.drawer.btn_reset_pip">Reset position PiP</button>
              <button class="sd-log-action" id="sd-clear-storage" data-i18n="ui.drawer.btn_clear_storage">Effacer le stockage local</button>
            </div>
          </div>
        </div>
        <div class="sd-tab-panel" data-panel="voice">
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_voice_speed">🎤 Vitesse de la voix</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 12px;" data-i18n="ui.drawer.voice_speed_hint">
              Réglage par avatar et par profil enfant.
            </p>
            <div class="sd-row" style="margin-bottom: 6px;">
              <label style="font-size: 12px; color: #aaa;" data-i18n="ui.drawer.active_profile">Profil actif</label>
              <span id="sd-voice-profile" style="font-size: 12px; color: #7adfff; font-weight: 600;">—</span>
            </div>
            <div class="sd-row" style="margin-bottom: 14px;">
              <label style="font-size: 12px; color: #aaa;" data-i18n="ui.drawer.current_avatar">Avatar courant</label>
              <span id="sd-voice-avatar" style="font-size: 12px; color: #7adfff; font-weight: 600;">—</span>
            </div>
            <div class="sd-row" style="flex-wrap: wrap; gap: 10px;">
              <label style="font-size: 12px; color: #ccc; min-width: 70px;">🐢 → 🐇</label>
              <input id="sd-speed-slider" type="range" min="60" max="160" step="5" value="100"
                     style="flex: 1; min-width: 180px;">
              <span id="sd-speed-val" style="font-size: 13px; color: #7adfff; font-weight: 600; min-width: 50px; text-align: right;">1.00×</span>
            </div>
            <div class="sd-row" style="margin-top: 6px; font-size: 10px; color: #666;">
              <span>0.60×</span>
              <span style="margin-left: auto;">1.60×</span>
            </div>
            <button class="sd-log-action" id="sd-speed-reset"
                    style="margin-top: 14px;" data-i18n="ui.drawer.btn_reset_speed">↺ Remettre à 1.00× pour cet avatar</button>
          </div>
        </div>
        <div class="sd-tab-panel" data-panel="parent">
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_profiles">👤 Profils enfants</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.profiles_hint">
              Crée, renomme ou supprime un profil.
            </p>
            <div id="sd-profile-list" style="margin-bottom: 10px;"></div>
            <button class="sd-log-action" id="sd-profile-create"
                    style="background: rgba(122,223,255,0.15); color: #7adfff; border-color: rgba(122,223,255,0.4);"
                    data-i18n="ui.drawer.btn_create_profile">
              ➕ Créer un nouveau profil
            </button>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_permissions">🔐 Permissions enfant</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 12px;" data-i18n="ui.drawer.permissions_hint">
              Définis ce que l'enfant peut faire seul.
            </p>
            <div class="sd-perm-row">
              <label>
                <input type="checkbox" id="sd-perm-switch-profile" checked>
                <span data-i18n="ui.drawer.perm_change_profile">L'enfant peut changer de profil</span>
              </label>
              <span class="sd-perm-hint" data-i18n="ui.drawer.msg_share_device">Pratique si plusieurs enfants partagent l'appareil</span>
            </div>
            <div class="sd-perm-row">
              <label>
                <input type="checkbox" id="sd-perm-create-profile">
                <span data-i18n="ui.drawer.perm_create_profile">L'enfant peut créer un nouveau profil</span>
              </label>
              <span class="sd-perm-hint" data-i18n="ui.drawer.cloud_warn_trust">⚠ Active seulement si tu fais confiance</span>
            </div>
            <div class="sd-perm-row">
              <label>
                <input type="checkbox" id="sd-perm-delete-profile">
                <span data-i18n="ui.drawer.perm_delete_profile">L'enfant peut supprimer un profil</span>
              </label>
              <span class="sd-perm-hint" data-i18n="ui.drawer.forget_warn">⚠ Désactivé par défaut (risque de perte de données)</span>
            </div>
            <div class="sd-perm-row">
              <label>
                <input type="checkbox" id="sd-perm-change-avatar" checked>
                <span data-i18n="ui.drawer.perm_change_avatar">L'enfant peut changer d'avatar</span>
              </label>
              <span class="sd-perm-hint" data-i18n="ui.shortcuts.kid_quick">Choisir Aria, Mia, Léa, Theo</span>
            </div>
            <div class="sd-perm-row">
              <label>
                <input type="checkbox" id="sd-perm-adjust-volume" checked>
                <span data-i18n="ui.drawer.perm_adjust_volume">L'enfant peut régler le volume</span>
              </label>
              <span class="sd-perm-hint" data-i18n="ui.drawer.perm_volume_hint">Le mini-bouton 🔊 reste visible mode kid</span>
            </div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_dob">📅 Profil enfant actif — date de naissance & âge mental</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 12px;" data-i18n="ui.drawer.dob_placeholder">
              (saisis une date pour activer l'adaptation âge)
            </p>
            <div class="sd-row" style="margin-bottom: 10px;">
              <label style="font-size: 12px; color: #aaa; min-width: 100px;">Date de naissance</label>
              <input id="sd-profile-dob" type="date" style="flex: 1; background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 13px;">
            </div>
            <div class="sd-row" style="margin-bottom: 10px;">
              <label style="font-size: 12px; color: #aaa; min-width: 100px;">Âge réel</label>
              <span id="sd-profile-age-real" style="font-size: 13px; color: #7adfff; font-weight: 600;">—</span>
            </div>
            <div class="sd-row" style="margin-bottom: 6px;">
              <label style="font-size: 12px; color: #aaa; min-width: 100px;">Âge mental (override)</label>
              <span id="sd-profile-mental-val" style="font-size: 13px; color: #7adfff; font-weight: 600; min-width: 60px; text-align: right;">— ans</span>
            </div>
            <div class="sd-row" style="gap: 10px;">
              <input id="sd-profile-mental-slider" type="range" min="2" max="18" step="1" value="9" style="flex: 1;">
              <button class="sd-log-action" id="sd-profile-mental-clear" style="font-size: 10px; padding: 4px 8px;">↺ Auto</button>
            </div>
            <p id="sd-profile-band" style="font-size: 11px; color: #888; margin: 8px 0 0;"></p>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_pref_avatar">🎭 Avatar préféré du profil actif</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.pref_avatar_hint">
              Quand cet enfant ouvre l'app, cet avatar est chargé automatiquement.
            </p>
            <div id="sd-pref-avatar-grid" class="sd-mode-grid"
                 style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;"></div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_volume">🔊 Volume défaut du profil actif</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.volume_hint">
              Volume auto-appliqué.
            </p>
            <div class="sd-row" style="gap: 10px;">
              <input id="sd-volume-default-slider" type="range" min="0" max="200" step="5" value="100"
                     style="flex: 1; min-width: 180px;">
              <span id="sd-volume-default-val" style="font-size: 13px; color: #7adfff; font-weight: 600; min-width: 50px; text-align: right;">100%</span>
            </div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_skills">🎓 Progression par matière (skill tree)</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.skills_hint">
              Chaque matière a une carte des savoirs.
            </p>
            <div id="sd-mastery-content" style="font-size: 12px; color: #ccc;">
              <em style="color: #888;">Sélectionne un profil pour voir la progression.</em>
            </div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_activity">📊 Activité de l'enfant (30 derniers jours)</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.data_local_note">
              Données locales par profil.
            </p>
            <div id="sd-stats-content" style="font-size: 12px; color: #ccc;">
              <em style="color: #888;" data-i18n="ui.drawer.select_profile_for_stats">Sélectionne un profil pour voir les stats.</em>
            </div>
            <button class="sd-log-action" id="sd-stats-refresh"
                    style="margin-top: 10px; font-size: 11px;">🔄</button>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_time_limit">⏱ Limite temps d'écran (profil actif)</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.time_limit_hint">
              Durée max par session.
            </p>
            <div class="sd-mode-grid" id="sd-screentime-grid" style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;">
              <button class="sd-mode-card" data-time="0">∞ Illimité</button>
              <button class="sd-mode-card" data-time="15">15 min</button>
              <button class="sd-mode-card" data-time="30">30 min</button>
              <button class="sd-mode-card" data-time="45">45 min</button>
              <button class="sd-mode-card" data-time="60">60 min</button>
              <button class="sd-mode-card" data-time="90">90 min</button>
            </div>
            <p id="sd-screentime-remain" style="font-size: 11px; color: #7adfff; margin: 8px 0 0;"></p>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_cloud">🔑 LLM cloud opt-in (clé API)</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n-html="ui.drawer.parent_pwd_set_hint">
              Activer Claude avec votre clé API.
            </p>
            <div class="sd-row" style="gap: 6px; margin-bottom: 6px;">
              <select id="sd-cloud-provider"
                      style="background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
                <option value="">— Local (Qwen) gratuit —</option>
                <option value="anthropic">🤖 Anthropic Claude</option>
                <option value="openai">⚙ OpenAI GPT</option>
                <option value="mistral">🇫🇷 Mistral AI</option>
              </select>
            </div>
            <div class="sd-row" style="gap: 6px; margin-bottom: 6px;">
              <input id="sd-cloud-key" type="password" placeholder="sk-ant-... ou sk-..."
                     style="flex: 1; background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
              <button class="sd-log-action" id="sd-cloud-test" data-i18n="ui.drawer.btn_test_key">🔍 Tester</button>
              <button class="sd-log-action" id="sd-cloud-save" data-i18n="ui.drawer.btn_save_key">Enregistrer</button>
            </div>
            <p id="sd-cloud-hint" style="font-size: 10px; color: #888; margin: 0 0 6px;">
              📍 <a href="https://console.anthropic.com/settings/keys" target="_blank" style="color:#7adfff;">Obtenir une clé Anthropic</a> ·
              <a href="https://platform.openai.com/api-keys" target="_blank" style="color:#7adfff;">Obtenir une clé OpenAI</a> ·
              <a href="https://www.anthropic.com/pricing" target="_blank" style="color:#7adfff;">Pricing Anthropic</a>
            </p>
            <div id="sd-cloud-status" style="font-size: 11px; color: #aaa; margin-bottom: 8px; padding:8px; background:rgba(255,255,255,0.04); border-radius:6px;">…</div>
            <div class="sd-row" style="gap:6px;margin-bottom:8px;">
              <button class="sd-log-action" id="sd-cloud-activate" style="display:none;background:linear-gradient(135deg,#7adfff,#5cb85c);color:#003;font-weight:700;" data-i18n="ui.drawer.btn_activate_cloud">🔓 Activer cloud (session)</button>
              <button class="sd-log-action" id="sd-cloud-clear" style="font-size: 10px;" data-i18n="ui.drawer.btn_remove_cloud_key">🗑 Retirer la clé cloud</button>
            </div>
            <div id="sd-cloud-feedback" style="font-size: 11px; margin-top: 6px; min-height: 14px;"></div>

            <!-- Pastille coût -->
            <div style="margin-top: 14px; padding: 10px; background: rgba(255,255,255,0.04); border-radius: 8px;">
              <div style="font-size: 11px; color: #888; margin-bottom: 4px;" data-i18n="ui.drawer.cloud_cost_label">Coût cumulé (profil actif)</div>
              <div style="display: flex; align-items: center; gap: 10px;">
                <span id="sd-cloud-cost-pill"
                      style="width:14px;height:14px;border-radius:50%;background:#5cb85c;display:inline-block;"></span>
                <span id="sd-cloud-cost-amount" style="font-size: 18px; font-weight: 700; color: #7adfff;">$0.00</span>
                <span id="sd-cloud-cost-calls" style="font-size: 11px; color: #888; margin-left: auto;">0 appels</span>
              </div>
              <div id="sd-cloud-cost-today" style="font-size: 10px; color: #666; margin-top: 4px;"></div>
            </div>

            <!-- v0.7.6 — Budget limite -->
            <div style="margin-top: 14px;">
              <h4 style="font-size: 12px; color: #7adfff; margin: 0 0 8px;">💰 Limite budget</h4>
              <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px;">
                <button class="sd-mode-card" data-budget-preset="discovery">🌱 Découverte<br><span style="font-size:10px;opacity:.7;">$1 / mois</span></button>
                <button class="sd-mode-card" data-budget-preset="regular">🌿 Régulier<br><span style="font-size:10px;opacity:.7;">$5 / mois</span></button>
                <button class="sd-mode-card" data-budget-preset="comfort">🌳 Confort<br><span style="font-size:10px;opacity:.7;">$15 / mois</span></button>
                <button class="sd-mode-card" data-budget-preset="unlimited">∞ Illimité<br><span style="font-size:10px;opacity:.7;">À tes risques</span></button>
              </div>
              <div class="sd-row" style="gap: 6px; margin-bottom: 6px;">
                <input id="sd-budget-amount" type="number" min="0" step="0.5" placeholder="ou montant custom $"
                       style="flex: 1; background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
                <select id="sd-budget-period" style="background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
                  <option value="month">/ mois</option>
                  <option value="week">/ semaine</option>
                  <option value="day">/ jour</option>
                  <option value="one_shot">total (one-shot)</option>
                </select>
                <button class="sd-log-action" id="sd-budget-apply">OK</button>
              </div>
              <p style="font-size: 11px; color: #888; margin: 0 0 4px;">Si limite atteinte :</p>
              <div style="display: flex; gap: 8px; font-size: 11px;">
                <label style="cursor:pointer;"><input type="radio" name="sd-budget-exc" value="fallback_local" checked> 🌿 Mode local (gratuit)</label>
                <label style="cursor:pointer;"><input type="radio" name="sd-budget-exc" value="block_cloud"> ✋ Demande adulte</label>
              </div>
              <div id="sd-budget-status" style="font-size: 11px; color: #aaa; margin-top: 8px;">Sans limite (illimité)</div>
              <!-- v0.8.23 — Bouton reset budget (utile si month épuisé et user veut tester) -->
              <button class="sd-log-action" id="sd-budget-reset"
                      style="margin-top: 8px; width: 100%; font-size: 11px; background: rgba(255,107,107,0.12); color: #ff8888; border-color: rgba(255,107,107,0.35);">
                ↻ Réinitialiser le budget (efface l'historique cloud)
              </button>
            </div>

            <!-- v0.7.6 — Section "Pourquoi Claude ?" -->
            <div style="margin-top: 18px; padding: 12px; background: linear-gradient(135deg,rgba(122,223,255,0.08),rgba(255,255,255,0.02));border-radius: 10px;">
              <h4 style="font-size: 12px; color: #7adfff; margin: 0 0 8px;" data-i18n="ui.drawer.cloud_why_title">💎 Pourquoi activer Claude ?</h4>
              <ul style="margin: 0; padding-left: 18px; font-size: 11px; color: #ccc; line-height: 1.6;">
                <li data-i18n="ui.drawer.cloud_why_b4">Vocabulaire plus riche et adapté à l'âge réel</li>
                <li data-i18n="ui.drawer.cloud_why_b4">Explications plus complètes et nuancées</li>
                <li data-i18n="ui.drawer.cloud_why_b1">Meilleure adhésion au canevas pédagogique 5 étapes</li>
                <li data-i18n="ui.drawer.cloud_why_b2">Moins de fuites techniques dans les réponses</li>
                <li data-i18n="ui.drawer.cloud_why_b3">Multi-langues plus stable (anglais, espagnol)</li>
              </ul>
              <p style="font-size: 10px; color: #888; margin: 8px 0 8px;"><strong>Coût indicatif</strong> : conversation 5 tours ≈ $0.005 · 1000 prompts ≈ $1.20</p>
              <details style="font-size: 10px; color: #aaa; margin-bottom: 8px;">
                <summary style="cursor:pointer;color:#7adfff;" data-i18n="ui.drawer.cloud_bench_summary">📊 Bench mesuré (Qwen 7b vs Sonnet 4.5)</summary>
                <table style="margin-top: 6px; font-size: 10px; border-collapse: collapse;">
                  <tr><td>Latence moyenne</td><td>2433 ms vs <strong>2967 ms</strong></td></tr>
                  <tr><td>Longueur réponse</td><td>125 chars vs <strong>198 chars</strong> (+58%)</td></tr>
                  <tr><td>Qualité pédago</td><td>—  vs <strong>métaphores, exemples vérifiables, émojis</strong></td></tr>
                  <tr><td>Fuites techniques</td><td>0 vs 0 (ex aequo)</td></tr>
                </table>
              </details>
              <button class="sd-log-action" id="sd-bench-run"
                      style="background:rgba(122,223,255,0.18);color:#7adfff;border-color:rgba(122,223,255,0.4);width:100%;"
                      data-i18n="ui.drawer.cloud_bench_btn">
                🔬 Lancer un test comparatif
              </button>
              <div id="sd-bench-result" style="margin-top: 10px; font-size: 11px; color: #ccc;"></div>
            </div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_forget">🗑 Droit à l'oubli (purge profil)</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.forget_warn">
              ⚠ Désactivé par défaut (risque de perte de données).
            </p>
            <button class="sd-log-action" id="sd-profile-purge"
                    style="background:rgba(255,107,107,0.15);color:#ff8888;border-color:rgba(255,107,107,0.4);"
                    data-i18n="ui.drawer.btn_forget_all">
              🗑 Tout supprimer pour ce profil…
            </button>
            <div id="sd-purge-feedback" style="font-size: 11px; margin-top: 6px; min-height: 14px;"></div>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.drawer.section_parent_pwd">🔑 Mot de passe parent</h3>
            <p style="font-size: 11px; color: #888; line-height: 1.5; margin: 0 0 10px;" data-i18n="ui.drawer.parent_pwd_set_hint">
              Verrouille ce drawer.
            </p>
            <div id="sd-pwd-status" style="font-size: 12px; color: #aaa; margin-bottom: 8px;">…</div>
            <div class="sd-row" style="gap: 6px; margin-bottom: 6px;">
              <input id="sd-pwd-old" type="password" data-i18n-placeholder="ui.drawer.pwd_placeholder_old" placeholder="Mot de passe actuel"
                     style="flex: 1; background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
            </div>
            <div class="sd-row" style="gap: 6px; margin-bottom: 8px;">
              <input id="sd-pwd-new" type="password" data-i18n-placeholder="ui.drawer.pwd_placeholder_new" placeholder="Nouveau mot de passe (min 4)"
                     style="flex: 1; background: rgba(0,0,0,0.5); color: #fff; border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 10px; font-size: 12px;">
              <button class="sd-log-action" id="sd-pwd-set" data-i18n="ui.drawer.btn_save_key">Enregistrer</button>
            </div>
            <button class="sd-log-action" id="sd-pwd-remove" style="font-size: 10px;" data-i18n="ui.drawer.btn_remove_pwd">🗑 Supprimer le mot de passe</button>
            <div id="sd-pwd-feedback" style="font-size: 11px; margin-top: 6px; min-height: 14px;"></div>
          </div>
        </div>
        <div class="sd-tab-panel" data-panel="logs">
          <div class="sd-log-controls">
            <button class="sd-log-filter active" data-level="ALL">ALL</button>
            <button class="sd-log-filter" data-level="info">INFO</button>
            <button class="sd-log-filter" data-level="ok">OK</button>
            <button class="sd-log-filter" data-level="warn">WARN</button>
            <button class="sd-log-filter" data-level="err">ERR</button>
            <span class="sd-log-meta" id="sd-log-count">0 entries</span>
          </div>
          <div class="sd-log-controls">
            <button class="sd-log-action" id="sd-log-clear">🧹 Clear</button>
            <button class="sd-log-action" id="sd-log-copy">📋 Copy</button>
            <button class="sd-log-action" id="sd-log-export">💾 Export TXT</button>
            <button class="sd-log-action" id="sd-log-pause">⏸ Pause</button>
          </div>
          <div class="sd-log-box" id="sd-log-box"></div>
        </div>
        <div class="sd-tab-panel" data-panel="about">
          <div class="sd-section">
            <h3 class="sd-section-title">ProjetEduc</h3>
            <p style="font-size: 12px; color: #aaa; line-height: 1.6;">
              TalkingHead.js + Piper TTS + Three.js cosmos.<br>
              <strong style="color: #7adfff;">v0.8.0</strong>
            </p>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.consent.privacy_section">🔒 Confidentialité & RGPD</h3>
            <p style="font-size: 12px; color: #ccc; line-height: 1.6; margin: 0 0 10px;" data-i18n="ui.consent.privacy_body">
              ProjetEduc est conçu local-first.
            </p>
            <p style="font-size: 12px; color: #ccc; line-height: 1.6; margin: 0 0 10px;" data-i18n="ui.consent.privacy_rights">
              Droits utilisateur.
            </p>
            <p style="font-size: 11px; color: #888; line-height: 1.6; margin: 0 0 10px;" data-i18n="ui.consent.privacy_contact">
              Contact.
            </p>
            <p style="font-size: 10px; color: #666; margin: 0;" data-i18n="ui.consent.policy_version">
              Version politique 1.0
            </p>
          </div>
          <div class="sd-section">
            <h3 class="sd-section-title" data-i18n="ui.shortcuts.title">Raccourcis clavier</h3>
            <div class="sd-row"><label>S</label><span style="font-size:11px;color:#888;">Settings</span></div>
            <div class="sd-row"><label>D</label><span style="font-size:11px;color:#888;">Demo</span></div>
            <div class="sd-row"><label>Esc</label><span style="font-size:11px;color:#888;">Close</span></div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(this.drawer);

    // v0.7.11 — Helper i18n : chaque card dynamique a une fonction de rebuild que re-render sur locale.changed
    const dynamicRebuilders = [];

    // Mode cards UI (kid / dev) — re-renderables
    const modeGrid = this.drawer.querySelector('#sd-mode-grid');
    const buildModeCards = () => {
      modeGrid.innerHTML = '';
      const currentMode = this.currentMode || 'kid';
      // v0.8.2 — card "dev" affichée UNIQUEMENT si ?devmode=1 (skip render sinon)
      const devAllowed = isDevModeAllowed();
      const modes = [
        { key: 'kid', nameKey: 'ui.modes_ui.kid_name', descKey: 'ui.modes_ui.kid_desc' },
      ];
      if (devAllowed) {
        modes.push({ key: 'dev', nameKey: 'ui.modes_ui.dev_name', descKey: 'ui.modes_ui.dev_desc' });
      }
      modes.forEach(m => {
        const card = document.createElement('div');
        card.className = 'sd-mode-card' + (m.key === currentMode ? ' active' : '');
        card.dataset.mode = m.key;
        card.innerHTML = `<div class="sd-mode-name">${i18nT(m.nameKey)}</div><div class="sd-mode-desc">${i18nT(m.descKey)}</div>`;
        card.addEventListener('click', () => this.setUIMode(m.key));
        modeGrid.appendChild(card);
      });
    };
    buildModeCards();
    dynamicRebuilders.push(buildModeCards);

    // Accessibilité (normal / dyslexie / TSA) — re-renderables
    const a11yGrid = this.drawer.querySelector('#sd-a11y-grid');
    const buildA11yCards = () => {
      if (!a11yGrid) return;
      a11yGrid.innerHTML = '';
      let currentA11y = 'normal';
      try {
        const saved = localStorage.getItem('projeteduc.a11yMode');
        if (saved && ['normal','dyslexia','tsa'].includes(saved)) currentA11y = saved;
      } catch (e) {}
      [
        { key: 'normal',   nameKey: 'ui.a11y.normal_name',   descKey: 'ui.a11y.normal_desc' },
        { key: 'dyslexia', nameKey: 'ui.a11y.dyslexia_name', descKey: 'ui.a11y.dyslexia_desc' },
        { key: 'tsa',      nameKey: 'ui.a11y.tsa_name',      descKey: 'ui.a11y.tsa_desc' },
      ].forEach(m => {
        const card = document.createElement('div');
        card.className = 'sd-mode-card' + (m.key === currentA11y ? ' active' : '');
        card.dataset.a11y = m.key;
        card.innerHTML = `<div class="sd-mode-name">${i18nT(m.nameKey)}</div><div class="sd-mode-desc">${i18nT(m.descKey)}</div>`;
        card.addEventListener('click', () => this.setA11yMode(m.key));
        a11yGrid.appendChild(card);
      });
    };
    buildA11yCards();
    dynamicRebuilders.push(buildA11yCards);

    // v0.7.11 — Langue : 6 options (FR/EN/ES/PT/DE/IT) re-renderables
    const langGrid = this.drawer.querySelector('#sd-lang-grid');
    const buildLangCards = () => {
      if (!langGrid) return;
      langGrid.innerHTML = '';
      const currentLocale = (window.__i18n && window.__i18n.locale) || 'fr';
      ['fr', 'en', 'es', 'pt', 'de', 'it'].forEach(loc => {
        const card = document.createElement('div');
        card.className = 'sd-mode-card' + (loc === currentLocale ? ' active' : '');
        card.dataset.lang = loc;
        card.innerHTML = `<div class="sd-mode-name">${i18nT('ui.langs_section.' + loc + '_name')}</div><div class="sd-mode-desc">${i18nT('ui.langs_section.' + loc + '_desc')}</div>`;
        card.addEventListener('click', async () => {
          if (window.__POC_SET_LOCALE) await window.__POC_SET_LOCALE(loc);
        });
        langGrid.appendChild(card);
      });
    };
    buildLangCards();
    dynamicRebuilders.push(buildLangCards);

    // Mic mode cards (hold / toggle) — re-renderables
    const micGrid = this.drawer.querySelector('#sd-mic-mode-grid');
    const buildMicCards = () => {
      if (!micGrid) return;
      micGrid.innerHTML = '';
      [
        { key: 'hold',   nameKey: 'ui.mic_modes.hold_name',   descKey: 'ui.mic_modes.hold_desc' },
        { key: 'toggle', nameKey: 'ui.mic_modes.toggle_name', descKey: 'ui.mic_modes.toggle_desc' },
      ].forEach(m => {
        const card = document.createElement('div');
        card.className = 'sd-mode-card';
        card.dataset.micMode = m.key;
        card.innerHTML = `<div class="sd-mode-name">${i18nT(m.nameKey)}</div><div class="sd-mode-desc">${i18nT(m.descKey)}</div>`;
        card.addEventListener('click', () => this._setMicMode(m.key));
        micGrid.appendChild(card);
      });
      if (typeof this._syncMicUI === 'function') setTimeout(() => this._syncMicUI(), 50);
    };
    buildMicCards();
    dynamicRebuilders.push(buildMicCards);

    // Applique data-i18n sur tous les éléments tagués (static text)
    applyI18n(this.drawer);

    // Listener locale.changed → rebuild cards dynamiques + re-applique data-i18n statique
    bus.on('locale.changed', () => {
      applyI18n(this.drawer);
      dynamicRebuilders.forEach(fn => { try { fn(); } catch (e) { console.warn('[i18n] rebuild fail:', e); } });
    });

    // Sync state initial après que window.__getMicConfig soit dispo
    setTimeout(() => this._syncMicUI(), 100);
  }

  _setMicMode(mode) {
    if (typeof window.__setMicConfig === 'function') {
      window.__setMicConfig({ mode });
      this._syncMicUI();
    }
  }

  _syncMicUI() {
    if (typeof window.__getMicConfig !== 'function') return;
    const cfg = window.__getMicConfig();
    this.drawer.querySelectorAll('[data-mic-mode]').forEach(c => {
      c.classList.toggle('active', c.dataset.micMode === cfg.mode);
    });
    const btn = this.drawer.querySelector('#sd-mic-key-btn');
    if (btn) btn.textContent = cfg.keyLabel || cfg.key || 'Espace';
  }

  _wireEvents() {
    // v0.7.3 — Sprint 5A : verrouillage parent. Au clic sur ⚙ en mode kid avec mdp,
    // demande le mot de passe avant d'ouvrir le drawer.
    this.toggleBtn.addEventListener('click', async () => {
      if (!this.isOpen && ParentLock.shouldPrompt()) {
        const ok = await ParentLock.promptForPassword();
        if (!ok) return;
      }
      this.toggle();
    });
    this._wirePasswordSection();
    this.drawer.querySelector('#sd-close').addEventListener('click', () => this.close());
    // Le bouton "this.toggleBtn.addEventListener" est déjà fait au-dessus avec guard mdp.

    // Tabs
    this.drawer.querySelectorAll('.sd-tab').forEach(t => {
      t.addEventListener('click', () => {
        this.drawer.querySelectorAll('.sd-tab').forEach(x => x.classList.remove('active'));
        t.classList.add('active');
        const tab = t.dataset.tab;
        this.drawer.querySelectorAll('.sd-tab-panel').forEach(p => p.classList.toggle('active', p.dataset.panel === tab));
        // v0.5.7 — Voix tab : refresh sliders quand l'onglet s'ouvre
        if (tab === 'voice') this._refreshVoicePanel();
        // v0.5.9 — Parent tab : rendu grille avatar préféré + liste profils CRUD
        if (tab === 'parent') {
          this._renderPreferredAvatarGrid();
          this._renderProfileList();
          this._refreshVolumeDefault?.();
          this._refreshProfileAgePanel?.();
          this._refreshStatsPanel?.();
          this._refreshMasteryPanel?.();
        }
      });
    });

    // v0.5.7 — Voice tab : slider speed lié à (profil actif × avatar courant)
    const speedSlider = this.drawer.querySelector('#sd-speed-slider');
    const speedVal = this.drawer.querySelector('#sd-speed-val');
    const speedReset = this.drawer.querySelector('#sd-speed-reset');
    if (speedSlider) {
      speedSlider.addEventListener('input', () => {
        const pct = parseInt(speedSlider.value, 10);
        const sp = pct / 100;
        speedVal.textContent = sp.toFixed(2) + '×';
        const mgr = window.__profiles;
        const avatar = window.__POC_STATUS?.currentAvatar;
        if (mgr && avatar) mgr.setVoiceSpeed(avatar, sp);
      });
    }
    if (speedReset) {
      speedReset.addEventListener('click', () => {
        const mgr = window.__profiles;
        const avatar = window.__POC_STATUS?.currentAvatar;
        if (mgr && avatar) mgr.setVoiceSpeed(avatar, 1.0);
        this._refreshVoicePanel();
      });
    }
    bus.on('profile.changed', () => this._refreshVoicePanel());
    bus.on('avatar.switched', () => this._refreshVoicePanel());

    // v0.5.10 — CRUD profils enfants dans drawer Parent (résout "comment on supprime un profil ?")
    this._renderProfileList = () => {
      const list = this.drawer.querySelector('#sd-profile-list');
      if (!list) return;
      const mgr = window.__profiles;
      if (!mgr) { list.innerHTML = '<p style="font-size:11px;color:#888;">Profile manager pas prêt.</p>'; return; }
      list.innerHTML = '';
      mgr.list().forEach(p => {
        const isActive = (p.id === mgr.activeId);
        const initials = (p.name || '?').trim().split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase();
        const item = document.createElement('div');
        item.className = 'sd-profile-item' + (isActive ? ' active' : '');
        item.dataset.profileId = p.id;
        item.innerHTML = `
          <div class="sd-profile-icon">${initials}</div>
          <div class="sd-profile-name">${this._escape(p.name)}</div>
          ${isActive ? '<span class="sd-profile-badge">★ ACTIF</span>' : ''}
          <div class="sd-profile-actions">
            ${!isActive ? `<button data-action="activate" title="Définir comme actif">⭐</button>` : ''}
            <button data-action="rename" title="Renommer">✏️</button>
            <button class="danger" data-action="delete" title="Supprimer ce profil">🗑</button>
          </div>
        `;
        list.appendChild(item);
      });
      // Bind actions
      list.querySelectorAll('[data-action]').forEach(btn => {
        btn.addEventListener('click', () => this._handleProfileAction(btn.dataset.action, btn.closest('.sd-profile-item').dataset.profileId));
      });
    };

    this._handleProfileAction = (action, profileId) => {
      const mgr = window.__profiles;
      if (!mgr) return;
      const p = mgr.list().find(x => x.id === profileId);
      if (!p) return;
      if (action === 'activate') {
        mgr.setActive(profileId);
        this._renderProfileList();
      } else if (action === 'rename') {
        const newName = prompt(`Renommer le profil "${p.name}" :`, p.name);
        if (newName && newName.trim() && newName.trim() !== p.name) {
          mgr.update(profileId, { name: newName.trim().slice(0, 32) });
          this._renderProfileList();
        }
      } else if (action === 'delete') {
        if (mgr.list().length <= 1) {
          Permissions.showDeniedMessage('⚠ Impossible : au moins 1 profil doit exister');
          return;
        }
        if (confirm(`Supprimer définitivement le profil "${p.name}" ?\n\nSes facts mémorisés ne seront PAS exposés à un autre enfant (ils sont scopés par profil).`)) {
          mgr.remove(profileId);
          this._renderProfileList();
        }
      }
    };

    // Bouton "➕ Créer un nouveau profil" → réutilise la modale existante du profile_manager
    const createBtn = this.drawer.querySelector('#sd-profile-create');
    if (createBtn) {
      createBtn.addEventListener('click', () => {
        const newName = prompt('Prénom ou pseudo de l\'enfant :');
        if (newName && newName.trim()) {
          window.__profiles.create(newName.trim().slice(0, 32));
          this._renderProfileList();
        }
      });
    }

    bus.on('profile.created', () => this._renderProfileList());
    bus.on('profile.removed', () => this._renderProfileList());
    bus.on('profile.changed', () => this._renderProfileList());

    // v0.6.0 — DOB + Mental age override pour profil actif
    const dobInput = this.drawer.querySelector('#sd-profile-dob');
    const ageRealEl = this.drawer.querySelector('#sd-profile-age-real');
    const mentalSlider = this.drawer.querySelector('#sd-profile-mental-slider');
    const mentalVal = this.drawer.querySelector('#sd-profile-mental-val');
    const mentalClear = this.drawer.querySelector('#sd-profile-mental-clear');
    const bandLabel = this.drawer.querySelector('#sd-profile-band');

    // Bandes d'âge (mirror de scripts/age_bands.py côté front)
    const BAND_LABELS = [
      { min: 3, max: 5, label: 'Maternelle (3-5 ans) — phrases TRÈS courtes, ton enthousiaste, vitesse voix lente' },
      { min: 6, max: 8, label: 'CP-CE1 (6-8 ans) — ton amical, exemples concrets, début maths' },
      { min: 9, max: 11, label: 'CE2-CM2 (9-11 ans) — vocabulaire enrichi, raisonnement, multi-matières' },
      { min: 12, max: 14, label: 'Collège (12-14 ans) — pré-ado, vocab riche, raisonnement structuré' },
      { min: 15, max: 17, label: 'Lycée (15-17 ans) — ado, vocab avancé, idées abstraites, débats' },
    ];
    const bandFor = (age) => {
      if (age == null) return null;
      if (age < 3) return BAND_LABELS[0];
      if (age > 17) return BAND_LABELS[BAND_LABELS.length - 1];
      return BAND_LABELS.find(b => age >= b.min && age <= b.max) || null;
    };
    this._refreshProfileAgePanel = () => {
      const mgr = window.__profiles;
      if (!mgr || !mgr.active) return;
      const p = mgr.active;
      if (dobInput) dobInput.value = p.dob || '';
      const ageReal = mgr.getAge();
      ageRealEl.textContent = (ageReal != null) ? `${ageReal} ans` : '— (saisir DOB)';
      const eff = mgr.getEffectiveAge();
      if (typeof p.mentalAgeOverride === 'number') {
        mentalSlider.value = p.mentalAgeOverride;
        mentalVal.textContent = `${p.mentalAgeOverride} ans (override)`;
      } else {
        mentalSlider.value = (ageReal != null) ? Math.max(3, Math.min(17, ageReal)) : 9;
        mentalVal.textContent = (ageReal != null) ? `${ageReal} ans (auto)` : '— ans';
      }
      const b = bandFor(eff);
      bandLabel.textContent = b ? `→ ${b.label}` : '→ (saisis une date pour activer l\'adaptation âge)';
    };
    if (dobInput) {
      dobInput.addEventListener('change', () => {
        const v = dobInput.value || null;
        window.__profiles?.update?.(window.__profiles.activeId, { dob: v });
        this._refreshProfileAgePanel();
        // Profile-changed listeners (volume, avatar) se déclenchent via le bus
        bus.emit('profile.changed', { profile: window.__profiles.active });
      });
    }
    if (mentalSlider) {
      mentalSlider.addEventListener('input', () => {
        const val = parseInt(mentalSlider.value, 10);
        window.__profiles?.update?.(window.__profiles.activeId, { mentalAgeOverride: val });
        this._refreshProfileAgePanel();
        bus.emit('profile.changed', { profile: window.__profiles.active });
      });
    }
    if (mentalClear) {
      mentalClear.addEventListener('click', () => {
        window.__profiles?.update?.(window.__profiles.activeId, { mentalAgeOverride: null });
        this._refreshProfileAgePanel();
        bus.emit('profile.changed', { profile: window.__profiles.active });
      });
    }
    bus.on('profile.changed', () => this._refreshProfileAgePanel());

    // v0.6.1 — Sprint 2A : stats par profil (activité enfant) → fetch /api/sessions/{pid}
    const statsContent = this.drawer.querySelector('#sd-stats-content');
    const statsRefresh = this.drawer.querySelector('#sd-stats-refresh');
    this._refreshStatsPanel = async () => {
      const mgr = window.__profiles;
      if (!mgr || !mgr.active || !statsContent) return;
      const pid = mgr.activeId;
      if (pid === '__guest__') {
        statsContent.innerHTML = '<em style="color:#888;">Mode invité : pas d\'historique.</em>';
        return;
      }
      statsContent.innerHTML = '<em style="color:#888;">Chargement…</em>';
      try {
        const r = await fetch('/api/sessions/' + encodeURIComponent(pid));
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const s = data.stats || {};
        const subjects = Object.entries(s.subjects_count || {})
          .map(([k, v]) => `<span style="background:rgba(122,223,255,0.15);color:#7adfff;padding:2px 8px;border-radius:999px;margin:2px;display:inline-block;font-size:11px;">${k} : ${v}</span>`).join(' ');
        const tools = Object.entries(s.tools_count || {})
          .slice(0, 8)
          .map(([k, v]) => `<span style="background:rgba(255,255,255,0.06);color:#aaa;padding:2px 8px;border-radius:999px;margin:2px;display:inline-block;font-size:10px;">${k} ×${v}</span>`).join(' ');
        statsContent.innerHTML = `
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px;">
            <div style="background:rgba(255,255,255,0.04);padding:8px;border-radius:8px;text-align:center;">
              <div style="font-size:22px;font-weight:700;color:#7adfff;">${s.total_turns ?? 0}</div>
              <div style="font-size:10px;color:#888;">conversations</div>
            </div>
            <div style="background:rgba(255,255,255,0.04);padding:8px;border-radius:8px;text-align:center;">
              <div style="font-size:22px;font-weight:700;color:#7adfff;">${s.total_minutes_estimated ?? 0}</div>
              <div style="font-size:10px;color:#888;">minutes estimées</div>
            </div>
            <div style="background:rgba(255,255,255,0.04);padding:8px;border-radius:8px;text-align:center;">
              <div style="font-size:22px;font-weight:700;color:#7adfff;">${s.days_active ?? 0}</div>
              <div style="font-size:10px;color:#888;">jours actifs</div>
            </div>
            <div style="background:rgba(255,255,255,0.04);padding:8px;border-radius:8px;text-align:center;">
              <div style="font-size:14px;font-weight:700;color:#7adfff;">${s.last_seen ? s.last_seen.split('T')[0] : '—'}</div>
              <div style="font-size:10px;color:#888;">dernière session</div>
            </div>
          </div>
          ${subjects ? `<div style="margin-bottom:8px;"><strong style="font-size:11px;color:#aaa;">Matières abordées :</strong><br>${subjects}</div>` : ''}
          ${tools ? `<div><strong style="font-size:11px;color:#aaa;">Outils utilisés par l'avatar :</strong><br>${tools}</div>` : ''}
          ${(s.total_turns === 0) ? '<em style="color:#888;">Aucune activité encore. Lance une conversation pour voir apparaître les stats.</em>' : ''}
        `;
      } catch (e) {
        statsContent.innerHTML = `<em style="color:#ff8888;">Erreur : ${e.message}</em>`;
      }
    };
    if (statsRefresh) statsRefresh.addEventListener('click', () => this._refreshStatsPanel());
    bus.on('profile.changed', () => this._refreshStatsPanel());

    // v0.6.2 — Sprint 3A : progression skill tree par matière
    const masteryContent = this.drawer.querySelector('#sd-mastery-content');
    this._refreshMasteryPanel = async () => {
      const mgr = window.__profiles;
      if (!mgr || !mgr.active || !masteryContent) return;
      const pid = mgr.activeId;
      if (pid === '__guest__') {
        masteryContent.innerHTML = '<em style="color:#888;">Mode invité : pas de progression suivie.</em>';
        return;
      }
      try {
        const r = await fetch('/api/mastery/' + encodeURIComponent(pid));
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const subjects = data.subjects || [];
        if (!subjects.length) {
          masteryContent.innerHTML = '<em style="color:#888;">Aucune matière configurée.</em>';
          return;
        }
        const SUBJECT_ICONS = { maths: '🧮', cosmos: '🪐', geographie: '🌍', sciences: '🔬', histoire: '📜', langues: '🗣️' };
        let html = '';
        subjects.forEach(s => {
          const p = data.progress[s] || { nodes_total: 0, nodes_mastered: 0, percent: 0, current_skills: [] };
          const icon = SUBJECT_ICONS[s] || '📚';
          const barColor = p.percent >= 80 ? '#5cb85c' : p.percent >= 40 ? '#7adfff' : '#aaa';
          html += `
            <div style="margin-bottom:10px;padding:8px;background:rgba(255,255,255,0.04);border-radius:8px;">
              <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:4px;">
                <strong style="font-size:13px;">${icon} ${s.charAt(0).toUpperCase()+s.slice(1)}</strong>
                <span style="font-size:11px;color:${barColor};font-weight:600;">${p.nodes_mastered}/${p.nodes_total} skills (${p.percent}%)</span>
              </div>
              <div style="height:6px;background:rgba(255,255,255,0.08);border-radius:3px;overflow:hidden;">
                <div style="width:${p.percent}%;height:100%;background:${barColor};transition:width 0.3s;"></div>
              </div>
              ${p.current_skills && p.current_skills.length ? `<div style="font-size:10px;color:#888;margin-top:6px;">En cours : ${p.current_skills.slice(0,3).join(', ')}</div>` : ''}
            </div>
          `;
        });
        masteryContent.innerHTML = html;
      } catch (e) {
        masteryContent.innerHTML = `<em style="color:#ff8888;">Erreur : ${e.message}</em>`;
      }
    };
    bus.on('profile.changed', () => this._refreshMasteryPanel());

    // v0.5.10 — Slider volume défaut profil actif
    const volDefSlider = this.drawer.querySelector('#sd-volume-default-slider');
    const volDefVal = this.drawer.querySelector('#sd-volume-default-val');
    this._refreshVolumeDefault = () => {
      if (!volDefSlider || !volDefVal) return;
      const v = window.__profiles?.getVolumeDefault?.() ?? 1.0;
      const pct = Math.round(v * 100);
      volDefSlider.value = pct;
      volDefVal.textContent = pct + '%';
    };
    if (volDefSlider) {
      volDefSlider.addEventListener('input', () => {
        const pct = parseInt(volDefSlider.value, 10);
        const v = pct / 100;
        volDefVal.textContent = pct + '%';
        window.__profiles?.setVolumeDefault?.(v);
      });
    }
    bus.on('profile.changed', () => this._refreshVolumeDefault());

    // v0.5.9 — Avatar préféré pour le profil actif (rendu dynamique à l'ouverture de l'onglet Parent)
    this._renderPreferredAvatarGrid = () => {
      const grid = this.drawer.querySelector('#sd-pref-avatar-grid');
      if (!grid) return;
      const mgr = window.__profiles;
      const avatars = window.__avatars || [];
      const active = mgr?.active;
      grid.innerHTML = '';
      if (!active) {
        grid.innerHTML = `<p style="font-size:11px;color:#888;">${i18nT('ui.drawer.select_profile_for_stats')}</p>`;
        return;
      }
      const labelDefault = i18nT('ui.kid.mode_normal_title').includes('—') ? i18nT('ui.kid.mode_normal_title').split('—')[0].trim() + ' ★' : '★';
      const labelChoose = i18nT('ui.drawer.btn_test_key').replace(/[🔍]/g, '').trim() || '→';
      avatars.forEach(a => {
        if (a.key === 'vroid') return;
        const card = document.createElement('div');
        const isActive = (active.avatarKey === a.key);
        card.className = 'sd-mode-card' + (isActive ? ' active' : '');
        card.dataset.avatarKey = a.key;
        // Pour éviter de complexifier les bundles avec 3 nouvelles clés, on utilise un symbole universel.
        // ★ = défaut actuel. → = cliquer pour choisir. Universellement compris, zéro string FR.
        card.innerHTML = `<div class="sd-mode-name">${a.gender === 'F' ? '♀' : '♂'} ${a.defaultName || a.key}</div>`
                       + `<div class="sd-mode-desc">${isActive ? '★' : '→'}</div>`;
        card.addEventListener('click', () => {
          mgr.update(active.id, { avatarKey: a.key });
          this._renderPreferredAvatarGrid();
          bus.emit('profile.preferredAvatar.changed', { profileId: active.id, avatarKey: a.key });
        });
        grid.appendChild(card);
      });
    };
    bus.on('profile.changed', () => this._renderPreferredAvatarGrid());

    // v0.5.8 — Permissions parent : checkboxes persistées en localStorage.
    // Le wiring effectif des restrictions UI viendra incrémentalement (V0 : switch_profile).
    const PERMS = ['switch-profile', 'create-profile', 'delete-profile', 'change-avatar', 'adjust-volume'];
    const PERM_DEFAULTS = { 'switch-profile': true, 'create-profile': false, 'delete-profile': false,
                            'change-avatar': true, 'adjust-volume': true };
    PERMS.forEach(p => {
      const cb = this.drawer.querySelector('#sd-perm-' + p);
      if (!cb) return;
      // Init from localStorage (default selon PERM_DEFAULTS)
      let stored;
      try { stored = localStorage.getItem('projeteduc.perm.' + p); } catch (_) {}
      cb.checked = (stored === null || stored === undefined) ? PERM_DEFAULTS[p] : (stored === '1');
      cb.addEventListener('change', () => {
        try { localStorage.setItem('projeteduc.perm.' + p, cb.checked ? '1' : '0'); } catch (_) {}
        bus.emit('parental.permission.changed', { key: p, value: cb.checked });
      });
    });

    // Log filters
    this._currentLogFilter = 'ALL';
    this.drawer.querySelectorAll('.sd-log-filter').forEach(b => {
      b.addEventListener('click', () => {
        this.drawer.querySelectorAll('.sd-log-filter').forEach(x => x.classList.remove('active'));
        b.classList.add('active');
        this._currentLogFilter = b.dataset.level;
        this._renderLogs();
      });
    });

    // Log actions
    this.drawer.querySelector('#sd-log-clear').addEventListener('click', () => { this._logs = []; this._renderLogs(); });
    this.drawer.querySelector('#sd-log-copy').addEventListener('click', () => this._copyLogs());
    this.drawer.querySelector('#sd-log-export').addEventListener('click', () => this._exportLogs());
    const pauseBtn = this.drawer.querySelector('#sd-log-pause');
    this._paused = false;
    pauseBtn.addEventListener('click', () => {
      this._paused = !this._paused;
      pauseBtn.textContent = this._paused ? '▶ Resume' : '⏸ Pause';
    });

    // Mic key capture
    const keyBtn = this.drawer.querySelector('#sd-mic-key-btn');
    if (keyBtn) {
      keyBtn.addEventListener('click', () => {
        keyBtn.textContent = '⌨ Appuie sur une touche…';
        keyBtn.style.background = '#7adfff';
        keyBtn.style.color = '#0a0a14';
        const capture = (e) => {
          e.preventDefault();
          e.stopPropagation();
          let key = e.key;
          let keyLabel = key;
          if (e.code === 'Space') { key = ' '; keyLabel = 'Espace'; }
          else if (key.length === 1) keyLabel = key.toUpperCase();
          else keyLabel = key;
          if (typeof window.__setMicConfig === 'function') {
            window.__setMicConfig({ key, keyLabel });
          }
          keyBtn.style.background = '';
          keyBtn.style.color = '';
          this._syncMicUI();
          document.removeEventListener('keydown', capture, true);
        };
        document.addEventListener('keydown', capture, true);
      });
    }

    // Quick actions
    this.drawer.querySelector('#sd-reset-pip').addEventListener('click', () => {
      localStorage.removeItem('projeteduc.pip.pos');
      localStorage.removeItem('projeteduc.pip.hintShown');
      this.pushLog('PiP position reset', 'ok');
    });
    this.drawer.querySelector('#sd-clear-storage').addEventListener('click', () => {
      if (confirm('Effacer toutes les préférences locales ?')) {
        localStorage.clear();
        location.reload();
      }
    });

    // Raccourcis clavier
    document.addEventListener('keydown', (e) => {
      if (e.target.matches('input, textarea, select')) return;
      if (e.key === 's' || e.key === 'S' || e.key === ',') {
        e.preventDefault(); this.toggle();
      } else if (e.key === 'Escape' && this.isOpen) {
        this.close();
      }
    });

    // ?settings=1 au boot
    if (new URLSearchParams(location.search).get('settings') === '1') {
      setTimeout(() => this.open(), 500);
    }

    // Logs storage (max 500)
    this._logs = [];
    this._logMax = 500;
  }

  // v0.7.3 — Sprint 5A : section mot de passe parent dans onglet Parent
  _wirePasswordSection() {
    const oldInput = this.drawer.querySelector('#sd-pwd-old');
    const newInput = this.drawer.querySelector('#sd-pwd-new');
    const setBtn   = this.drawer.querySelector('#sd-pwd-set');
    const rmBtn    = this.drawer.querySelector('#sd-pwd-remove');
    const status   = this.drawer.querySelector('#sd-pwd-status');
    const feedback = this.drawer.querySelector('#sd-pwd-feedback');
    if (!setBtn) return;

    const refresh = () => {
      const set = ParentLock.isPasswordSet();
      const unlocked = ParentLock.isUnlocked();
      if (!set) status.innerHTML = '🔓 Aucun mot de passe défini — drawer accessible librement en mode kid';
      else if (unlocked) status.innerHTML = `🔓 Mot de passe défini — <span style="color:#7adfff;">session déverrouillée 15 min</span>`;
      else status.innerHTML = '🔐 Mot de passe défini — drawer verrouillé en mode kid';
      oldInput.style.display = set ? '' : 'none';
    };
    refresh();

    const flash = (msg, kind = 'info') => {
      const colors = { ok: '#5cb85c', err: '#ff8888', info: '#aaa' };
      feedback.style.color = colors[kind] || colors.info;
      feedback.textContent = msg;
      setTimeout(() => { if (feedback.textContent === msg) feedback.textContent = ''; }, 3500);
    };

    setBtn.addEventListener('click', async () => {
      const oldPwd = oldInput.value || null;
      const newPwd = newInput.value;
      if (!newPwd || newPwd.length < 4) { flash('Mot de passe trop court (min 4)', 'err'); return; }
      const r = await ParentLock.setPassword(newPwd, oldPwd);
      if (r.ok) {
        flash('✅ Mot de passe enregistré', 'ok');
        oldInput.value = ''; newInput.value = '';
        refresh();
      } else {
        flash('❌ ' + r.error, 'err');
      }
    });

    // v0.7.4 — Sprint 5B : screen time limit (UI dans onglet Parent)
    const screentimeGrid = this.drawer.querySelector('#sd-screentime-grid');
    const screentimeRemain = this.drawer.querySelector('#sd-screentime-remain');
    if (screentimeGrid) {
      const refreshScreenTime = () => {
        const mgr = window.__profiles;
        const p = mgr?.active;
        const cur = (typeof p?.screenTimeLimit === 'number') ? p.screenTimeLimit : 0;
        screentimeGrid.querySelectorAll('.sd-mode-card').forEach(b => {
          const v = parseInt(b.dataset.time, 10);
          b.classList.toggle('active', v === cur);
        });
        // Affiche le temps restant si limite active
        const remMs = window.__screenTime?.getRemainingMs?.();
        if (typeof remMs === 'number' && remMs > 0) {
          const min = Math.floor(remMs / 60000);
          const sec = Math.floor((remMs % 60000) / 1000);
          screentimeRemain.textContent = `⏳ Temps restant : ${min}min ${sec}s`;
        } else {
          screentimeRemain.textContent = '';
        }
      };
      screentimeGrid.querySelectorAll('.sd-mode-card').forEach(b => {
        b.addEventListener('click', () => {
          const v = parseInt(b.dataset.time, 10);
          const newLimit = v === 0 ? null : v;
          window.__profiles?.update?.(window.__profiles.activeId, { screenTimeLimit: newLimit });
          // Reset compteur quand le parent change la limite
          window.__screenTime?.resetSession?.(window.__profiles?.activeId);
          refreshScreenTime();
          bus.emit('profile.changed', { profile: window.__profiles.active });
        });
      });
      bus.on('profile.changed', refreshScreenTime);
      this._refreshScreenTime = refreshScreenTime;
    }

    // v0.7.5 — Sprint 6 : LLM cloud opt-in (clé API user-paid)
    const cloudProvSel = this.drawer.querySelector('#sd-cloud-provider');
    const cloudKeyInput = this.drawer.querySelector('#sd-cloud-key');
    const cloudSaveBtn = this.drawer.querySelector('#sd-cloud-save');
    const cloudClearBtn = this.drawer.querySelector('#sd-cloud-clear');
    const cloudStatus = this.drawer.querySelector('#sd-cloud-status');
    const cloudFb = this.drawer.querySelector('#sd-cloud-feedback');
    const costPill = this.drawer.querySelector('#sd-cloud-cost-pill');
    const costAmount = this.drawer.querySelector('#sd-cloud-cost-amount');
    const costCalls = this.drawer.querySelector('#sd-cloud-cost-calls');
    const costToday = this.drawer.querySelector('#sd-cloud-cost-today');

    const refreshCloud = async () => {
      // v0.7.10 — état multi-provider explicite (Anthropic / OpenAI / Mistral)
      const providers = [
        { id: 'anthropic', label: '🤖 Anthropic' },
        { id: 'openai',    label: '⚙ OpenAI' },
        { id: 'mistral',   label: '🇫🇷 Mistral' },
      ];
      let active = null;
      const lines = providers.map(p => {
        const has = CloudKeys.hasCloudKey(p.id);
        const cached = CloudKeys.getCachedKey(p.id);
        if (has && cached) {
          if (!active) active = p.id;
          return `${p.label} <span style="color:#5cb85c;font-weight:700;">● ACTIF</span>`;
        }
        if (has) return `${p.label} <span style="color:#ffd84a;">○ clé stockée (verrouillée)</span>`;
        return `${p.label} <span style="color:#666;">— pas de clé</span>`;
      });
      const header = active
        ? `<div style="color:#5cb85c;font-weight:700;margin-bottom:6px;">☁ Cloud actif : ${active}</div>`
        : `<div style="color:#aaa;font-weight:700;margin-bottom:6px;">🆓 Local Qwen (gratuit)</div>`;
      cloudStatus.innerHTML = header + lines.map(l => `<div style="font-size:11px;margin:2px 0;">${l}</div>`).join('');
      // Ne FORCE PAS la valeur du selector — l'utilisateur garde le contrôle.
      // Si actif → reflète; sinon laisse la valeur précédente (évite de "revenir" à local sans raison)
      if (active && cloudProvSel.value !== active) cloudProvSel.value = active;
      // Bouton activate visible si une clé est stockée mais non déverrouillée
      const activateBtn = this.drawer.querySelector('#sd-cloud-activate');
      if (activateBtn) {
        const anyStoredNotCached = providers.some(p =>
          CloudKeys.hasCloudKey(p.id) && !CloudKeys.getCachedKey(p.id));
        activateBtn.style.display = anyStoredNotCached ? 'inline-block' : 'none';
      }
      // Broadcast mode change pour pill HUD (sur le badge HUD, source = SSE meta, mais on
      // synchronise dès l'activation pour éviter le délai jusqu'au prochain chat)
      try { window.dispatchEvent(new CustomEvent('llm-mode-hint', { detail: { mode: active ? `cloud:${active}` : 'local' } })); } catch(_) {}
      // Refresh stats coût
      const mgr = window.__profiles;
      const pid = mgr?.activeId;
      if (!pid || pid === '__guest__') {
        costAmount.textContent = '—';
        costCalls.textContent = '';
        return;
      }
      try {
        const r = await fetch('/api/cloud_stats/' + encodeURIComponent(pid));
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const total = data.total || { calls: 0, cost_usd: 0 };
        costAmount.textContent = '$' + (total.cost_usd || 0).toFixed(4);
        costCalls.textContent = `${total.calls || 0} appels`;
        // Pastille couleur : <$0.50 vert / $0.50-$2 orange / >$2 rouge
        const c = total.cost_usd || 0;
        costPill.style.background = c < 0.5 ? '#5cb85c' : c < 2 ? '#ffd84a' : '#ff6b6b';
        const today = new Date().toISOString().slice(0, 10);
        const t = (data.daily || {})[today];
        costToday.textContent = t ? `Aujourd'hui : ${t.calls} appels · $${(t.cost_usd || 0).toFixed(4)}` : '';
      } catch (_) {
        costAmount.textContent = '—';
      }
    };
    refreshCloud();

    const flashCloud = (msg, kind = 'info') => {
      const colors = { ok: '#5cb85c', err: '#ff8888', info: '#aaa' };
      cloudFb.style.color = colors[kind] || colors.info;
      cloudFb.textContent = msg;
      setTimeout(() => { if (cloudFb.textContent === msg) cloudFb.textContent = ''; }, 4000);
    };

    // v0.7.8 — Validation format clé selon provider + bouton "Tester ma clé"
    const validateKeyFormat = (provider, key) => {
      if (!key) return 'manquante';
      if (provider === 'anthropic' && !key.startsWith('sk-ant-')) return 'format inattendu (sk-ant-...)';
      if (provider === 'openai' && !key.startsWith('sk-')) return 'format inattendu (sk-...)';
      // Mistral utilise des clés courtes (~32 chars), pas de préfixe spécifique
      if (key.length < 16) return 'trop courte';
      return null;
    };

    const testKeyBtn = this.drawer.querySelector('#sd-cloud-test');
    if (testKeyBtn) {
      testKeyBtn.addEventListener('click', async () => {
        const provider = cloudProvSel.value;
        const key = cloudKeyInput.value.trim();
        if (!provider) { flashCloud('Sélectionne un provider', 'err'); return; }
        const fmtErr = validateKeyFormat(provider, key);
        if (fmtErr) { flashCloud('Format invalide : ' + fmtErr, 'err'); return; }
        flashCloud('🔍 Test en cours…', 'info');
        try {
          const r = await fetch('/api/cloud/test_key', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider, api_key: key }),
          });
          const data = await r.json();
          if (data.valid) {
            flashCloud(`✅ Clé valide (réponse "${(data.response || '').slice(0, 30)}…")`, 'ok');
          } else {
            const reason = data.reason || 'unknown';
            flashCloud(`❌ ${data.error || 'invalide'} (${reason})`, 'err');
          }
        } catch (e) {
          flashCloud('❌ Erreur test : ' + e.message, 'err');
        }
      });
    }

    cloudSaveBtn.addEventListener('click', async () => {
      const provider = cloudProvSel.value;
      const key = cloudKeyInput.value.trim();
      if (!provider) { flashCloud('Sélectionne un provider (ou laisse local)', 'err'); return; }
      const fmtErr = validateKeyFormat(provider, key);
      if (fmtErr) { flashCloud('Format invalide : ' + fmtErr, 'err'); return; }
      // Test live AVANT de sauvegarder (évite de stocker une clé invalide)
      flashCloud('🔍 Vérification clé live…', 'info');
      try {
        const tr = await fetch('/api/cloud/test_key', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ provider, api_key: key }),
        });
        const td = await tr.json();
        if (!td.valid) {
          flashCloud(`❌ Clé refusée : ${td.error || td.reason}`, 'err');
          return;
        }
      } catch (e) {
        if (!confirm('Test live échec (' + e.message + '). Enregistrer quand même ?')) return;
      }
      // v0.8.8 — Plus de mdp à saisir, plus de chiffrement. Stockage clair direct.
      const r = await CloudKeys.setCloudKey(provider, key);
      if (r.ok) {
        flashCloud('✅ Clé testée + enregistrée — cloud actif maintenant et aux prochains démarrages', 'ok');
        cloudKeyInput.value = '';
        refreshCloud();
      } else {
        flashCloud('❌ ' + r.error, 'err');
      }
    });

    cloudClearBtn.addEventListener('click', () => {
      if (!confirm('Retirer la clé Anthropic stockée ?')) return;
      CloudKeys.clearCloudKey('anthropic');
      flashCloud('✅ Clé retirée', 'ok');
      refreshCloud();
    });

    // v0.7.10 — Activation cloud sur sélection provider.
    // CORRECTION CRITIQUE 14/05 22:31 : ne JAMAIS reset cloudProvSel.value = '' dans le handler.
    // Bug précédent : user pick 'anthropic' (pas encore de clé enregistrée) → handler reset
    // value à '' → visuellement le menu repassait sur "Local" instantanément → user perdait
    // tout repère et croyait "bloqué en local". On laisse maintenant la valeur choisie,
    // l'utilisateur entre sa clé et clique Enregistrer normalement.
    cloudProvSel.addEventListener('change', async () => {
      const provider = cloudProvSel.value;
      if (!provider) {
        // v0.7.10 — User pick "Local" : on vide TOUTES les caches session (sinon refreshCloud
        // re-snap sur le provider actif et empêche le retour au local).
        // v0.8.26 — Fix bug switch local bloque sur cloud : clearAllCachedKeys ne suffisait
        // PAS car getCachedKey lit aussi PERSIST_PREFIX. On set un flag forceLocal qui force
        // getActiveProvider() a retourner null malgre la cle persistee. La cle reste stockee
        // (reactivable en re-pickant le provider via le drawer).
        try { CloudKeys.clearAllCachedKeys?.(); } catch (_) {}
        try { CloudKeys.setForceLocal?.(true); } catch (_) {}
        flashCloud('🌿 Mode local activé (clés cloud restent stockées, déverrouillables au besoin)', 'ok');
        refreshCloud();
        return;
      }
      // v0.8.26 — User pick un provider -> on retire le flag forceLocal (sinon re-pick
      // ne reactive pas le cloud).
      try { CloudKeys.setForceLocal?.(false); } catch (_) {}
      if (!CloudKeys.hasCloudKey(provider)) {
        flashCloud(`👉 Provider ${provider} sélectionné. Entre ta clé puis clique "Enregistrer".`, 'info');
        return;  // ← PAS de reset, on laisse user enchaîner sur la saisie de clé
      }
      if (CloudKeys.getCachedKey(provider)) {
        flashCloud(`✅ ${provider} déjà actif`, 'ok');
        refreshCloud();
        return;
      }
      // v0.8.8 — Clé legacy chiffrée détectée (pré-v0.8.8) → impossible à récupérer
      // sans le mdp parent original. Demander à l'user de re-saisir.
      if (CloudKeys.hasLegacyEncryptedKey && CloudKeys.hasLegacyEncryptedKey(provider)) {
        flashCloud(`⚠ Clé ${provider} en ancien format chiffré — colle-la à nouveau dans le champ ci-dessus + Enregistrer`, 'warn');
        return;
      }
      flashCloud(`👉 Provider ${provider} sélectionné. Saisis ta clé + clique Enregistrer.`, 'info');
    });

    // v0.8.8 — Le bouton "🔓 Activer cloud (session)" n'est plus nécessaire (stockage clair
    // direct). On le garde dans le DOM pour compat mais on le cache définitivement.
    const activateBtn = this.drawer.querySelector('#sd-cloud-activate');
    if (activateBtn) activateBtn.style.display = 'none';

    // Refresh stats à chaque changement profil
    bus.on('profile.changed', () => refreshCloud());

    // v0.7.6 — Sprint 6 : budget API + presets + comportement
    const PRESETS = {
      discovery: { amount_usd: 1.0, period: 'month' },
      regular:   { amount_usd: 5.0, period: 'month' },
      comfort:   { amount_usd: 15.0, period: 'month' },
      unlimited: null,
    };
    const budgetStatus = this.drawer.querySelector('#sd-budget-status');
    const budgetAmount = this.drawer.querySelector('#sd-budget-amount');
    const budgetPeriod = this.drawer.querySelector('#sd-budget-period');
    const budgetApply = this.drawer.querySelector('#sd-budget-apply');

    const refreshBudgetUI = () => {
      const mgr = window.__profiles;
      const p = mgr?.active;
      const cb = p?.cloudBudget;
      // Sync presets buttons
      this.drawer.querySelectorAll('[data-budget-preset]').forEach(b => {
        const preset = PRESETS[b.dataset.budgetPreset];
        b.classList.remove('active');
        if (!cb && b.dataset.budgetPreset === 'unlimited') b.classList.add('active');
        else if (cb && preset && Math.abs(cb.amount_usd - preset.amount_usd) < 0.01 && cb.period === preset.period) {
          b.classList.add('active');
        }
      });
      // Sync radio comportement
      const exc = cb?.on_exceeded || 'fallback_local';
      this.drawer.querySelectorAll('input[name="sd-budget-exc"]').forEach(r => { r.checked = (r.value === exc); });
      // Status text
      if (!cb) budgetStatus.textContent = '∞ Aucune limite (illimité)';
      else budgetStatus.innerHTML = `💰 Limite : <strong>$${cb.amount_usd}</strong> / ${cb.period} · si dépassé : <strong>${cb.on_exceeded === 'block_cloud' ? '✋ adulte' : '🌿 local'}</strong>`;
    };
    refreshBudgetUI();
    // v0.7.10 — Re-hydrate UI quand le profil change (incl. au boot si profile manager
    // arrive après le drawer, et lors de la création du 1er profil)
    bus.on('profile.changed', () => refreshBudgetUI());
    bus.on('profile.created', () => refreshBudgetUI());

    const setBudget = (cb) => {
      const mgr = window.__profiles;
      if (!mgr?.active) return;
      mgr.update(mgr.activeId, { cloudBudget: cb });
      bus.emit('profile.changed', { profile: mgr.active });
      refreshBudgetUI();
      // Refresh pastille
      try { window.__cloudPastille?.refresh?.(); } catch (_) {}
    };
    this.drawer.querySelectorAll('[data-budget-preset]').forEach(b => {
      b.addEventListener('click', () => {
        const preset = PRESETS[b.dataset.budgetPreset];
        const exc = this.drawer.querySelector('input[name="sd-budget-exc"]:checked')?.value || 'fallback_local';
        setBudget(preset ? { ...preset, on_exceeded: exc } : null);
      });
    });
    budgetApply.addEventListener('click', () => {
      const amt = parseFloat(budgetAmount.value);
      const period = budgetPeriod.value;
      const exc = this.drawer.querySelector('input[name="sd-budget-exc"]:checked')?.value || 'fallback_local';
      if (!amt || amt <= 0) {
        setBudget(null);  // illimité
        budgetAmount.value = '';
      } else {
        setBudget({ amount_usd: amt, period, on_exceeded: exc });
      }
    });
    this.drawer.querySelectorAll('input[name="sd-budget-exc"]').forEach(r => {
      r.addEventListener('change', () => {
        const mgr = window.__profiles;
        const p = mgr?.active;
        if (!p?.cloudBudget) return;
        setBudget({ ...p.cloudBudget, on_exceeded: r.value });
      });
    });

    // v0.8.23 — Bouton reset budget : efface l'historique cloud stats du profil
    // pour repartir à 0$ sans attendre la fin de la période courante.
    const budgetReset = this.drawer.querySelector('#sd-budget-reset');
    if (budgetReset) {
      budgetReset.addEventListener('click', async () => {
        const mgr = window.__profiles;
        const p = mgr?.active;
        if (!p || p.id === '__guest__') {
          alert("Sélectionne d'abord un profil non-invité.");
          return;
        }
        if (!confirm(`Réinitialiser le compteur cloud pour ${p.name || p.id} ?\n\nLe budget reste configuré, seul l'historique de dépense passe à 0$.`)) return;
        try {
          const data = await window.__cloudResetBudget?.(p.id, 'all');
          if (data?.ok) {
            budgetStatus.innerHTML = `✅ Réinitialisé (${data.before_cost.toFixed(4)}$ → 0$). ` + budgetStatus.innerHTML;
          } else {
            alert('Reset échoué : ' + (data?.error || 'inconnu'));
          }
        } catch (e) {
          alert('Erreur : ' + e.message);
        }
      });
    }

    // v0.7.6 — Bench comparatif local vs cloud
    const benchBtn = this.drawer.querySelector('#sd-bench-run');
    const benchResult = this.drawer.querySelector('#sd-bench-result');
    if (benchBtn) {
      benchBtn.addEventListener('click', async () => {
        benchResult.innerHTML = '<em style="color:#888;">🔬 Bench en cours… (3 prompts × 2 modes, peut prendre 30s)</em>';
        try {
          const localR = await fetch('/api/benchmark/run', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider: 'local' }),
          }).then(r => r.json());
          const cached = await import('./cloud_keys.js').then(m => m.getCachedKey('anthropic'));
          let cloudR = null;
          if (cached) {
            cloudR = await fetch('/api/benchmark/run', {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ provider: 'cloud', cloud_api_key: cached, cloud_model: 'claude-sonnet-4-6' }),
            }).then(r => r.json());
          }
          // Affichage tableau side-by-side
          const ls = localR.summary || {};
          const cs = cloudR?.summary || {};
          benchResult.innerHTML = `
            <table style="width:100%;font-size:11px;border-collapse:collapse;">
              <tr style="color:#7adfff;border-bottom:1px solid rgba(255,255,255,0.1);">
                <th style="text-align:left;padding:4px 0;">Métrique</th>
                <th style="text-align:right;">🌿 Local Qwen</th>
                <th style="text-align:right;">${cloudR ? '💎 Claude' : '— cloud OFF —'}</th>
              </tr>
              <tr><td>Latence moyenne</td><td style="text-align:right;">${ls.avg_latency_ms} ms</td><td style="text-align:right;">${cs.avg_latency_ms || '—'} ms</td></tr>
              <tr><td>Longueur réponse</td><td style="text-align:right;">${ls.avg_text_chars} chars</td><td style="text-align:right;">${cs.avg_text_chars || '—'} chars</td></tr>
              <tr><td>Fuites techniques</td><td style="text-align:right;color:${ls.total_tool_leaks > 0 ? '#ff8888' : '#5cb85c'};">${ls.total_tool_leaks}</td><td style="text-align:right;color:${(cs.total_tool_leaks || 0) > 0 ? '#ff8888' : '#5cb85c'};">${cs.total_tool_leaks ?? '—'}</td></tr>
              <tr><td>Coût total bench</td><td style="text-align:right;">$0 (gratuit)</td><td style="text-align:right;color:#ffd84a;">${cloudR ? '$' + (cs.total_cost_usd || 0).toFixed(5) : '—'}</td></tr>
              ${cloudR ? `<tr><td>Tokens used</td><td style="text-align:right;">—</td><td style="text-align:right;">${cs.total_input_tokens}↑ ${cs.total_output_tokens}↓</td></tr>` : ''}
            </table>
            ${!cloudR ? '<p style="margin-top:8px;color:#888;">Active une clé Claude ci-dessus pour comparer.</p>' : '<p style="margin-top:8px;color:#888;font-size:10px;">Bench fait sur 3 prompts éducatifs standards. Refresh stats →</p>'}
          `;
          refreshCloud();
        } catch (e) {
          benchResult.innerHTML = `<em style="color:#ff8888;">❌ Erreur bench : ${e.message}</em>`;
        }
      });
    }

    // v0.7.4 — Sprint 5C : Droit à l'oubli (purge profil)
    const purgeBtn = this.drawer.querySelector('#sd-profile-purge');
    const purgeFb = this.drawer.querySelector('#sd-purge-feedback');
    if (purgeBtn) {
      purgeBtn.addEventListener('click', async () => {
        const mgr = window.__profiles;
        const p = mgr?.active;
        if (!p || p.id === '__guest__') {
          purgeFb.style.color = '#ff8888';
          purgeFb.textContent = 'Aucun profil enfant actif à supprimer.';
          return;
        }
        // Double confirmation : type le prénom du profil
        const typed = prompt(`Pour confirmer la suppression DÉFINITIVE du profil "${p.name}",\nretape son prénom :`);
        if (typed !== p.name) {
          purgeFb.style.color = '#aaa';
          purgeFb.textContent = 'Suppression annulée.';
          return;
        }
        try {
          const r = await fetch('/api/profile/' + encodeURIComponent(p.id) + '/purge', { method: 'POST' });
          const data = await r.json();
          if (!r.ok) throw new Error(data.error || 'HTTP ' + r.status);
          // Côté front : remove profil + cleanup localStorage spécifique au profil
          try {
            ['diag.', 'perm.'].forEach(prefix => {
              for (let i = 0; i < localStorage.length; i++) {
                const k = localStorage.key(i);
                if (k && k.includes(p.id)) localStorage.removeItem(k);
              }
            });
          } catch (_) {}
          mgr.remove(p.id);
          purgeFb.style.color = '#5cb85c';
          purgeFb.textContent = `✅ Profil "${p.name}" supprimé. Backend : ${JSON.stringify(data.purged || {})}`;
        } catch (e) {
          purgeFb.style.color = '#ff8888';
          purgeFb.textContent = '❌ Erreur : ' + e.message;
        }
      });
    }

    rmBtn.addEventListener('click', async () => {
      if (!ParentLock.isPasswordSet()) { flash('Aucun mot de passe à supprimer', 'info'); return; }
      // Demande confirmation via mdp si pas unlocked
      if (!ParentLock.isUnlocked()) {
        const ok = await ParentLock.promptForPassword();
        if (!ok) { flash('Suppression annulée', 'info'); return; }
      }
      ParentLock.removePassword();
      flash('✅ Mot de passe supprimé', 'ok');
      refresh();
    });
  }

  _applyStoredMode() {
    // v0.8.2 — Boot TOUJOURS en mode kid sauf si `?devmode=1` dans l'URL.
    // L'app cible enfants 6-17 ans : par défaut, expérience épurée.
    let mode = 'kid';
    if (isDevModeAllowed()) {
      // Mode dev autorisé : lit la pref persistée ou défaut dev
      try { mode = localStorage.getItem(STORAGE_MODE_KEY) || 'dev'; } catch (e) {}
    } else {
      // Mode dev verrouillé : force kid + cache la card dev du drawer
      try { localStorage.setItem(STORAGE_MODE_KEY, 'kid'); } catch (e) {}
      const devCard = this.drawer && this.drawer.querySelector('.sd-mode-card[data-mode="dev"]');
      if (devCard) devCard.style.display = 'none';
    }
    this.setUIMode(mode, { silent: true });
    // v0.7.9 — applique le mode accessibilité stocké
    try {
      const a11y = localStorage.getItem('projeteduc.a11yMode') || 'normal';
      this.setA11yMode(a11y, { silent: true });
    } catch (e) {}
  }

  /** v0.5.7 — refresh des indicateurs du panneau Voix (profil + avatar + slider). */
  _refreshVoicePanel() {
    const mgr = window.__profiles;
    const avatar = window.__POC_STATUS?.currentAvatar;
    const profEl = this.drawer.querySelector('#sd-voice-profile');
    const avEl = this.drawer.querySelector('#sd-voice-avatar');
    const slider = this.drawer.querySelector('#sd-speed-slider');
    const val = this.drawer.querySelector('#sd-speed-val');
    if (profEl) profEl.textContent = mgr?.active?.name || '—';
    if (avEl) avEl.textContent = avatar || '—';
    if (slider && val && mgr && avatar) {
      const sp = mgr.getVoiceSpeed(avatar);
      slider.value = Math.round(sp * 100);
      val.textContent = sp.toFixed(2) + '×';
    }
  }

  setUIMode(mode, opts = {}) {
    if (!UI_MODES.find(m => m.key === mode)) mode = 'dev';
    this.currentMode = mode;
    document.body.classList.remove('ui-kid', 'ui-dev');
    document.body.classList.add('ui-' + mode);
    // Sync uniquement les cards UI_MODES (pas a11y)
    this.drawer.querySelectorAll('.sd-mode-card[data-mode]').forEach(c => {
      c.classList.toggle('active', c.dataset.mode === mode);
    });
    try { localStorage.setItem(STORAGE_MODE_KEY, mode); } catch (e) {}
    if (!opts.silent) bus.emit('ui.mode.changed', { mode });
  }

  // v0.7.9 — Accessibilité : classe additive ui-dyslexia / ui-tsa
  setA11yMode(mode, opts = {}) {
    if (!A11Y_MODES.find(m => m.key === mode)) mode = 'normal';
    document.body.classList.remove('ui-dyslexia', 'ui-tsa');
    if (mode !== 'normal') document.body.classList.add('ui-' + mode);
    this.drawer.querySelectorAll('.sd-mode-card[data-a11y]').forEach(c => {
      c.classList.toggle('active', c.dataset.a11y === mode);
    });
    try { localStorage.setItem('projeteduc.a11yMode', mode); } catch (e) {}
    if (!opts.silent) bus.emit('ui.a11y.changed', { mode });
  }

  open() {
    this.drawer.classList.add('open');
    this.isOpen = true;
    this._renderLogs(); // refresh quand on ouvre
  }
  close() { this.drawer.classList.remove('open'); this.isOpen = false; }
  toggle() { this.isOpen ? this.close() : this.open(); }

  /** Ajoute un log (appelé par log() global de index.html). */
  pushLog(msg, kind = 'info') {
    if (this._paused) return;
    const ts = new Date().toISOString().slice(11, 23);
    this._logs.push({ ts, msg, kind });
    if (this._logs.length > this._logMax) this._logs.shift();
    // Si le drawer est ouvert sur l'onglet logs, append direct (perf)
    if (this.isOpen) {
      const tab = this.drawer.querySelector('.sd-tab-panel.active');
      if (tab && tab.dataset.panel === 'logs') this._renderLogs();
    }
    this._updateCount();
  }

  _updateCount() {
    const el = this.drawer.querySelector('#sd-log-count');
    if (el) el.textContent = `${this._logs.length} entries`;
  }

  _renderLogs() {
    const box = this.drawer.querySelector('#sd-log-box');
    if (!box) return;
    const f = this._currentLogFilter;
    const filtered = (f === 'ALL') ? this._logs : this._logs.filter(l => l.kind === f);
    box.innerHTML = filtered.map(l =>
      `<div class="sd-log-entry sd-log-${l.kind}">[${l.ts}] ${this._escape(l.msg)}</div>`
    ).join('');
    box.scrollTop = box.scrollHeight;
    this._updateCount();
  }

  _escape(s) { return String(s).replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'})[c]); }

  _logsAsText() {
    return this._logs.map(l => `[${l.ts}] [${l.kind.toUpperCase()}] ${l.msg}`).join('\n');
  }

  async _copyLogs() {
    try {
      await navigator.clipboard.writeText(this._logsAsText());
      this.pushLog('Logs copiés dans le presse-papier', 'ok');
    } catch (e) { this.pushLog('Copy fail: ' + e.message, 'err'); }
  }

  _exportLogs() {
    const blob = new Blob([this._logsAsText()], { type: 'text/plain' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `projeteduc-logs-${Date.now()}.txt`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    this.pushLog('Logs exportés', 'ok');
  }
}

export function mountSettingsDrawer() {
  const sd = new SettingsDrawer();
  if (typeof window !== 'undefined') window.__settings = sd;
  return sd;
}
