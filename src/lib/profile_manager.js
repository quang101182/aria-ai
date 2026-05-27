/**
 * ProfileManager — gestion des profils utilisateurs (famille avec plusieurs enfants).
 *
 * NOTE : Jarvis est mono-user (author) → pas de pattern à porter ici. C'est nouveau.
 * Pattern simple inspiré des "user profiles" de Netflix/Spotify/iOS.
 *
 * Stockage localStorage :
 *   - projeteduc.profiles      : [{ id, name, createdAt, avatarKey?, voice?, lang? }]
 *   - projeteduc.activeProfileId : id du profil actif
 *
 * Profil actif influence (à brancher progressivement) :
 *   - Nom utilisé par l'IA pour s'adresser (system prompt LLM Phase 3)
 *   - Scope mémoire facts (port memory_facts.py avec préfixe par profile_id)
 *   - Avatar/voix par défaut (préférences user)
 *   - Langue par défaut (FR/EN)
 *
 * Events bus émis :
 *   - profile.changed { profile }
 *   - profile.created { profile }
 *   - profile.removed { id }
 */

import { bus } from './status_bus.js';
import * as ConsentLog from './consent_log.js';
import * as ParentLock from './parent_lock.js';
import * as Permissions from './permissions.js';

const STORAGE_KEY = 'projeteduc.profiles';
const ACTIVE_KEY = 'projeteduc.activeProfileId';

class ProfileManager {
  constructor() {
    this.profiles = this._load();
    this.activeId = this._loadActive();
    // Auto-create default profile si aucun
    if (this.profiles.length === 0) {
      const p = this._make('Invité');
      this.profiles.push(p);
      this.activeId = p.id;
      this._save();
    }
    // S'assurer que l'activeId pointe sur un profil existant
    if (!this.profiles.find(p => p.id === this.activeId)) {
      this.activeId = this.profiles[0].id;
      this._saveActive();
    }
  }

