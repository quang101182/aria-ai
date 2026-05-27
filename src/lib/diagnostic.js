/**
 * Diagnostic initial (Sprint 3B v0.6.4) — modale plein écran qui se déclenche
 * au premier activate d'un profil avec DOB sans diagnostic déjà fait.
 *
 * Validé vote 3-LLM 14/05 : 6-8 questions, 3 min max, format adapté à l'âge
 * (oral+images <6 ans, QCM rapide >11 ans).
 *
 * Stockage : localStorage `projeteduc.diag.{profile_id}.done = "1"`.
 * Le résultat seed les valeurs mastery initiales via POST /api/diagnostic/seed.
 *
 * UX :
 * - 1 question à la fois, plein écran centré
 * - 3 cards de réponse en grand (bouton tactile-friendly)
 * - Feedback léger (correct/incorrect) avec bulle avatar
 * - Possibilité de "passer" (skip toute la matière)
 * - Bouton "Quitter" en haut-droite (parent peut décider de skip)
 */
import { bus } from './status_bus.js';

const STYLE_ID = '__diagnostic_styles';
const STYLE_CSS = `
  #diagnostic-overlay {
    position: fixed; inset: 0;
    z-index: 380; display: none;
    background: linear-gradient(135deg, #0a0a14 0%, #1a1a2e 100%);
    align-items: center; justify-content: center;
    font-family: 'Baloo 2', 'Quicksand', system-ui, sans-serif;
    color: #fff;
  }
  #diagnostic-overlay.open { display: flex; }
  .diag-card {
    background: rgba(255,255,255,0.04);
    border: 1px solid rgba(122,223,255,0.25);
    border-radius: 24px;
    padding: 36px 48px;
    width: min(680px, 92vw);
    max-height: 86vh; overflow-y: auto;
    box-shadow: 0 30px 80px rgba(0,0,0,0.55);
    text-align: center;
  }
  .diag-close {
    position: absolute; top: 20px; right: 20px;
    width: 44px; height: 44px; border-radius: 50%;
    background: rgba(255,255,255,0.08); color: #aaa; border: 0;
    cursor: pointer; font-size: 20px;
  }
  .diag-close:hover { background: rgba(255,107,107,0.4); color: #fff; }
  .diag-step { font-size: 12px; color: #7adfff; letter-spacing: 1.2px; text-transform: uppercase; margin-bottom: 8px; }
  .diag-progress {
    height: 4px; background: rgba(255,255,255,0.08); border-radius: 2px;
    overflow: hidden; margin: 0 0 24px;
  }
  .diag-progress > div {
    height: 100%; background: linear-gradient(90deg, #7adfff, #ffd84a);
    transition: width 0.3s;
  }
  .diag-intro h1 { font-size: 26px; margin: 0 0 14px; color: #7adfff; }
  .diag-intro p { font-size: 16px; color: #ccc; line-height: 1.5; margin: 0 0 24px; }
  .diag-prompt { font-size: 24px; font-weight: 700; margin: 18px 0 28px; line-height: 1.3; }
  .diag-choices { display: grid; grid-template-columns: 1fr; gap: 14px; max-width: 460px; margin: 0 auto; }
  @media (min-width: 480px) { .diag-choices.choices-3 { grid-template-columns: 1fr 1fr 1fr; } }
  .diag-choice {
    background: rgba(255,255,255,0.06); border: 2px solid rgba(255,255,255,0.12);
    color: #fff; padding: 22px 16px; border-radius: 16px;
    font-size: 20px; font-weight: 600; cursor: pointer;
    transition: all 0.2s;
  }
  .diag-choice:hover { background: rgba(122,223,255,0.12); border-color: #7adfff; transform: translateY(-2px); }
  .diag-choice.correct { background: rgba(92,184,92,0.35); border-color: #5cb85c; }
  .diag-choice.wrong { background: rgba(255,107,107,0.35); border-color: #ff6b6b; }
  .diag-actions { display: flex; justify-content: center; gap: 12px; margin-top: 28px; }
  .diag-skip {
    background: rgba(255,255,255,0.04); color: #888;
    border: 1px solid rgba(255,255,255,0.1); padding: 10px 20px;
    border-radius: 999px; cursor: pointer; font-size: 13px;
  }
  .diag-skip:hover { background: rgba(255,255,255,0.08); color: #ccc; }
  .diag-cta {
    background: linear-gradient(135deg, #7adfff, #5273ff); color: #0a0a14;
    border: 0; padding: 14px 32px; border-radius: 999px;
    cursor: pointer; font-size: 16px; font-weight: 700;
  }
  .diag-cta:hover { transform: scale(1.04); }
  .diag-summary { text-align: left; font-size: 14px; color: #ccc; margin-top: 18px; line-height: 1.6; }
  .diag-summary strong { color: #7adfff; }
`;