  _load() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch (e) { return []; }
  }
  _save() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(this.profiles)); } catch (e) {}
  }
  _loadActive() {
    try { return localStorage.getItem(ACTIVE_KEY) || null; } catch (e) { return null; }
  }
  _saveActive() {
    try { localStorage.setItem(ACTIVE_KEY, this.activeId || ''); } catch (e) {}
  }

  _make(name, opts = {}) {
    return {
      id: 'p_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 7),
      name: String(name || 'Sans nom').trim().slice(0, 32),
      createdAt: new Date().toISOString(),
      avatarKey: opts.avatarKey || null,
      voice: opts.voice || null,
      lang: opts.lang || null,
      age: opts.age || null,  // legacy, on préfère dob maintenant
      // v0.6.0 — DOB (ISO YYYY-MM-DD) — variable pivot pour adaptation âge.
      // null pour "Invité" / profil créé avant l'introduction de la DOB.
      dob: opts.dob || null,
      // v0.6.0 — Override parental âge mental (3-17, optionnel). Prime sur l'âge calculé.
      mentalAgeOverride: (typeof opts.mentalAgeOverride === 'number') ? opts.mentalAgeOverride : null,
      // v0.5.6 — vitesse voix par avatar (séparée par profil).
      voiceSpeeds: opts.voiceSpeeds || {},
      // v0.5.10 — volume défaut par profil
      volumeDefault: (typeof opts.volumeDefault === 'number') ? opts.volumeDefault : 1.0,
      // v0.7.4 — Sprint 5B : limite temps d'écran en minutes (null = illimité)
      screenTimeLimit: (typeof opts.screenTimeLimit === 'number') ? opts.screenTimeLimit : null,
      // v0.7.6 — Sprint 6 : budget API cloud (null = pas de limite)
      // { amount_usd: 5.0, period: 'month'|'week'|'day'|'one_shot',
      //   on_exceeded: 'fallback_local'|'block_cloud' }
      cloudBudget: opts.cloudBudget || null,
    };
  }

  /** v0.6.0 — calcule l'âge actuel du profil actif depuis sa DOB. null si pas de DOB. */
  getAge(profileId = null) {
    const p = profileId ? this.profiles.find(x => x.id === profileId) : this.active;
    if (!p || !p.dob) return null;
    try {
      const dob = new Date(p.dob);
      if (isNaN(dob.getTime())) return null;
      const now = new Date();
      let age = now.getFullYear() - dob.getFullYear();
      const m = now.getMonth() - dob.getMonth();
      if (m < 0 || (m === 0 && now.getDate() < dob.getDate())) age--;
      if (age < 0 || age > 120) return null;
      return age;
    } catch (_) { return null; }
  }

  /** v0.6.0 — Âge effectif utilisé pour pédagogie : override mental sinon âge réel. */
  getEffectiveAge(profileId = null) {
    const p = profileId ? this.profiles.find(x => x.id === profileId) : this.active;
    if (!p) return null;
    if (typeof p.mentalAgeOverride === 'number' && p.mentalAgeOverride >= 3 && p.mentalAgeOverride <= 17) {
      return p.mentalAgeOverride;
    }
    return this.getAge(profileId);
  }

  /** v0.6.0 — Anniversaire aujourd'hui ? */
  isBirthdayToday(profileId = null) {
    const p = profileId ? this.profiles.find(x => x.id === profileId) : this.active;
    if (!p || !p.dob) return false;
    try {
      const dob = new Date(p.dob);
      const now = new Date();
      return dob.getMonth() === now.getMonth() && dob.getDate() === now.getDate()
             && dob.toDateString() !== now.toDateString();
    } catch (_) { return false; }
  }

  /** v0.5.10 — getter volume défaut profil actif (clamp 0-2). */
  getVolumeDefault() {
    const p = this.active;
    if (!p) return 1.0;
    const v = (typeof p.volumeDefault === 'number') ? p.volumeDefault : 1.0;
    return Math.max(0, Math.min(2.0, v));
  }

  /** v0.5.10 — setter persisté pour volume défaut profil actif. */
  setVolumeDefault(value) {
    const p = this.active;
    if (!p) return false;
    const clamped = Math.max(0, Math.min(2.0, Number(value) || 0));
    p.volumeDefault = clamped;
    this._save();
    bus.emit('profile.volumeDefault.changed', { profileId: p.id, value: clamped });
    return true;
  }

  /**
   * v0.6.0 — getter unifié : retourne la vitesse voix pour (profil actif, avatar donné).
   * Priorité : profil.voiceSpeeds[avatar] explicite > default âge (depuis DOB) > 1.0.
   */
  getVoiceSpeed(avatarKey) {
    const p = this.active;
    if (!p) return 1.0;
    const stored = p.voiceSpeeds?.[avatarKey];
    if (typeof stored === 'number' && Number.isFinite(stored)) {
      return Math.max(0.6, Math.min(1.6, stored));
    }
    // Fallback : vitesse défaut selon l'âge effectif du profil
    const age = this.getEffectiveAge();
    if (age != null) {
      if (age <= 5) return 0.85;
      if (age <= 8) return 0.95;
      if (age <= 11) return 1.0;
      if (age <= 14) return 1.05;
      return 1.1;
    }
    return 1.0;
  }

  /** v0.5.6 — setter persisté pour la vitesse voix de (profil actif, avatar). */
  setVoiceSpeed(avatarKey, speed) {
    const p = this.active;
    if (!p || !avatarKey) return false;
    const clamped = Math.max(0.6, Math.min(1.6, Number(speed) || 1.0));
    if (!p.voiceSpeeds) p.voiceSpeeds = {};
    p.voiceSpeeds[avatarKey] = clamped;
    this._save();
    bus.emit('profile.voiceSpeed.changed', { avatarKey, speed: clamped, profileId: p.id });
    return true;
  }

  list() { return this.profiles.slice(); }

  get active() { return this.profiles.find(p => p.id === this.activeId) || null; }

  setActive(id) {
    const p = this.profiles.find(x => x.id === id);
    if (!p) return false;
    this.activeId = id;
    this._saveActive();
    bus.emit('profile.changed', { profile: p });
    return true;
  }

  create(name, opts = {}) {
    const p = this._make(name, opts);
    this.profiles.push(p);
    this._save();
    this.setActive(p.id);
    bus.emit('profile.created', { profile: p });
    return p;
  }

  remove(id) {
    const idx = this.profiles.findIndex(p => p.id === id);
    if (idx < 0) return false;
    this.profiles.splice(idx, 1);
    this._save();
    if (this.activeId === id) {
      // Bascule sur le 1er restant ou recrée Invité
      if (this.profiles.length === 0) {
        const p = this._make('Invité');
        this.profiles.push(p);
        this._save();
        this.activeId = p.id;
      } else {
        this.activeId = this.profiles[0].id;
      }
      this._saveActive();
      bus.emit('profile.changed', { profile: this.active });
    }
    bus.emit('profile.removed', { id });
    return true;
  }

  update(id, patch) {
    const p = this.profiles.find(x => x.id === id);
    if (!p) return false;
    const allowed = ['name', 'avatarKey', 'voice', 'lang', 'age', 'dob', 'mentalAgeOverride',
                     'voiceSpeeds', 'volumeDefault', 'screenTimeLimit', 'cloudBudget'];
    for (const k of allowed) {
      if (k in patch) p[k] = patch[k];
    }
    this._save();
    if (id === this.activeId) bus.emit('profile.changed', { profile: p });
    return true;
  }
}

// ============================================================
// UI : sélecteur top-left + modale création
// ============================================================

const STYLE_ID = '__profile_mgr_styles';
const STYLE_CSS = `
  #profile-pill {
    position: absolute; top: 14px; left: 14px; z-index: 280;
    display: flex; align-items: center; gap: 6px;
    background: rgba(10,10,20,0.6); backdrop-filter: blur(6px);
    padding: 4px 6px 4px 10px; border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.12);
    font-family: system-ui, sans-serif; font-size: 12px; color: #ccc;
  }
  #profile-pill .pf-name { font-weight: 600; color: #7adfff; max-width: 110px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #profile-pill .pf-btn {
    background: rgba(255,255,255,0.08); color: #aaa; border: 0;
    width: 26px; height: 26px; border-radius: 50%;
    cursor: pointer; font-size: 14px; display: flex; align-items: center; justify-content: center;
    transition: all 0.15s;
  }
  #profile-pill .pf-btn:hover { background: #7adfff; color: #0a0a14; }

  /* Liste déroulante */
  #profile-dropdown {
    position: absolute; top: 56px; left: 14px; z-index: 281;
    background: rgba(10,10,20,0.96); backdrop-filter: blur(12px);
    border: 1px solid rgba(122,223,255,0.3); border-radius: 12px;
    padding: 8px; min-width: 240px;
    display: none;
    box-shadow: 0 12px 40px rgba(0,0,0,0.5);
  }
  #profile-dropdown.open { display: block; }
  .pf-list-item {
    display: flex; align-items: center; gap: 8px;
    padding: 8px 10px; border-radius: 8px; cursor: pointer;
    color: #ccc; font-size: 13px;
    transition: background 0.15s;
  }
  .pf-list-item:hover { background: rgba(255,255,255,0.06); }
  .pf-list-item.active { background: rgba(122,223,255,0.15); color: #7adfff; }
  .pf-list-item .pf-icon { width: 24px; height: 24px; border-radius: 50%; background: rgba(122,223,255,0.3); display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 700; color: #0a0a14; }
  .pf-list-item .pf-remove { margin-left: auto; opacity: 0; background: none; border: 0; color: #888; cursor: pointer; font-size: 14px; padding: 2px 6px; }
  .pf-list-item:hover .pf-remove { opacity: 0.6; }
  .pf-list-item .pf-remove:hover { opacity: 1; color: #ff6b6b; }
  .pf-divider { height: 1px; background: rgba(255,255,255,0.08); margin: 6px 4px; }
  .pf-action-row {
    display: flex; align-items: center; gap: 6px;
    padding: 8px 10px; border-radius: 8px;
    color: #7adfff; font-size: 13px; cursor: pointer;
  }
  .pf-action-row:hover { background: rgba(122,223,255,0.1); }

  /* Modale création/édition */
  #profile-modal {
    position: fixed; inset: 0; z-index: 400;
    background: rgba(0,0,0,0.75); backdrop-filter: blur(6px);
    display: none; align-items: center; justify-content: center;
    font-family: system-ui, sans-serif;
  }
  #profile-modal.open { display: flex; }
  #profile-modal .pm-card {
    background: #131326; border: 1px solid rgba(122,223,255,0.3);
    border-radius: 14px; padding: 24px;
    width: min(380px, 92vw);
    box-shadow: 0 20px 60px rgba(0,0,0,0.6);
  }
  #profile-modal h2 { margin: 0 0 16px; color: #7adfff; font-size: 18px; }
  #profile-modal label { display: block; font-size: 11px; color: #888; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 6px; margin-top: 12px; }
  #profile-modal input {
    width: 100%; background: rgba(0,0,0,0.5); color: #fff;
    border: 1px solid rgba(255,255,255,0.15); border-radius: 8px;
    padding: 10px 14px; font-size: 15px; font-family: inherit;
    box-sizing: border-box;
  }
  #profile-modal input:focus { outline: none; border-color: #7adfff; }
  /* v0.6.0 — input type=date avec icône calendar visible (Chrome force fond clair sinon) */
  #profile-modal input[type="date"]::-webkit-calendar-picker-indicator {
    filter: invert(85%); cursor: pointer; opacity: 0.7;
  }
  #profile-modal input[type="date"]::-webkit-calendar-picker-indicator:hover { opacity: 1; }
  #profile-modal .pm-actions { display: flex; gap: 8px; margin-top: 24px; justify-content: flex-end; }
  #profile-modal button { padding: 8px 16px; border-radius: 8px; cursor: pointer; font-size: 13px; font-family: inherit; }
  #profile-modal .pm-cancel { background: transparent; color: #888; border: 1px solid rgba(255,255,255,0.15); }
  #profile-modal .pm-cancel:hover { background: rgba(255,255,255,0.05); color: #ccc; }
  #profile-modal .pm-save { background: #7adfff; color: #0a0a14; border: 1px solid #7adfff; font-weight: 600; }
  #profile-modal .pm-save:hover { background: #fff; }
  #profile-modal .pm-save:disabled { opacity: 0.4; cursor: not-allowed; }

  /* v0.5.8 — Mode kid : profile-pill RESTE visible (l'enfant doit pouvoir changer
     de profil sans passer par le menu parent — demande author 14/05 18h09).
     En revanche on rend la pill un peu plus discrète. */
  body.ui-kid #profile-pill { background: rgba(10,10,20,0.45); opacity: 0.85; }
  body.ui-kid #profile-pill:hover { opacity: 1; }
`;