function _ageBand(age) {
  if (age == null) return 'primary_high';  // défaut neutre si pas de DOB
  if (age <= 5) return 'early';
  if (age <= 8) return 'primary_low';
  if (age <= 11) return 'primary_high';
  if (age <= 14) return 'middle';
  return 'high';
}

class DiagnosticOverlay {
  constructor() {
    this._installStyles();
    this._build();
    this._wire();
    this._pool = null;
    this._state = null;
  }

  _installStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement('style');
    s.id = STYLE_ID; s.textContent = STYLE_CSS;
    document.head.appendChild(s);
  }

  _build() {
    this.root = document.createElement('div');
    this.root.id = 'diagnostic-overlay';
    this.root.innerHTML = `
      <button class="diag-close" id="diag-close" aria-label="Quitter">✕</button>
      <div class="diag-card" id="diag-card"></div>
    `;
    document.body.appendChild(this.root);
  }

  _wire() {
    this.root.querySelector('#diag-close').addEventListener('click', () => this.close({ skipped: true }));
  }

  async _loadPool() {
    if (this._pool) return this._pool;
    const r = await fetch('/data/diagnostic/initial.json');
    if (!r.ok) throw new Error('diagnostic pool load HTTP ' + r.status);
    this._pool = await r.json();
    return this._pool;
  }

  /**
   * Lance le diagnostic pour le profil actif. Marque comme done à la fin.
   * @param {object} profile - Profil enfant {id, name, dob, mentalAgeOverride, ...}
   */
  async start(profile) {
    if (!profile || !profile.id) return;
    // Skip si déjà fait
    try {
      if (localStorage.getItem('projeteduc.diag.' + profile.id + '.done') === '1') return;
    } catch (_) {}
    const pool = await this._loadPool();
    const age = (typeof profile.mentalAgeOverride === 'number') ? profile.mentalAgeOverride
                                                                  : this._calcAge(profile.dob);
    const band = _ageBand(age);
    const bandData = pool.bands[band];
    if (!bandData) return;
    // Prend les 6 premières questions par défaut
    const questions = bandData.questions.slice(0, 6);
    this._state = {
      profile, band, age, questions,
      results: [],     // [{question_id, choice, correct, skill_target, subject}, ...]
      currentIdx: -1,  // -1 = intro
      intro: bandData.intro, outro: bandData.outro,
    };
    this.root.classList.add('open');
    this._renderIntro();
    bus.emit('diagnostic.start', { profile_id: profile.id, band, age });
  }

  _calcAge(dob) {
    if (!dob) return null;
    try {
      const d = new Date(dob);
      const now = new Date();
      let a = now.getFullYear() - d.getFullYear();
      const m = now.getMonth() - d.getMonth();
      if (m < 0 || (m === 0 && now.getDate() < d.getDate())) a--;
      return a;
    } catch (_) { return null; }
  }

  _renderIntro() {
    const card = this.root.querySelector('#diag-card');
    card.innerHTML = `
      <div class="diag-intro">
        <h1>👋 Bienvenue ${this._state.profile.name || ''} !</h1>
        <p>${this._state.intro}</p>
        <p style="font-size:13px;color:#888;">Tu peux passer une question si tu ne sais pas. Aucune mauvaise réponse n'est grave, c'est juste pour bien te connaître.</p>
        <div class="diag-actions">
          <button class="diag-skip" id="diag-btn-skip-all">Passer tout</button>
          <button class="diag-cta" id="diag-btn-start">C'est parti !</button>
        </div>
      </div>
    `;
    card.querySelector('#diag-btn-start').addEventListener('click', () => this._nextQuestion());
    card.querySelector('#diag-btn-skip-all').addEventListener('click', () => this.close({ skipped: true }));
  }

  _nextQuestion() {
    this._state.currentIdx += 1;
    if (this._state.currentIdx >= this._state.questions.length) {
      this._renderOutro();
      return;
    }
    const q = this._state.questions[this._state.currentIdx];
    const card = this.root.querySelector('#diag-card');
    const total = this._state.questions.length;
    const pct = Math.round(((this._state.currentIdx) / total) * 100);
    const choicesHtml = q.choices.map((c, i) => `<button class="diag-choice" data-idx="${i}" data-choice="${this._escape(c)}">${this._escape(c)}</button>`).join('');
    card.innerHTML = `
      <div class="diag-step">Question ${this._state.currentIdx + 1} / ${total} · ${q.subject}</div>
      <div class="diag-progress"><div style="width:${pct}%"></div></div>
      <div class="diag-prompt">${this._escape(q.prompt)}</div>
      <div class="diag-choices ${q.choices.length === 3 ? 'choices-3' : ''}">${choicesHtml}</div>
      <div class="diag-actions">
        <button class="diag-skip" id="diag-btn-skip">Passer cette question</button>
      </div>
    `;
    card.querySelectorAll('.diag-choice').forEach(btn => {
      btn.addEventListener('click', (e) => this._handleAnswer(q, btn.dataset.choice, btn));
    });
    card.querySelector('#diag-btn-skip').addEventListener('click', () => {
      this._state.results.push({ question_id: q.id, choice: null, correct: null,
                                 skill_target: q.skill_target, subject: q.subject });
      this._nextQuestion();
    });
    bus.emit('diagnostic.question', { idx: this._state.currentIdx + 1, total, subject: q.subject });
  }

  _handleAnswer(q, choice, btn) {
    const correct = (String(choice).toLowerCase() === String(q.answer).toLowerCase());
    this._state.results.push({
      question_id: q.id, choice, correct,
      skill_target: q.skill_target, subject: q.subject,
    });
    // Feedback visuel
    if (correct) {
      btn.classList.add('correct');
      bus.emit('avatar.celebrating', { duration: 900 });
    } else {
      btn.classList.add('wrong');
      bus.emit('avatar.confused', { duration: 700 });
      // Met aussi en évidence la bonne réponse
      const correctBtn = Array.from(this.root.querySelectorAll('.diag-choice'))
        .find(b => b.dataset.choice && b.dataset.choice.toLowerCase() === String(q.answer).toLowerCase());
      if (correctBtn) correctBtn.classList.add('correct');
    }
    // Désactive tous les choix
    this.root.querySelectorAll('.diag-choice').forEach(b => { b.style.pointerEvents = 'none'; });
    setTimeout(() => this._nextQuestion(), 900);
  }

  _renderOutro() {
    const card = this.root.querySelector('#diag-card');
    const r = this._state.results;
    const answered = r.filter(x => x.correct !== null);
    const correctCount = r.filter(x => x.correct === true).length;
    const subjectStats = {};
    r.forEach(x => {
      if (x.correct === null) return;
      const s = x.subject;
      if (!subjectStats[s]) subjectStats[s] = { correct: 0, total: 0 };
      subjectStats[s].total += 1;
      if (x.correct) subjectStats[s].correct += 1;
    });
    const subjectsHtml = Object.entries(subjectStats).map(([s, st]) =>
      `<li><strong>${s}</strong> : ${st.correct}/${st.total}</li>`).join('');
    card.innerHTML = `
      <div class="diag-intro">
        <h1>🎉 ${this._state.outro}</h1>
        <p>Tu as répondu à ${answered.length} questions, ${correctCount} bonnes réponses.</p>
        ${subjectsHtml ? `<ul class="diag-summary">${subjectsHtml}</ul>` : ''}
        <div class="diag-actions">
          <button class="diag-cta" id="diag-btn-finish">Commencer à apprendre !</button>
        </div>
      </div>
    `;
    card.querySelector('#diag-btn-finish').addEventListener('click', () => this._submitAndClose());
  }

  async _submitAndClose() {
    // Calcule mastery initial par skill : succès = 0.6, échec = 0.2, skip = ignore
    const masteryPayload = [];
    for (const r of this._state.results) {
      if (!r.skill_target || r.correct === null) continue;
      masteryPayload.push({
        subject: 'maths',  // V0 : mapping skill_target → maths uniquement (skill_tree existant)
        skill_id: r.skill_target,
        mastery: r.correct ? 0.6 : 0.2,
      });
    }
    if (masteryPayload.length) {
      try {
        await fetch('/api/diagnostic/seed', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ profile_id: this._state.profile.id, results: masteryPayload }),
        });
      } catch (e) {
        console.warn('[diag] seed err:', e);
      }
    }
    try { localStorage.setItem('projeteduc.diag.' + this._state.profile.id + '.done', '1'); } catch (_) {}
    bus.emit('diagnostic.complete', {
      profile_id: this._state.profile.id,
      total: this._state.results.length,
      answered: this._state.results.filter(x => x.correct !== null).length,
      correct: this._state.results.filter(x => x.correct === true).length,
    });
    bus.emit('avatar.amazed', { duration: 1500 });
    setTimeout(() => bus.emit('avatar.celebrating', { duration: 2500 }), 600);
    this.close({ skipped: false });
  }

  close(opts = {}) {
    this.root.classList.remove('open');
    if (opts.skipped && this._state && this._state.profile) {
      // Marque skip pour ne pas reproposer (parent peut relancer manuellement via drawer)
      try { localStorage.setItem('projeteduc.diag.' + this._state.profile.id + '.done', '1'); } catch (_) {}
    }
  }

  _escape(s) { return String(s).replace(/[<>&"']/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'})[c]); }
}

export function mountDiagnostic() {
  const d = new DiagnosticOverlay();
  if (typeof window !== 'undefined') window.__diagnostic = d;
  return d;
}