function _initials(name) {
  const w = String(name || '?').trim().split(/\s+/);
  return (w[0] ? w[0][0].toUpperCase() : '?') + (w[1] ? w[1][0].toUpperCase() : '');
}

class ProfileUI {
  constructor(manager) {
    this.mgr = manager;
    this._installStyles();
    this._build();
    this._wireEvents();
    this._renderPill();
  }
  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const t = document.createElement('style');
    t.id = STYLE_ID;
    t.textContent = STYLE_CSS;
    document.head.appendChild(t);
  }
  _build() {
    this.pill = document.createElement('div');
    this.pill.id = 'profile-pill';
    this.pill.innerHTML = `
      <span style="font-size: 11px;">👤</span>
      <span class="pf-name" id="pf-name">—</span>
      <button class="pf-btn" id="pf-toggle" data-i18n-title="ui.profile.switch_label" title="Changer de profil">▾</button>
    `;
    document.body.appendChild(this.pill);

    this.dropdown = document.createElement('div');
    this.dropdown.id = 'profile-dropdown';
    document.body.appendChild(this.dropdown);

    this.modal = document.createElement('div');
    this.modal.id = 'profile-modal';
    // v0.8.0 COPPA/RGPD-K : DOB optionnelle, déverrouillée par consentement parental.
    this.modal.innerHTML = `
      <div class="pm-card">
        <h2 id="pm-title" data-i18n="ui.profile.create_modal_title">Nouveau profil enfant</h2>
        <label data-i18n="ui.profile.create_prompt">Prénom ou pseudo</label>
        <input type="text" id="pm-name" maxlength="32" placeholder="Léo, Mia…" autocomplete="off">
        <label style="margin-top: 14px;" data-i18n="ui.consent.dob_skip_label">Date de naissance (optionnel)</label>
        <p data-i18n="ui.consent.dob_skip_hint" style="font-size: 11px; color: #888; line-height: 1.5; margin: 4px 0 8px;">
          Sans date de naissance, l'avatar utilise un niveau "général".
        </p>
        <div id="pm-dob-locked" style="display:flex;flex-direction:column;gap:6px;">
          <button id="pm-dob-unlock" data-i18n="ui.consent.dob_unlock_btn"
                  style="background:rgba(122,223,255,0.15);color:#7adfff;border:1px solid rgba(122,223,255,0.4);padding:8px 14px;border-radius:8px;cursor:pointer;font-size:13px;">
            🔓 Ajouter la date de naissance
          </button>
        </div>
        <div id="pm-dob-unlocked" style="display:none;">
          <input type="date" id="pm-dob" max="" min="">
          <p id="pm-dob-age" style="font-size: 12px; color: #7adfff; margin: 6px 0 0;"></p>
        </div>
        <div class="pm-actions">
          <button class="pm-cancel" id="pm-cancel" data-i18n="ui.common.cancel">Annuler</button>
          <button class="pm-save" id="pm-save" disabled data-i18n="ui.profile.create_btn">Créer</button>
        </div>
      </div>
    `;
    document.body.appendChild(this.modal);
    // Bornes DOB : entre il y a 18 ans et aujourd'hui
    const dobInput = this.modal.querySelector('#pm-dob');
    const today = new Date();
    const minDob = new Date(today.getFullYear() - 18, today.getMonth(), today.getDate());
    dobInput.min = minDob.toISOString().slice(0, 10);
    dobInput.max = today.toISOString().slice(0, 10);

    // v0.8.0 — Modal de consentement (créée séparément, montée à la demande)
    this.consentModal = document.createElement('div');
    this.consentModal.id = 'consent-modal';
    this.consentModal.style.cssText = 'position:fixed;inset:0;z-index:780;background:rgba(0,0,0,0.75);backdrop-filter:blur(8px);display:none;align-items:center;justify-content:center;';
    this.consentModal.innerHTML = `
      <div style="background:#131326;border:1px solid rgba(255,180,90,0.5);border-radius:18px;padding:28px;max-width:480px;color:#fff;box-shadow:0 22px 60px rgba(0,0,0,0.6);">
        <h2 data-i18n="ui.consent.dob_title" style="margin:0 0 12px;color:#ffb45a;font-size:18px;">🔐 Consentement parental requis</h2>
        <p data-i18n="ui.consent.dob_body" style="font-size:13px;color:#ccc;line-height:1.6;margin:0 0 14px;"></p>
        <label style="display:flex;gap:10px;align-items:flex-start;cursor:pointer;font-size:13px;color:#ddd;line-height:1.5;margin-bottom:14px;">
          <input type="checkbox" id="consent-checkbox" style="margin-top:3px;flex-shrink:0;">
          <span data-i18n="ui.consent.dob_checkbox">Je suis le parent ou tuteur légal…</span>
        </label>
        <p id="consent-pwd-hint" style="display:none;font-size:11px;color:#888;margin:0 0 4px;" data-i18n="ui.consent.dob_consent_pwd_required">Saisis le mot de passe parent.</p>
        <input type="password" id="consent-pwd" style="display:none;width:100%;background:rgba(0,0,0,0.5);color:#fff;border:1px solid rgba(255,255,255,0.15);border-radius:8px;padding:8px 12px;font-size:13px;box-sizing:border-box;margin-bottom:10px;">
        <div id="consent-err" style="color:#ff8888;font-size:11px;margin:4px 0 0;min-height:14px;"></div>
        <div style="display:flex;gap:8px;margin-top:16px;justify-content:flex-end;">
          <button id="consent-cancel" data-i18n="ui.common.cancel"
                  style="background:transparent;color:#888;border:1px solid rgba(255,255,255,0.15);padding:8px 16px;border-radius:8px;cursor:pointer;font-size:13px;">Annuler</button>
          <button id="consent-ok" disabled data-i18n="ui.consent.dob_consent_btn"
                  style="background:#ffb45a;color:#0a0a14;border:0;padding:8px 16px;border-radius:8px;cursor:pointer;font-weight:700;font-size:13px;">Donner mon consentement</button>
        </div>
      </div>
    `;
    document.body.appendChild(this.consentModal);
  }
  _wireEvents() {
    this.pill.querySelector('#pf-toggle').addEventListener('click', (e) => {
      e.stopPropagation();
      this.dropdown.classList.toggle('open');
      if (this.dropdown.classList.contains('open')) this._renderDropdown();
    });
    this.pill.querySelector('#pf-name').addEventListener('click', () => {
      this.dropdown.classList.toggle('open');
      if (this.dropdown.classList.contains('open')) this._renderDropdown();
    });
    document.addEventListener('click', (e) => {
      if (!this.dropdown.contains(e.target) && !this.pill.contains(e.target)) {
        this.dropdown.classList.remove('open');
      }
    });

    // v0.5.9 — Permission "switch-profile" via helper centralisé (capture phase).
    this.pill.addEventListener('click', (e) => {
      if (!Permissions.can('switch-profile')) {
        e.stopPropagation();
        this.dropdown.classList.remove('open');
        Permissions.showDeniedMessage();
      }
    }, true);

    const nameInput = this.modal.querySelector('#pm-name');
    const dobInput = this.modal.querySelector('#pm-dob');
    const ageHint = this.modal.querySelector('#pm-dob-age');
    const saveBtn = this.modal.querySelector('#pm-save');
    // v0.8.0 — DOB optionnelle : Save activé dès que name est rempli
    // v0.8.2 — Message DOB hors range plus explicite (i18n 6 langues) + clamp auto
    //          (l'enfant/parent peut taper une date hors min/max manuellement, on rectifie)
    const _t = (key, fb, vars) => {
      if (typeof window !== 'undefined' && window.__t) {
        let s = window.__t(key) || fb || key;
        if (vars) for (const k in vars) s = s.replace(`{{${k}}}`, vars[k]);
        return s;
      }
      let s = fb || key;
      if (vars) for (const k in vars) s = s.replace(`{{${k}}}`, vars[k]);
      return s;
    };
    const validate = () => {
      const nameOK = nameInput.value.trim().length >= 1;
      let dobInRange = true;
      if (dobInput.value) {
        try {
          const dob = new Date(dobInput.value);
          const now = new Date();
          let age = now.getFullYear() - dob.getFullYear();
          const m = now.getMonth() - dob.getMonth();
          if (m < 0 || (m === 0 && now.getDate() < dob.getDate())) age--;
          if (age >= 0 && age <= 18) {
            ageHint.textContent = _t('ui.profile.dob_age_ok', '→ {{age}} ans', { age });
            ageHint.style.color = '#7adfff';
            dobInRange = true;
          } else {
            ageHint.textContent = _t('ui.profile.dob_age_out_of_range', "⚠️ L'âge doit être entre 0 et 18 ans");
            ageHint.style.color = '#ffb45a';
            dobInRange = false;
          }
        } catch (_) { ageHint.textContent = ''; }
      } else { ageHint.textContent = ''; }
      saveBtn.disabled = !(nameOK && dobInRange);
    };
    // v0.8.2 — Clamp auto si user tape une date hors min/max (manual entry bypass picker)
    const clampDob = () => {
      if (!dobInput.value) return;
      if (dobInput.min && dobInput.value < dobInput.min) {
        dobInput.value = dobInput.min;
      } else if (dobInput.max && dobInput.value > dobInput.max) {
        dobInput.value = dobInput.max;
      }
    };
    nameInput.addEventListener('input', validate);
    dobInput.addEventListener('input', () => { clampDob(); validate(); });
    dobInput.addEventListener('change', () => { clampDob(); validate(); });
    dobInput.addEventListener('blur', () => { clampDob(); validate(); });

    // v0.8.0 — Wire le déverrouillage DOB via modal consentement
    const dobLocked = this.modal.querySelector('#pm-dob-locked');
    const dobUnlocked = this.modal.querySelector('#pm-dob-unlocked');
    const unlockBtn = this.modal.querySelector('#pm-dob-unlock');
    unlockBtn.addEventListener('click', async () => {
      const ok = await this._requestDobConsent();
      if (ok) {
        dobLocked.style.display = 'none';
        dobUnlocked.style.display = '';
        dobInput.focus();
        // Log audit (consentement déjà recordé dans _requestDobConsent)
      }
    });
    nameInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !saveBtn.disabled) saveBtn.click();
      if (e.key === 'Escape') this._closeModal();
    });
    this.modal.querySelector('#pm-cancel').addEventListener('click', () => this._closeModal());
    saveBtn.addEventListener('click', () => {
      if (!Permissions.can('create-profile')) {
        Permissions.showDeniedMessage();
        this._closeModal();
        return;
      }
      const p = this.mgr.create(nameInput.value.trim(), { dob: dobInput.value || null });
      this._closeModal();
    });
    this.modal.addEventListener('click', (e) => {
      if (e.target === this.modal) this._closeModal();
    });

    bus.on('profile.changed', () => this._renderPill());
    bus.on('profile.created', () => { this._renderPill(); this._renderDropdown(); });
    bus.on('profile.removed', () => this._renderDropdown());
    // v0.7.12 — Re-render au switch de locale (nom "Invité" → "Guest" / etc.)
    bus.on('locale.changed', () => {
      this._renderPill();
      this._renderDropdown();
      // Re-applique data-i18n-title sur la pill
      this.pill.querySelectorAll('[data-i18n-title]').forEach(el => {
        if (window.__t) el.title = window.__t(el.dataset.i18nTitle);
      });
    });
    // v0.5.9 — re-render dropdown quand une permission change (afin que les boutons
    // create/delete apparaissent/disparaissent en temps réel).
    bus.on('parental.permission.changed', () => {
      if (this.dropdown.classList.contains('open')) this._renderDropdown();
    });
  }
  _renderPill() {
    const p = this.mgr.active;
    const nameEl = this.pill.querySelector('#pf-name');
    if (!p) { nameEl.textContent = '—'; return; }
    const bday = this.mgr.isBirthdayToday();
    // v0.7.12 — Traduit le nom par défaut "Invité" (ou équivalents) selon la locale active.
    // Le profil legacy stocké en localStorage peut avoir "Invité" comme nom — on le détecte.
    const DEFAULT_NAMES = ['Invité', 'Guest', 'Invitado', 'Convidado', 'Gast', 'Ospite'];
    let displayName = p.name;
    if (DEFAULT_NAMES.includes(p.name) && typeof window !== 'undefined' && window.__t) {
      displayName = window.__t('ui.profile.default_name');
    }
    nameEl.textContent = (bday ? '🎂 ' : '') + displayName;
    nameEl.title = bday ? `🎂 ${displayName}` : '';
  }
  _renderDropdown() {
    const list = this.mgr.list();
    const activeId = this.mgr.activeId;
    let html = '';
    list.forEach(p => {
      const isActive = p.id === activeId;
      html += `<div class="pf-list-item ${isActive ? 'active' : ''}" data-id="${p.id}">
        <span class="pf-icon">${_initials(p.name)}</span>
        <span>${this._escape(p.name)}</span>
        ${list.length > 1 ? `<button class="pf-remove" data-rid="${p.id}" title="Supprimer">×</button>` : ''}
      </div>`;
    });
    html += '<div class="pf-divider"></div>';
    html += `<div class="pf-action-row" id="pf-new">＋ Nouveau profil</div>`;
    this.dropdown.innerHTML = html;
    this.dropdown.querySelectorAll('.pf-list-item').forEach(el => {
      el.addEventListener('click', (e) => {
        if (e.target.closest('.pf-remove')) return;
        // v0.5.9 — switch-profile permission guard
        if (!Permissions.can('switch-profile')) {
          e.stopPropagation();
          Permissions.showDeniedMessage();
          return;
        }
        this.mgr.setActive(el.dataset.id);
        this.dropdown.classList.remove('open');
      });
    });
    this.dropdown.querySelectorAll('.pf-remove').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        // v0.5.9 — delete-profile permission guard
        if (!Permissions.can('delete-profile')) {
          Permissions.showDeniedMessage();
          return;
        }
        const id = btn.dataset.rid;
        const p = this.mgr.list().find(x => x.id === id);
        if (p && confirm(`Supprimer le profil "${p.name}" ?`)) {
          this.mgr.remove(id);
        }
      });
    });
    // v0.5.9 — Hide "+ Nouveau profil" et "×" supprimer en mode kid si perm OFF
    const newBtn = this.dropdown.querySelector('#pf-new');
    const newAllowed = Permissions.can('create-profile');
    if (!newAllowed) {
      newBtn.style.display = 'none';
    } else {
      newBtn.style.display = '';
      newBtn.addEventListener('click', () => {
        this.dropdown.classList.remove('open');
        this._openModal();
      });
    }
    // Hide delete buttons aussi si perm delete OFF
    if (!Permissions.can('delete-profile')) {
      this.dropdown.querySelectorAll('.pf-remove').forEach(b => { b.style.display = 'none'; });
    }
  }
  _openModal() {
    this.modal.querySelector('#pm-name').value = '';
    this.modal.querySelector('#pm-dob').value = '';
    this.modal.querySelector('#pm-dob-age').textContent = '';
    this.modal.querySelector('#pm-save').disabled = true;
    // v0.8.0 — Reset DOB lock UI à chaque ouverture (re-demande consent à chaque profil)
    this.modal.querySelector('#pm-dob-locked').style.display = '';
    this.modal.querySelector('#pm-dob-unlocked').style.display = 'none';
    this.modal.classList.add('open');
    setTimeout(() => this.modal.querySelector('#pm-name').focus(), 50);
  }
  _closeModal() { this.modal.classList.remove('open'); }
  /**
   * v0.8.0 — COPPA/RGPD-K : demande consentement parental avant de débloquer la DOB.
   * Retourne true si consentement donné + log audit. False sinon.
   */
  async _requestDobConsent() {
    return new Promise((resolve) => {
      const m = this.consentModal;
      const cb = m.querySelector('#consent-checkbox');
      const okBtn = m.querySelector('#consent-ok');
      const cancelBtn = m.querySelector('#consent-cancel');
      const pwdInput = m.querySelector('#consent-pwd');
      const pwdHint = m.querySelector('#consent-pwd-hint');
      const err = m.querySelector('#consent-err');
      cb.checked = false; okBtn.disabled = true;
      err.textContent = ''; pwdInput.value = '';
      const needPwd = ParentLock.isPasswordSet();
      pwdInput.style.display = needPwd ? '' : 'none';
      pwdHint.style.display = needPwd ? '' : 'none';
      m.style.display = 'flex';
      const update = () => { okBtn.disabled = !cb.checked || (needPwd && pwdInput.value.length < 4); };
      cb.onchange = update;
      pwdInput.oninput = update;
      const close = (result) => {
        m.style.display = 'none';
        cb.onchange = null; pwdInput.oninput = null;
        okBtn.onclick = null; cancelBtn.onclick = null;
        resolve(result);
      };
      cancelBtn.onclick = () => close(false);
      okBtn.onclick = async () => {
        if (needPwd) {
          const ok = await ParentLock.verifyPassword(pwdInput.value);
          if (!ok) {
            err.textContent = (window.__t && window.__t('ui.parent.pwd_incorrect')) || '❌';
            pwdInput.value = '';
            pwdInput.focus();
            update();
            return;
          }
        }
        // Log audit consentement
        ConsentLog.record('dob_collection', {
          meta: { ui_path: 'profile_create_modal', pwd_verified: needPwd },
        });
        close(true);
      };
    });
  }
  _escape(s) { return String(s).replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'})[c]); }
}

export function mountProfileManager() {
  const mgr = new ProfileManager();
  const ui = new ProfileUI(mgr);
  if (typeof window !== 'undefined') {
    window.__profiles = mgr;
    window.__profileUI = ui;
  }
  return mgr;
}
