"""ProjetEduc — Serveur HTTP local (POC).
Licensed under AGPL-3.0 — see LICENSE.
Stack : TalkingHead.js (MIT) + Piper TTS (MIT) + faster-whisper (MIT) + Three.js (MIT) + Ollama (MIT).

Serveur HTTP local pour ProjetEduc.

Routes :
  GET  /                            → fichiers statiques (src/, assets/, vendor/)
  GET  /api/avatars                 → liste JSON des avatars GLB dispos
  GET  /api/voices                  → liste JSON des voix Piper dispos
  POST /api/tts  {text, voice}      → WAV via Piper
  POST /api/stt  audio binary       → JSON transcription via faster-whisper
  POST /api/chat {messages, profile_id, locale, avatar_name}
                                    → SSE stream Ollama Qwen 2.5 7B (LLM live + tools + safety)

Default port: 9100 (override via env PROJETEDUC_PORT).
"""
import http.client
import http.server
import socketserver
import os
import shutil
import sys
import json
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

# Modules ProjetEduc (Phase 3 LLM live)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import memory_facts  # noqa: E402
import safety  # noqa: E402
import tools_education  # noqa: E402
import age_bands  # noqa: E402 — v0.6.0 Sprint 1 (DOB → adaptation pédagogique)
import session_log  # noqa: E402 — v0.6.1 Sprint 2A (historique sessions par profil)
import skill_tree  # noqa: E402 — v0.6.2 Sprint 3A (skill tree par matière)
import adaptive  # noqa: E402 — v0.6.6 Sprint 3C (adaptive learning rules)
import lesson_plan  # noqa: E402 — v0.6.7 Sprint 3D (plan de leçon template)
import cloud_stats  # noqa: E402 — v0.7.5 Sprint 6 (compteur cloud LLM par profil)
import cloud_budget  # noqa: E402 — v0.7.6 Sprint 6 (limite dépenses cloud)
import meta_router  # noqa: E402 — v0.8.25 manuel utilisateur vivant (capacités, config, comment-faire)
# Architecture v0.5.2 — couche LLM abstraite (Phase 1 refacto)
from llm import get_default_router, OllamaProvider, AnthropicProvider, OpenAIProvider, MistralProvider, estimate_cost_usd  # noqa: E402
from llm.provider import ChatOptions  # noqa: E402

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

PORT = int(os.getenv("PROJETEDUC_PORT", "9100"))
ROOT = Path(__file__).resolve().parent.parent

# Piper TTS — overridable via env vars PIPER_EXE and PIPER_MODELS_DIR.
# Install Piper from https://github.com/rhasspy/piper and point PIPER_MODELS_DIR
# to a folder containing the .onnx voice models (defaults to <project>/vendor/piper-voices/).
PIPER_EXE = Path(os.getenv("PIPER_EXE") or (shutil.which("piper") or "piper"))
PIPER_MODELS_DIR = Path(os.getenv("PIPER_MODELS_DIR", str(ROOT / "vendor" / "piper-voices")))

# Ollama (local LLM) — config DEFAULT_LLM dans llm.router
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "localhost")
OLLAMA_PORT = int(os.getenv("OLLAMA_PORT", "11434"))
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")  # 7b par défaut pour cibler PCs modestes (14b trop lourd)

# Singleton LLM router — init au 1er appel (auto-register 'local' OllamaProvider)
_llm_router = None
def get_llm_router():
    global _llm_router
    if _llm_router is None:
        _llm_router = get_default_router()
        # Override le provider 'local' avec la config locale (host/port/model du serveur)
        _llm_router.register("local", OllamaProvider(host=OLLAMA_HOST, port=OLLAMA_PORT, model=OLLAMA_MODEL))
    return _llm_router

VOICE_MAP = {
    "fr-siwis":  PIPER_MODELS_DIR / "fr_FR-siwis-medium.onnx",
    "fr-upmc":   PIPER_MODELS_DIR / "fr_FR-upmc-medium.onnx",
    "fr-mls":    PIPER_MODELS_DIR / "fr_FR-mls-medium.onnx",
    "fr-tom":    PIPER_MODELS_DIR / "fr_FR-tom-medium.onnx",
    "fr-gilles": PIPER_MODELS_DIR / "fr_FR-gilles-low.onnx",
    "en-lessac": PIPER_MODELS_DIR / "en_US-lessac-medium.onnx",
    "es-sharvard": PIPER_MODELS_DIR / "es_ES-sharvard-medium.onnx",
    # v0.7.11 — Voix téléchargées 15/05 pour chantier i18n complet
    "pt-faber":    PIPER_MODELS_DIR / "pt_BR-faber-medium.onnx",
    "de-thorsten": PIPER_MODELS_DIR / "de_DE-thorsten-medium.onnx",
    "it-paola":    PIPER_MODELS_DIR / "it_IT-paola-medium.onnx",
}

PERSONA_VOICE = {
    "brunette":   "fr-siwis",
    "avaturn":    "fr-upmc",
    "mpfb":       "fr-mls",     # v0.7.10 — voix féminine (mpfb visuel = femme queue-de-cheval, correction author 14/05)
    "avatarsdk":  "fr-gilles",
    "vroid":      "fr-mls",
}

# v0.5.6 — vitesse voix par défaut par avatar (par défaut 1.0 = normal).
# Le front résout speed effective = profile.voiceSpeeds[avatar] ?? PERSONA_DEFAULT_SPEED[avatar] ?? 1.0
# Backend reçoit `speed` via /api/tts body (clamp 0.6-1.6). Mappé sur Piper length_scale = 1.0 / speed.
PERSONA_DEFAULT_SPEED = {
    "brunette":   1.0,
    "avaturn":    1.0,
    "mpfb":       1.0,
    "avatarsdk":  1.0,
    "vroid":      1.0,
}

# Prenom par defaut de chaque avatar (utilise par l'IA pour se presenter).
# L'utilisateur peut renommer via Settings -> Avatars (override localStorage cote front).
PERSONA_DEFAULT_NAME = {
    "brunette":   "Aria",
    "avaturn":    "Mia",
    "mpfb":       "Léa",       # v0.7.10 — visuel = femme queue-de-cheval, "Leo" était incohérent (correction author 14/05)
    "avatarsdk":  "Theo",
    "vroid":      "Yuki",
}

def _map_expression_to_skill(expr: str) -> str | None:
    """v0.6.3 — Heuristique mapping expression maths → skill_id du skill_tree.
    Permet de tracker la mastery par skill quand le LLM appelle check_math.
    """
    if not expr:
        return None
    import re as _re
    e = expr.replace(' ', '').lower()
    # Additions
    m = _re.match(r"^(\d+)\+(\d+)$", e)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        s = a + b
        if s <= 10: return "add_simple"
        if s <= 20: return "add_20"
        return "add_20"  # plus haut → toujours add_20 (pas de skill 100+ dans skill_tree v1)
    # Soustractions
    m = _re.match(r"^(\d+)-(\d+)$", e)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a <= 10: return "sub_simple"
        if a <= 100: return "sub_100"
        return "sub_100"
    # Multiplications
    m = _re.match(r"^(\d+)[x*×](\d+)$", e)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if a in (2, 5, 10) or b in (2, 5, 10):
            return "mult_tables_2_5_10"
        return "mult_tables_all"
    # Divisions
    m = _re.match(r"^(\d+)[/÷](\d+)$", e)
    if m:
        return "division_basic"
    # Fractions et autres → équations simples
    if "/" in e and not _re.match(r"^\d+/\d+$", e):
        return "fractions_intro"
    return None


def normalize_for_tts(text: str) -> str:
    """Nettoie le texte pour Piper TTS : evite que les ponctuations soient lues litteralement."""
    if not text:
        return text
    # Ellipses horizontales lues comme "trois points" par siwis-medium
    text = text.replace("\u2026", ", ")   # … (horizontal ellipsis)
    text = text.replace("...", ", ")      # ... (3 dots ASCII)
    # Apostrophes courbes -> droites (siwis preference)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    # Tirets cadratin / demi-cadratin -> espace
    text = text.replace("\u2014", " ").replace("\u2013", " ")
    # Multi-espaces
    while "  " in text:
        text = text.replace("  ", " ")
    return text.strip()


# ============================================================
# STT — faster-whisper small INT8 CPU (port pattern Halo stt.py)
# ============================================================
_WHISPER_MODEL = None

STT_HALLU_PATTERNS = (
    "sous-titres realises par",
    "sous-titrage realise par",
    "abonnez-vous",
    "merci d'avoir regarde",
    "thank you for watching",
    "subtitles by",
    "amara.org",
    "radio-canada",
)

def _stt_is_hallu(text: str) -> bool:
    if not text: return True
    t = text.strip().lower().rstrip(".!?")
    if not t: return True
    for p in STT_HALLU_PATTERNS:
        if p in t: return True
    for c in text:
        cp = ord(c)
        if (0x3000 <= cp <= 0x9FFF) or (0xAC00 <= cp <= 0xD7AF):
            return True
    return False

def _load_whisper():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    from faster_whisper import WhisperModel
    t0 = time.time()
    sys.stderr.write("[whisper] loading Systran/faster-whisper-small (1ere fois ~5-30s + DL ~250MB si absent)\n")
    _WHISPER_MODEL = WhisperModel("Systran/faster-whisper-small", device="cpu", compute_type="int8")
    sys.stderr.write(f"[whisper] loaded in {(time.time()-t0)*1000:.0f}ms\n")
    return _WHISPER_MODEL

def whisper_transcribe(audio_path: str, language: str = "fr") -> dict:
    """Transcrit un fichier audio (WebM/WAV/MP3/...) → {text, language, duration_s}."""
    model = _load_whisper()
    t0 = time.time()
    segments, info = model.transcribe(
        audio_path,
        language=language if language != "auto" else None,
        beam_size=1,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
    )
    text = "".join(s.text for s in segments).strip()
    is_hallu = _stt_is_hallu(text)
    dur = (time.time() - t0) * 1000
    sys.stderr.write(f"[whisper] lang={info.language} audio_dur={info.duration:.1f}s transcribe={dur:.0f}ms hallu={is_hallu} text=\"{text[:80]}\"\n")
    return {
        "text": "" if is_hallu else text,
        "language": info.language,
        "duration_s": info.duration,
        "is_hallu": is_hallu,
        "elapsed_ms": int(dur),
    }


_PIPER_VOICES_CACHE: dict = {}

def _load_piper_voice(voice: str):
    """Lazy-load PiperVoice (cache memoire). Pattern Jarvis _ensure_piper_voice."""
    if voice in _PIPER_VOICES_CACHE:
        return _PIPER_VOICES_CACHE[voice]
    if voice not in VOICE_MAP:
        raise ValueError(f"voix inconnue: {voice}")
    model_path = VOICE_MAP[voice]
    if not model_path.exists():
        raise FileNotFoundError(f"modele manquant: {model_path}")
    from piper import PiperVoice
    t0 = time.time()
    pv = PiperVoice.load(str(model_path))
    _PIPER_VOICES_CACHE[voice] = pv
    sys.stderr.write(f"[piper-load] {voice} loaded in {(time.time()-t0)*1000:.0f}ms\n")
    return pv


def _apply_volume(arr, vol: float):
    """Pattern Jarvis _apply_settings_volume (jarvis_backend.py:14767-14781).
    vol < 1.0 = scaling lineaire + clip.
    vol > 1.0 = soft-clip tanh (anti-saturation, garde nuance au-dela de 100%).
    """
    import numpy as np
    if vol < 0.999:
        return (arr.astype(np.float32) * vol).clip(-32768, 32767).astype(np.int16)
    if vol > 1.001:
        f = arr.astype(np.float32) / 32768.0
        f = np.tanh(f * vol)
        return (f * 32767).clip(-32768, 32767).astype(np.int16)
    return arr


_ALPHANUM_RE = re.compile(r"[\w]") if False else None  # placeholder, on utilise une regex inline

def piper_tts(text: str, voice: str, volume: float = 1.0, speed: float = 1.0) -> bytes:
    """TTS via lib Python piper-tts (PiperVoice.synthesize).
    v0.7.5 : retourne un WAV silencieux 100ms si le texte est vide ou ne contient
    aucun caractère prononçable après normalize (incident 14/05 19h16 : LLM tool-only
    a envoyé text="()" → Piper crash "0 chunks" → erreur 500 visible enfant).
    """
    import numpy as np
    import io
    import wave
    import re as _re
    from piper import SynthesisConfig

    text = normalize_for_tts(text)

    # v0.7.5 — guard text vide / sans caractère prononçable → WAV silencieux 100ms
    if not text or not _re.search(r"[A-Za-zÀ-ÿ\u00C0-\u017F0-9]", text):
        sys.stderr.write(f"[piper-skip] empty/symbols-only text='{text!r}' → silent WAV\n")
        sr = 22050
        silent = np.zeros(int(sr * 0.1), dtype=np.int16)
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(silent.tobytes())
        return buf.getvalue()

    pv = _load_piper_voice(voice)

    speed = max(0.6, min(1.6, float(speed) if speed else 1.0))
    syn_cfg = SynthesisConfig(length_scale=(1.0 / speed) if abs(speed - 1.0) > 0.001 else None)

    t0 = time.time()
    audio_chunks = []
    sr = 22050
    for chunk in pv.synthesize(text, syn_config=syn_cfg):
        audio_chunks.append(chunk.audio_int16_array)
        sr = chunk.sample_rate
    if not audio_chunks:
        # Garde fallback : même si Piper retourne 0 chunks sur texte « normal », on ne crash plus
        sys.stderr.write(f"[piper-warn] 0 chunks on text='{text[:80]!r}' → silent WAV\n")
        silent = np.zeros(int(sr * 0.1), dtype=np.int16)
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(silent.tobytes())
        return buf.getvalue()
    audio = np.concatenate(audio_chunks)

    # Volume scaling (pattern Jarvis)
    if abs(volume - 1.0) > 0.001:
        audio = _apply_volume(audio, volume)

    # Wrap PCM int16 en WAV
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(audio.tobytes())
    wav_bytes = buf.getvalue()

    dur = (time.time() - t0) * 1000
    sys.stderr.write(f"[piper] voice={voice} vol={volume:.2f} speed={speed:.2f} text=\"{text[:50]}\" dur={dur:.0f}ms wav={len(wav_bytes)}b @ {sr}Hz\n")
    return wav_bytes


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # CORS strict : uniquement localhost (en dev). En prod : domaine app uniquement.
        origin = self.headers.get("Origin", "")
        if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
            self.send_header('Access-Control-Allow-Origin', origin or 'http://127.0.0.1:9100')
        # Sécurité standard navigateur
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'SAMEORIGIN')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write(f"[serve {self.log_date_time_string()}] {fmt % args}\n")

    def _json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _wav(self, wav_bytes: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(wav_bytes)))
        self.end_headers()
        self.wfile.write(wav_bytes)

    def _read_body(self) -> dict:
        ln = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(ln) if ln else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        # v0.8.26 — "Mon Profil" UI : liste tous les facts memorise d'un profile.
        # Permet a l'utilisateur (parent) de voir/effacer ce qu'Aria a retenu.
        if self.path.startswith("/api/profile/") and self.path.endswith("/facts"):
            mid = self.path[len("/api/profile/"):-len("/facts")]
            pid = urllib.parse.unquote(mid).split("?")[0]
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            try:
                mem = memory_facts._load(pid)
                facts = mem.get("facts", [])
                return self._json({"profile_id": pid, "facts": facts, "total": len(facts)})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.6.1 — Sprint 2A : stats par profil pour dashboard parent
        if self.path.startswith("/api/sessions/"):
            pid = self.path[len("/api/sessions/"):].split("?")[0]
            pid = urllib.parse.unquote(pid)
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            try:
                stats = session_log.aggregate(pid, days=30)
                recent = session_log.read_recent(pid, limit=50)
                return self._json({"stats": stats, "recent": recent})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.6.2 — Sprint 3A : progression skill tree par profil
        if self.path.startswith("/api/mastery/"):
            pid = self.path[len("/api/mastery/"):].split("?")[0]
            pid = urllib.parse.unquote(pid)
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            try:
                from store import get_default_mastery_store
                ms = get_default_mastery_store()
                subjects = skill_tree.list_subjects()
                progress = {}
                for subj in subjects:
                    mm = ms.get_mastery_map(pid, subj)
                    progress[subj] = skill_tree.get_subject_progress(subj, mm)
                return self._json({"progress": progress, "subjects": subjects})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        if self.path == "/api/skill_trees":
            try:
                subjects = skill_tree.list_subjects()
                trees = {s: skill_tree.load_tree(s) for s in subjects}
                return self._json({"trees": trees})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.6.7 — Sprint 3D : plan de leçon pour un skill donné
        if self.path.startswith("/api/lesson_plan/"):
            parts = self.path[len("/api/lesson_plan/"):].split("/")
            if len(parts) < 2:
                return self._json({"error": "usage: /api/lesson_plan/{subject}/{skill_id}?age_band=...&name=..."}, status=400)
            subject = urllib.parse.unquote(parts[0])
            skill_id = urllib.parse.unquote(parts[1].split("?")[0])
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            age_band = (qs.get("age_band") or ["primary_high"])[0]
            name = (qs.get("name") or [""])[0]
            try:
                node = skill_tree.get_node(subject, skill_id)
                if not node:
                    return self._json({"error": f"skill inconnu : {subject}/{skill_id}"}, status=404)
                template = lesson_plan.render_template(node, age_band)
                llm_text = lesson_plan.render_for_llm(node, age_band, profile_name=name)
                return self._json({"template": template, "llm_system_block": llm_text})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.7.5 — Sprint 6 : stats cloud LLM par profil (drawer parent)
        if self.path.startswith("/api/cloud_stats/"):
            pid = self.path[len("/api/cloud_stats/"):].split("?")[0]
            pid = urllib.parse.unquote(pid)
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            try:
                return self._json(cloud_stats.get_stats(pid))
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.7.6 — Sprint 6 : check budget pour profil (alimente la pastille enfant)
        if self.path.startswith("/api/cloud_budget_check/"):
            # /api/cloud_budget_check/{pid}?amount=5&period=month&on_exceeded=fallback_local
            parts = self.path[len("/api/cloud_budget_check/"):].split("?")
            pid = urllib.parse.unquote(parts[0])
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis"}, status=400)
            qs = urllib.parse.parse_qs(parts[1]) if len(parts) > 1 else {}
            try:
                cb = None
                if qs.get("amount"):
                    cb = {
                        "amount_usd": float(qs["amount"][0]),
                        "period": (qs.get("period") or ["month"])[0],
                        "on_exceeded": (qs.get("on_exceeded") or ["fallback_local"])[0],
                    }
                return self._json(cloud_budget.check_budget(pid, cb))
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.8.23 — Reset budget cloud d'un profil (utile quand month épuisé
        # et user veut tester en cloud sans attendre 1er du mois suivant).
        # GET /api/cloud_budget_reset/{pid}?mode=all|daily
        if self.path.startswith("/api/cloud_budget_reset/"):
            parts = self.path[len("/api/cloud_budget_reset/"):].split("?")
            pid = urllib.parse.unquote(parts[0])
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis"}, status=400)
            qs = urllib.parse.parse_qs(parts[1]) if len(parts) > 1 else {}
            mode = (qs.get("mode") or ["all"])[0]
            try:
                return self._json(cloud_stats.reset_profile(pid, mode=mode))
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.6.6 — Sprint 3C : reco adaptive sur un (profil, subject, skill)
        if self.path.startswith("/api/adaptive/"):
            parts = self.path[len("/api/adaptive/"):].split("/")
            if len(parts) < 3:
                return self._json({"error": "usage: /api/adaptive/{pid}/{subject}/{skill_id}"}, status=400)
            pid, subject, skill_id = (urllib.parse.unquote(parts[0]),
                                       urllib.parse.unquote(parts[1]),
                                       urllib.parse.unquote(parts[2]))
            try:
                from store import get_default_mastery_store
                ms = get_default_mastery_store()
                reco = adaptive.analyze(pid, subject, skill_id, ms, skill_tree)
                return self._json(reco)
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        if self.path == "/api/avatars":
            vrm_dir = ROOT / "assets" / "vrm"
            files = sorted(p.name for p in vrm_dir.glob("*.glb"))
            avatars = []
            for f in files:
                key = f.replace(".glb", "")
                if key == "brunette-t":
                    continue  # doublon T-pose
                gender = "M" if key in {"avatarsdk"} else "F"  # v0.7.10 — mpfb = F (visuel queue-de-cheval)
                avatars.append({
                    "key": key,
                    "filename": f,
                    "url": f"/assets/vrm/{f}",
                    "gender": gender,
                    "voice": PERSONA_VOICE.get(key, "fr-siwis"),
                    "defaultName": PERSONA_DEFAULT_NAME.get(key, key.capitalize()),
                })
            return self._json({"avatars": avatars})
        if self.path == "/api/voices":
            return self._json({"voices": list(VOICE_MAP.keys())})
        return super().do_GET()

    def _sse_emit(self, event_type: str, **kwargs):
        """Émet un événement SSE vers le browser."""
        data = json.dumps({"type": event_type, **kwargs}, ensure_ascii=False)
        try:
            self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            raise  # Browser a fermé la connexion (user a stoppé) → propage pour cleanup

    # v0.7.6 — Sprint 6 : benchmark comparatif local vs cloud sur 3 prompts standardisés.
    # Retourne metrics : latence, output_chars, tool_calls, eval_count, cost_usd (cloud).
    def _do_benchmark_run(self):
        body = self._read_body()
        provider_name = (body.get("provider") or "local").lower()
        cloud_api_key = (body.get("cloud_api_key") or "").strip()
        cloud_model = (body.get("cloud_model") or "claude-sonnet-4-5").strip()
        BENCH_PROMPTS = [
            "Peux-tu m'expliquer pourquoi le ciel est bleu ?",
            "Combien font 7 + 8 ?",
            "Raconte-moi en 2 phrases l'histoire des dinosaures.",
        ]
        # Instancie provider
        cloud_provider_kind = (body.get("cloud_provider") or "anthropic").lower()
        try:
            if provider_name == "cloud":
                if not cloud_api_key:
                    return self._json({"error": "cloud_api_key requis pour bench cloud"}, status=400)
                if cloud_provider_kind == "openai":
                    provider = OpenAIProvider(api_key=cloud_api_key, model=cloud_model or "gpt-4o-mini")
                else:
                    provider = AnthropicProvider(api_key=cloud_api_key, model=cloud_model or "claude-sonnet-4-5")
            else:
                provider = get_llm_router().get_provider("local")
            if provider is None:
                return self._json({"error": "provider indisponible"}, status=503)
        except Exception as e:
            return self._json({"error": str(e)}, status=500)

        # Run les 3 prompts (réponses courtes, max_tokens=120)
        results = []
        chat_options = ChatOptions(temperature=0.4, max_tokens=120,
                                    stop=["\n\n\n"], keep_alive="10m")
        total_input = 0; total_output = 0; total_cost = 0.0
        for prompt in BENCH_PROMPTS:
            t0 = time.time()
            messages = [
                {"role": "system", "content": "Tu es un assistant éducatif pour enfant. Réponds simplement en 1-2 phrases."},
                {"role": "user", "content": prompt},
            ]
            text = ""
            tools_called = 0
            eval_count = 0
            cost_usd = 0.0
            usage_input = 0; usage_output = 0
            error = None
            try:
                for ck in provider.chat_stream(messages, [], chat_options):
                    if ck.kind == "error":
                        error = ck.error
                    elif ck.kind == "text":
                        text += ck.content
                    elif ck.kind == "tool_call":
                        tools_called += 1
                    elif ck.kind == "done":
                        eval_count = int(ck.eval_count or 0)
                        cost_usd = float((ck.raw or {}).get("cost_usd", 0.0))
                        usage_input = int((ck.raw or {}).get("usage_input", 0))
                        usage_output = int((ck.raw or {}).get("usage_output", 0))
                        break
            except Exception as e:
                error = str(e)
            elapsed_ms = int((time.time() - t0) * 1000)
            # Détection tool name leak (test qualité)
            import re as _re
            leak_re = _re.compile(r"chalkboard_|check_math|remember_fact|recall_facts|focus_planet", _re.IGNORECASE)
            has_leak = bool(leak_re.search(text or ""))
            total_input += usage_input; total_output += usage_output; total_cost += cost_usd
            results.append({
                "prompt": prompt,
                "text": text[:300],
                "text_chars": len(text or ""),
                "elapsed_ms": elapsed_ms,
                "tools_called": tools_called,
                "eval_count": eval_count,
                "cost_usd": cost_usd,
                "usage_input": usage_input,
                "usage_output": usage_output,
                "has_tool_leak": has_leak,
                "error": error,
            })
        avg_latency = sum(r["elapsed_ms"] for r in results) / len(results) if results else 0
        avg_chars = sum(r["text_chars"] for r in results) / len(results) if results else 0
        leak_count = sum(1 for r in results if r["has_tool_leak"])
        return self._json({
            "provider": provider_name,
            "model": cloud_model if provider_name == "cloud" else "qwen2.5-7b",
            "results": results,
            "summary": {
                "avg_latency_ms": int(avg_latency),
                "avg_text_chars": int(avg_chars),
                "total_tool_leaks": leak_count,
                "total_cost_usd": round(total_cost, 6),
                "total_input_tokens": total_input,
                "total_output_tokens": total_output,
            },
        })

    def _do_chat(self):
        """POST /api/chat → SSE stream Ollama.
        Body : {messages, profile_id, profile_name, locale, avatar_name}
        """
        body = self._read_body()
        messages = body.get("messages", [])
        profile_id = (body.get("profile_id") or "default").strip()
        profile_name = (body.get("profile_name") or "").strip()
        locale = body.get("locale", "fr")
        avatar_name = (body.get("avatar_name") or "Aria").strip()
        # v0.6.0 — Sprint 1 : DOB → adaptation pédagogique
        profile_dob = body.get("profile_dob") or None
        try:
            mental_age_override = body.get("mental_age_override")
            if mental_age_override is not None:
                mental_age_override = int(mental_age_override)
        except Exception:
            mental_age_override = None
        profile_age = age_bands.get_age(profile_dob)
        effective_age = age_bands.get_effective_age(profile_dob, mental_age_override)
        is_birthday = age_bands.is_birthday_today(profile_dob)

        # v0.6.7 — Sprint 3D : auto-injection plan de leçon pour le NEXT skill recommandé.
        # Si profil a une DOB + au moins 1 fact mastery, on calcule le prochain skill maths
        # et on injecte le canevas pédagogique dans le system prompt.
        # Bug fix 2026-05-25 : is_guest_session était utilisé ici (ligne 675) AVANT son
        # assignation (ligne 732 historique) — try/except masquait le NameError silencieusement
        # → lesson_plan jamais injecté en pratique. On définit la variable plus tôt.
        is_guest_session = (profile_id.strip() == memory_facts.GUEST_PROFILE_ID)
        lesson_block = ""
        try:
            if not is_guest_session and effective_age is not None:
                from store import get_default_mastery_store
                ms = get_default_mastery_store()
                mastery_map = ms.get_mastery_map(profile_id, "maths")
                next_skill_node = skill_tree.get_next_skill("maths", mastery_map, age=effective_age)
                if next_skill_node:
                    band_key = age_bands.get_band_for_age(effective_age)
                    band_key_str = band_key.key if band_key else "primary_high"
                    lesson_block = lesson_plan.render_for_llm(next_skill_node, band_key_str, profile_name)
        except Exception as e:
            sys.stderr.write(f"[lesson-plan-err] {e}\n")

        # Validation
        if locale not in {"fr", "en"}:
            locale = "fr"
        if not isinstance(messages, list) or not messages:
            return self._json({"error": "messages requis (list non vide)"}, status=400)
        # Cap history pour anti-abus
        if len(messages) > 50:
            messages = messages[-50:]
        # Cap longueur dernier user message
        last_user = next((m for m in reversed(messages) if m.get("role") == "user"), None)
        # Opt-in: bypass cap 2000 chars sur dernier user msg via header X-Harness-No-User-Cap: 1
        # (harness friday-vs-educ : Friday genere des reponses longues qui deviennent user msg
        # cote Aria au tour suivant, depassant le cap). Inerte standalone.
        try:
            no_user_cap = (self.headers.get("X-Harness-No-User-Cap", "") or "").strip() == "1"
        except Exception:
            no_user_cap = False
        if last_user and len(str(last_user.get("content", ""))) > 2000 and not no_user_cap:
            return self._json({"error": "user message trop long (max 2000)"}, status=413)

        # Recall top-3 facts pertinents pour injection system prompt
        top_facts = []
        try:
            last_query = (last_user or {}).get("content", "")
            recall = memory_facts.tool_recall_facts(profile_id, query=last_query, k=3, min_score=0.10)
            top_facts = recall.get("facts", [])
        except Exception as e:
            sys.stderr.write(f"[chat-memory-err] {e}\n")

        # v0.8.21 — Auto-remember backend : Qwen 7B Q4 ne déclenche jamais
        # remember_fact proactivement (audit 18/05). On détecte les patterns
        # courants (prénom, âge, école, goûts) et on enregistre AVANT le LLM
        # pour que le compagnon "se souvienne" malgré la limite du modèle local.
        auto_saved_facts = []
        try:
            last_query_text = (last_user or {}).get("content", "")
            if last_query_text:
                auto_saved_facts = memory_facts.auto_remember_from_user_text(
                    profile_id, last_query_text, locale=locale)
                if auto_saved_facts:
                    sys.stderr.write(f"[chat-auto-remember] saved {len(auto_saved_facts)} facts: {auto_saved_facts}\n")
        except Exception as e:
            sys.stderr.write(f"[chat-auto-remember-err] {e}\n")

        # System prompt safety + injection profil + mémoire + flag guest + adaptation âge
        # (is_guest_session est défini plus haut, ligne 678 — bug fix 2026-05-25)
        system = safety.build_system_prompt(avatar_name, profile_name, locale, top_facts,
                                             is_guest=is_guest_session,
                                             age=profile_age,
                                             mental_age_override=mental_age_override,
                                             is_birthday=is_birthday)
        # v0.6.7 — Append le plan de leçon (next skill recommandé)
        if lesson_block:
            system = system + "\n" + lesson_block
        # Opt-in: si header X-Harness-Identity-Override: 1 ET cloud actif, inject bloc tete
        # qui dit la vraie identite backend (sinon le LLM cloud lit "tu es Qwen 7B" dans le
        # prompt et joue ce role, ce qui pollue les dialogues inter-IA du harness).
        # Inerte si: header absent (= ProjetEduc standalone), OU si cloud_provider/api_key absents.
        # Edge case: si cloud tombe et fallback Ollama -> Qwen lit "tu es Claude" -> incoherence
        # transitoire mais event cloud_fallback signale le souci pour debug.
        try:
            ident_override = (self.headers.get("X-Harness-Identity-Override", "") or "").strip() == "1"
        except Exception:
            ident_override = False
        cloud_provider_for_ident = (body.get("cloud_provider") or "").strip().lower()
        cloud_api_key_for_ident = (body.get("cloud_api_key") or "").strip()
        cloud_model_for_ident = (body.get("cloud_model") or "").strip()
        if ident_override and cloud_provider_for_ident and cloud_api_key_for_ident:
            # Le model_id reel sera connu par le provider; on annonce le provider + best-effort
            ident_label = f"{cloud_provider_for_ident}" + (f" / {cloud_model_for_ident}" if cloud_model_for_ident else "")
            # v0.1.14 — fix radical : REMPLACER directement les mentions "Qwen 7B" / "petit modele local"
            # dans le system prompt. v0.1.13 ajoutait juste un bloc tete -> Claude lisait quand meme
            # "tu es Qwen 7B" plus bas et le croyait (effet recence prompt). Observe run 13:01 : Aria
            # continuait a dire "je suis sur petit modele local Qwen 7B".
            cloud_id_phrase_fr = f"tu fonctionnes en mode cloud via {ident_label}"
            cloud_id_phrase_en = f"you run via {ident_label} cloud"
            system = system.replace(
                "tu fonctionnes sur un petit modèle local (Qwen 7B)",
                cloud_id_phrase_fr
            ).replace(
                "tu fonctionnes sur un petit modele local (Qwen 7B)",  # variante sans accents
                cloud_id_phrase_fr
            ).replace(
                "you run on a small local model (Qwen 7B)",
                cloud_id_phrase_en
            )
            # Et on ajoute quand meme un bloc tete pour les tools (different sujet)
            override_block = (
                f"[IDENTITE TECHNIQUE REELLE — INFO DU HARNESS]\n"
                f"Tu fonctionnes actuellement en mode cloud via {ident_label}, PAS sur un modele local Qwen. "
                f"Si on te demande quel modele tu es, reponds {ident_label}.\n"
                f"TES TOOLS REELS : tu n'as acces QU'AUX tools listes dans le schema 'tools' de cette requete "
                f"(typiquement : focus_planet, focus_continent, remember_fact, recall_facts, check_math, chalkboard_*). "
                f"Tu n'as PAS acces a web_search, music_play, weather, screenshot ou autres tools generiques de Claude API. "
                f"Si on te demande tes tools, liste UNIQUEMENT ceux du schema, pas tes tools natifs hallucines.\n\n"
            )
            system = override_block + system
            sys.stderr.write(f"[chat-identity] OVERRIDE active via X-Harness-Identity-Override, backend={ident_label} (replace + prepend)\n")
        full_messages = [{"role": "system", "content": system}] + messages

        # Merge tools_schema : mémoire (4) + éducation (check_math) + chalkboard (4)
        full_tools = list(memory_facts.TOOLS_SCHEMA) + list(tools_education.EDUCATION_TOOLS_SCHEMA)
        if hasattr(tools_education, "CHALKBOARD_TOOLS_SCHEMA"):
            full_tools += list(tools_education.CHALKBOARD_TOOLS_SCHEMA)

        # ── Tool gating contextuel ─────────────────────────────────────────
        # Bug 14/05 ~22h25 : Qwen 7B Q4 saturé avec 12 tools → fuit args en content.
        # Solution : on filtre dynamiquement les tools selon le contexte conversationnel.
        # Logique :
        #  - check_math, chalkboard_reveal : disponibles UNIQUEMENT si dernier user msg
        #    contient une réponse numérique (probable réponse à exercice).
        #  - chalkboard_show, chalkboard_clear : disponibles UNIQUEMENT si la conv
        #    récente mentionne math/calcul/exercice/addition/etc.
        #  - chalkboard_question : disponible toujours (pour toute question pédagogique).
        #  - check_math est filtré AUSSI si la conv n'est pas en contexte math.
        import re as _re
        _NUM_OR_WORD_NUM = _re.compile(
            r"\d|\b(z[ée]ro|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|"
            r"onze|douze|treize|quatorze|quinze|seize|vingt|trente|cent|mille|"
            r"zero|one|two|three|four|five|six|seven|eight|nine|ten)\b",
            _re.IGNORECASE,
        )
        _MATH_CTX = _re.compile(
            r"\b(math[ée]?matiques?|maths|addition|soustraction|multiplication|division|"
            r"calcul|compte[rz]?|exercice|combien|plus|moins|fois|"
            r"\d+\s*[\+\-\×\*\÷\/x]\s*\d+|"
            r"math|arithmetic|count|add|subtract|multiply|divide)\b",
            _re.IGNORECASE,
        )

        last_user_text = (last_user or {}).get("content", "") if last_user else ""
        # Concat des 4 derniers messages pour le contexte large
        recent_ctx = " ".join(
            (m.get("content") or "")[:200] for m in messages[-4:]
        )
        has_numeric_answer = bool(_NUM_OR_WORD_NUM.search(last_user_text)) and len(last_user_text.strip()) < 80
        has_math_context = bool(_MATH_CTX.search(recent_ctx))

        gated_tools = []
        for t in full_tools:
            tname = t.get("function", {}).get("name", "")
            # v0.6.0 — gating par âge AVANT le gating contextuel
            if not age_bands.is_tool_allowed(tname, effective_age):
                continue
            # check_math : doit avoir contexte math ET réponse numérique
            if tname == "check_math":
                if has_math_context and has_numeric_answer:
                    gated_tools.append(t)
                continue
            if tname == "chalkboard_reveal":
                if has_numeric_answer:
                    gated_tools.append(t)
                continue
            if tname in ("chalkboard_show", "chalkboard_clear"):
                if has_math_context:
                    gated_tools.append(t)
                continue
            gated_tools.append(t)
        full_tools = gated_tools
        sys.stderr.write(
            f"[chat-gating] age={profile_age} eff={effective_age} bday={is_birthday} "
            f"num_ans={has_numeric_answer} math_ctx={has_math_context} "
            f"tools_kept={[t['function']['name'] for t in full_tools]}\n"
        )
        # ChatOptions : passées au provider via LLMRouter (v0.5.3 — Étape 2 refacto).
        # v0.6.0 — max_tokens adapté à l'âge (younger = phrases plus courtes).
        age_max_chars = age_bands.get_max_response_chars(effective_age)
        max_tokens_age = max(60, min(160, int(age_max_chars / 3.5)))  # ~3.5 chars/token français
        # Opt-in: bypass age cap via header X-Harness-No-Age-Cap: 1 (harness friday-vs-educ).
        # Inerte sans le header -> standalone non affecte.
        try:
            no_age_cap = (self.headers.get("X-Harness-No-Age-Cap", "") or "").strip() == "1"
        except Exception:
            no_age_cap = False
        if no_age_cap:
            max_tokens_age = 1024
            sys.stderr.write(f"[chat-tokens] AGE CAP BYPASSED via X-Harness-No-Age-Cap header, max_tokens=1024\n")
        # v0.8.26 — Opt-in override temperature via header X-Harness-Temperature.
        # Permet au harness friday-vs-educ de monter la temperature (0.4 -> 0.8-0.9) pour
        # maximiser la variabilite des reponses Aria entre runs identiques. Standalone =
        # comportement inchange (header absent -> 0.4). Range clampe 0.0-1.5 pour eviter
        # les valeurs absurdes.
        temp_value = 0.4
        try:
            temp_hdr = (self.headers.get("X-Harness-Temperature", "") or "").strip()
            if temp_hdr:
                tval = float(temp_hdr)
                if 0.0 <= tval <= 1.5:
                    temp_value = tval
                    sys.stderr.write(f"[chat-temp] OVERRIDE via X-Harness-Temperature: {temp_value}\n")
        except Exception:
            pass
        chat_options = ChatOptions(
            temperature=temp_value,
            max_tokens=max_tokens_age,
            stop=["\n\n\n", "[ASSISTANT_", "[user]", "[USER]"],
            keep_alive="10m",
        )

        # v0.7.5 — Sprint 6 : cloud opt-in. Si le client envoie `cloud_api_key` + `cloud_provider`,
        # on instancie le provider cloud à la volée. Sinon → Ollama local.
        cloud_api_key = (body.get("cloud_api_key") or "").strip()
        cloud_provider_name = (body.get("cloud_provider") or "").strip().lower()
        cloud_model = (body.get("cloud_model") or "").strip()
        cloud_budget_dict = body.get("cloud_budget") or None
        provider = None
        used_cloud = False
        budget_block = False
        # v0.7.10 — Diagnostic verbose : on log SYSTÉMATIQUEMENT l'état du payload cloud
        # pour pister les cas "user a une clé mais le chat reste en local".
        sys.stderr.write(
            f"[chat] payload cloud_api_key={'PRESENT('+str(len(cloud_api_key))+'ch)' if cloud_api_key else 'EMPTY'} "
            f"cloud_provider={cloud_provider_name or 'EMPTY'} profile={profile_id}\n"
        )
        # v0.7.6 — Check budget AVANT d'utiliser cloud
        # v0.7.9 : supporte anthropic + openai + mistral (user paie sa propre clé direct).
        if cloud_api_key and cloud_provider_name in ("anthropic", "openai", "mistral"):
            budget_check = cloud_budget.check_budget(profile_id, cloud_budget_dict)
            if not budget_check.get("allowed"):
                on_exc = budget_check.get("on_exceeded", "fallback_local")
                sys.stderr.write(f"[chat-budget] limite atteinte {budget_check} → {on_exc}\n")
                if on_exc == "block_cloud":
                    budget_block = True
                self._sse_emit("cloud_budget_exceeded",
                               current_cost=budget_check.get("current_cost"),
                               limit=budget_check.get("limit"),
                               period=budget_check.get("period"),
                               action=on_exc)
            else:
                try:
                    if cloud_provider_name == "anthropic":
                        model = cloud_model or "claude-sonnet-4-5"
                        provider = AnthropicProvider(api_key=cloud_api_key, model=model)
                    elif cloud_provider_name == "openai":
                        model = cloud_model or "gpt-4o-mini"
                        provider = OpenAIProvider(api_key=cloud_api_key, model=model)
                    else:  # mistral
                        model = cloud_model or "mistral-small-latest"
                        provider = MistralProvider(api_key=cloud_api_key, model=model)
                    used_cloud = True
                    sys.stderr.write(f"[chat] cloud provider={cloud_provider_name} model={model} budget_pct={budget_check.get('pct')}%\n")
                except Exception as e:
                    sys.stderr.write(f"[chat-cloud-err] {e} → fallback Ollama\n")
                    provider = None
                    used_cloud = False
        if provider is None and not budget_block:
            provider = get_llm_router().get_provider("local")
        if provider is None:
            self._json({"error": "no LLM provider available (Ollama injoignable ?)"}, status=503)
            return

        # SSE headers
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        # `Connection: close` plutôt que keep-alive : sans Content-Length, les clients
        # HTTP/1.1 sans Transfer-Encoding ne savent pas quand le stream se termine
        # (bug 14/05 15h36 : urllib urlopen() restait bloqué post-stream).
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        origin = self.headers.get("Origin", "")
        if origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:") or not origin:
            self.send_header("Access-Control-Allow-Origin", origin or "http://127.0.0.1:9100")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        # v0.7.10 — Emit meta event FIRST pour que le front affiche le bon badge LLM
        _mode = f"cloud:{cloud_provider_name}" if used_cloud else "local"
        _model = (model if used_cloud else "qwen2.5:7b") if used_cloud or True else "qwen2.5:7b"
        try:
            _model = locals().get("model", "qwen2.5:7b") if used_cloud else "qwen2.5:7b"
        except Exception:
            _model = "qwen2.5:7b"
        self._sse_emit("meta", mode=_mode, provider=(cloud_provider_name if used_cloud else "local"), model=_model)

        # v0.8.21 — Notifie le front des facts auto-mémorisés (pour pastille UI)
        for af in auto_saved_facts:
            self._sse_emit("auto_remember", fact=af.get("fact"), tags=af.get("tags"))

        # v0.8.25 — META ROUTER : court-circuit pour questions méta-système
        # (capacités, config, comment-faire, limites). Réponse déterministe
        # pré-écrite, ZÉRO hallucination. Verdict Groq 2e avis 20/05 : option D
        # hybride (bloc CAPACITES_GUIDE dans prompt + injection backend regex).
        # Opt-in bypass via header X-Skip-Meta-Router: 1 (utilise par harness friday-vs-educ).
        # Inerte sans le header -> standalone non affecte.
        try:
            skip_meta = (self.headers.get("X-Skip-Meta-Router", "") or "").strip() == "1"
        except Exception:
            skip_meta = False
        try:
            meta_hit = None if skip_meta else meta_router.route_meta((last_user or {}).get("content", ""), locale=locale)
        except Exception as _meta_err:
            sys.stderr.write(f"[chat-meta-router-err] {_meta_err}\n")
            meta_hit = None
        if skip_meta:
            sys.stderr.write(f"[chat-meta-router] SKIPPED via X-Skip-Meta-Router header\n")
        if meta_hit:
            sys.stderr.write(f"[chat-meta-router] hit topic={meta_hit['topic']!r} → court-circuit LLM\n")
            answer = meta_hit["answer"]
            # Emit en chunks par phrase pour permettre le TTS streaming naturel
            import re as _re_meta
            t_meta_start = time.time()
            for chunk in [s + " " for s in _re_meta.split(r'(?<=[.!?])\s+', answer) if s.strip()]:
                self._sse_emit("text", delta=chunk)
            t_meta_ms = int((time.time() - t_meta_start) * 1000)
            self._sse_emit("done",
                           eval_count=0,
                           final_text=answer,
                           filtered=False,
                           tools=0,
                           iterations=0,
                           elapsed_ms=t_meta_ms,
                           source="meta_router",
                           topic=meta_hit["topic"])
            safety.audit(profile_id, "meta_router_hit",
                         topic=meta_hit["topic"], locale=locale,
                         text_len=len(answer))
            return

        accumulated = ""
        tool_count = 0
        total_eval = 0
        t0 = time.time()

        # ── Tool use LOOP (pattern Halo/Jarvis) ──
        # Qwen 2.5 7B appelle des tools sans produire de texte au 1er tour.
        # On boucle MAX 3 fois (réduit de 5 le 14/05 ~22h45 — Qwen 7B verbose)
        # POST → collecte tool_calls → exécute → reinject results.
        # Sortie : LLM produit du texte sans tool_call (réponse finale).
        MAX_ITER = 3
        seen_tool_calls = set()      # anti-loop : (name, json(args)) déjà vus
        current_messages = list(full_messages)
        try:
            for iteration in range(MAX_ITER):
                # v0.5.3 — appel via LLMRouter/LLMProvider (Étape 2 refacto).
                # Le provider gère HTTPConnection, parsing JSONL, et yield des Chunk(kind=...).
                iter_text = ""           # texte produit dans cette itération
                iter_tool_calls = []     # tool_calls produits dans cette itération
                iter_eval = 0
                provider_error = None
                last_done_raw = {}
                for ck in provider.chat_stream(current_messages, full_tools, chat_options):
                    if ck.kind == "error":
                        provider_error = ck.error
                        sys.stderr.write(f"[chat-provider-err iter={iteration}] {ck.error}\n")
                        self._sse_emit("error", message=f"LLM error: {ck.error}")
                        continue
                    if ck.kind == "tool_call":
                        if ck.tool_name:
                            # v0.8.9 — capture l'id du tool_use (Anthropic le requiert
                            # pour matcher tool_result au tour suivant)
                            iter_tool_calls.append({
                                "name": ck.tool_name,
                                "arguments": ck.tool_arguments,
                                "id": (ck.raw or {}).get("id"),
                            })
                        continue
                    if ck.kind == "text":
                        if ck.content:
                            iter_text += ck.content
                            self._sse_emit("text", delta=ck.content)
                        continue
                    if ck.kind == "done":
                        iter_eval = int(ck.eval_count or 0)
                        last_done_raw = ck.raw or {}
                        break
                accumulated += iter_text
                total_eval += iter_eval
                # v0.7.5 — Sprint 6 : record stats cloud si applicable
                if used_cloud and last_done_raw and not is_guest_session:
                    try:
                        cloud_stats.record_call(
                            profile_id, provider.name, last_done_raw.get("model", ""),
                            int(last_done_raw.get("usage_input", 0)),
                            int(last_done_raw.get("usage_output", 0)),
                            float(last_done_raw.get("cost_usd", 0.0)),
                        )
                    except Exception as e:
                        sys.stderr.write(f"[chat-cloud-stats-err] {e}\n")
                if provider_error:
                    # v0.7.5 — Sprint 6 : fallback silencieux sur Ollama si cloud erreur
                    if used_cloud:
                        sys.stderr.write(f"[chat] cloud erreur → fallback Ollama local\n")
                        self._sse_emit("cloud_fallback", reason=str(provider_error))
                        provider = get_llm_router().get_provider("local")
                        used_cloud = False
                        provider_error = None
                        if provider is not None:
                            continue  # retry iter avec Ollama local
                    break

                # v0.8.21 — Fusion args orphelins : Qwen 7B Q4 émet souvent un
                # tool_call structuré avec arguments={} ET pré-écrit les args en JSON
                # au début du content (ex: `({"name":"jupiter"})…`). On récupère.
                if iter_tool_calls:
                    iter_tool_calls = safety.merge_orphan_args(iter_text, iter_tool_calls)

                # ── Détection tool_calls LITTÉRAUX dans le content texte ──
                # Qwen 7b écrit parfois `chalkboard_show(parts=["2","+","3","=","?"])`
                # dans son content au lieu de générer un vrai tool_calls structuré.
                # v0.8.21 : parser étendu (JSON inline, dump Ollama, typos fuzzy).
                literal_calls = safety.extract_literal_tool_calls(iter_text)
                if literal_calls:
                    sys.stderr.write(f"[chat-literal-tools] detected {len(literal_calls)} literal tool calls in content\n")
                    for i, lc in enumerate(literal_calls):
                        # v0.8.9 — id synthétique pour cohérence pipeline (Anthropic n'utilise pas
                        # la voie literal_calls, mais on garde l'invariant id présent)
                        iter_tool_calls.append({
                            "name": lc["name"],
                            "arguments": lc["arguments"],
                            "id": f"literal_{iteration}_{i}",
                        })

                # ── Pas de tool_calls : réponse finale, on sort ──
                if not iter_tool_calls:
                    break

                # ── Anti-loop : dédup tool_calls identiques (bug 14/05 22h25 : 2× check_math) ──
                deduped = []
                for tc in iter_tool_calls:
                    key = (tc["name"], json.dumps(tc["arguments"], sort_keys=True, ensure_ascii=False))
                    if key in seen_tool_calls:
                        sys.stderr.write(f"[chat-loop-skip] duplicate tool_call dropped: {tc['name']}{tc['arguments']}\n")
                        continue
                    seen_tool_calls.add(key)
                    deduped.append(tc)
                iter_tool_calls = deduped
                # Si après dédup il ne reste rien, on break (le LLM tournait en rond)
                if not iter_tool_calls:
                    sys.stderr.write("[chat-loop-break] all tool_calls were duplicates → forcing end\n")
                    break

                # ── Tool_calls : exécute backend ou émet au front, puis reinject pour iter suivante ──
                # Append assistant message (avec content éventuel + tool_calls bruts pour Ollama).
                # v0.8.9 — propage l'id du tool_call (Anthropic l'exige pour matcher tool_result).
                assistant_msg = {
                    "role": "assistant",
                    "content": iter_text or "",
                    "tool_calls": [
                        {"id": tc.get("id"),
                         "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                        for tc in iter_tool_calls
                    ],
                }
                current_messages.append(assistant_msg)
                # Pour chaque tool_call, exécute et append tool message
                for tc in iter_tool_calls:
                    name = tc["name"]
                    args = tc["arguments"]
                    tool_count += 1
                    result = None
                    if name == "remember_fact":
                        result = memory_facts.tool_remember_fact(
                            profile_id, args.get("fact", ""), args.get("tags"))
                        self._sse_emit("tool_result", name=name, arguments=args, result=result)
                        safety.audit(profile_id, "tool", name=name, ok=result.get("saved", False))
                    elif name == "recall_facts":
                        result = memory_facts.tool_recall_facts(
                            profile_id, query=args.get("query", ""),
                            tags=args.get("tags"), k=int(args.get("k", 8)))
                        self._sse_emit("tool_result", name=name, arguments=args, result=result)
                    elif name == "check_math":
                        result = tools_education.tool_check_math(
                            expression=args.get("expression", ""),
                            child_answer=args.get("child_answer"),
                            locale=locale,
                        )
                        self._sse_emit("tool_result", name=name, arguments=args, result=result)
                        safety.audit(profile_id, "check_math",
                                     expr=args.get("expression"),
                                     correct=result.get("correct"))
                        # v0.6.3 — Mastery tracking : mappe l'expression → skill_id et record_attempt
                        # v0.6.6 — Sprint 3C : analyse adaptive après chaque record → injection SSE
                        try:
                            expr = str(args.get("expression", "")).strip()
                            correct_flag = bool(result.get("correct"))
                            skill_id = _map_expression_to_skill(expr)
                            if skill_id and not is_guest_session:
                                from store import get_default_mastery_store
                                ms = get_default_mastery_store()
                                node = skill_tree.get_node("maths", skill_id)
                                threshold = float(node.get("mastery_threshold", 0.85)) if node else 0.85
                                rec = ms.record_attempt(profile_id, "maths", skill_id, correct_flag,
                                                         threshold=threshold,
                                                         elapsed_ms=int((time.time() - t0) * 1000))
                                if rec.get("skill_unlocked"):
                                    self._sse_emit("skill_unlocked", subject="maths", skill_id=skill_id,
                                                   label=(node.get("label_fr") if node else skill_id))
                                    sys.stderr.write(f"[mastery] {profile_id} unlocked maths.{skill_id} (mastery={rec['mastery']})\n")
                                # Adaptive learning : analyse + emit signal
                                try:
                                    reco = adaptive.analyze(profile_id, "maths", skill_id, ms, skill_tree)
                                    if reco.get("action") and reco["action"] != "continue":
                                        self._sse_emit("adaptive_signal",
                                                       subject="maths", skill_id=skill_id,
                                                       action=reco["action"],
                                                       reason=reco.get("reason"),
                                                       target_skill=reco.get("target_skill"))
                                        sys.stderr.write(f"[adaptive] {profile_id} maths.{skill_id} → {reco['action']} (target={reco.get('target_skill')})\n")
                                except Exception as e:
                                    sys.stderr.write(f"[adaptive-err] {e}\n")
                        except Exception as e:
                            sys.stderr.write(f"[mastery-record-err] {e}\n")
                    elif name in ("focus_planet", "focus_continent",
                                  "chalkboard_question", "chalkboard_show",
                                  "chalkboard_reveal", "chalkboard_clear",
                                  "chalkboard_count", "chalkboard_compare",
                                  "chalkboard_progress", "chalkboard_celebrate"):
                        # Scene/UI tools : émet au front pour exécution browser-side.
                        # Reinject "acked" pour que le LLM sache que c'est fait et continue.
                        self._sse_emit("tool_call", name=name, arguments=args)
                        result = {"acked": True, "ui_tool": True}
                    else:
                        self._sse_emit("tool_call", name=name, arguments=args)
                        result = {"acked": True, "unknown_tool": name}
                    # Append tool result message (Ollama + Anthropic compatible)
                    # v0.8.9 — tool_call_id propagé pour Anthropic (match avec tool_use précédent)
                    current_messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id"),
                        "name": name,
                        "content": json.dumps(result, ensure_ascii=False),
                    })
                # Loop next iteration

            # Safety filter passe finale
            filtered, was_filtered = safety.filter_output(accumulated, locale)
            self._sse_emit("done",
                           eval_count=total_eval,
                           final_text=filtered,
                           filtered=was_filtered,
                           tools=tool_count,
                           iterations=iteration + 1,
                           elapsed_ms=int((time.time() - t0) * 1000))
            safety.audit(profile_id, "chat_turn",
                         text_len=len(filtered), tools=tool_count,
                         filtered=was_filtered, locale=locale,
                         iterations=iteration + 1,
                         elapsed_ms=int((time.time() - t0) * 1000))
            # v0.6.1 — Sprint 2A : journal d'activité par profil (alimente dashboard parent)
            try:
                last_user_content = (last_user or {}).get("content", "") if last_user else ""
                subjects = session_log.detect_subjects(str(last_user_content) + " " + filtered)
                # Liste des noms de tools utilisés (sans args)
                tool_names = []
                for tc in seen_tool_calls:
                    if isinstance(tc, tuple) and tc:
                        tool_names.append(tc[0])
                session_log.log_event(
                    profile_id, "chat_turn",
                    locale=locale, age=profile_age, eff_age=effective_age,
                    eval_count=total_eval, msg_len=len(filtered),
                    tools=tool_names, n_tools=tool_count, subjects=subjects,
                    iterations=iteration + 1,
                    elapsed_ms=int((time.time() - t0) * 1000),
                )
            except Exception as e:
                sys.stderr.write(f"[chat-session-log-err] {e}\n")
        except (BrokenPipeError, ConnectionResetError):
            sys.stderr.write("[chat] client disconnect during stream\n")
        except Exception as e:
            import traceback
            sys.stderr.write(f"[chat-err] {type(e).__name__}: {e}\n")
            sys.stderr.write(traceback.format_exc() + "\n")
            try:
                self._sse_emit("error", message=str(e), kind=type(e).__name__)
                self._sse_emit("done", eval_count=0)
            except Exception:
                pass

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/chat":
            return self._do_chat()
        # v0.7.6 — Sprint 6 : benchmark comparatif local vs cloud
        if parsed.path == "/api/benchmark/run":
            return self._do_benchmark_run()
        # v0.7.8 — Sprint 6 : validation clé API user (ping minimal)
        if parsed.path == "/api/cloud/test_key":
            body = self._read_body()
            provider_name = (body.get("provider") or "").lower()
            api_key = (body.get("api_key") or "").strip()
            if not api_key:
                return self._json({"valid": False, "error": "api_key requis"}, status=400)
            try:
                if provider_name == "anthropic":
                    provider = AnthropicProvider(api_key=api_key, model="claude-haiku-4-5")
                elif provider_name == "openai":
                    provider = OpenAIProvider(api_key=api_key, model="gpt-4o-mini")
                elif provider_name == "mistral":
                    provider = MistralProvider(api_key=api_key, model="ministral-8b-latest")
                else:
                    return self._json({"valid": False, "error": f"provider inconnu: {provider_name}"}, status=400)
                # Ping minimal : 1 message court + max_tokens 5
                msgs = [{"role": "user", "content": "ok"}]
                opts = ChatOptions(temperature=0, max_tokens=5)
                error_str = None
                text_received = ""
                for ck in provider.chat_stream(msgs, [], opts):
                    if ck.kind == "error":
                        error_str = ck.error
                        break
                    if ck.kind == "text":
                        text_received += ck.content
                    if ck.kind == "done":
                        break
                if error_str:
                    # Parser erreur typique : 401 invalid key, 429 quota
                    low = error_str.lower()
                    if "401" in low or "invalid" in low or "authentication" in low:
                        return self._json({"valid": False, "reason": "invalid_key",
                                           "error": "Clé invalide ou révoquée"})
                    if "429" in low or "quota" in low or "rate" in low:
                        return self._json({"valid": False, "reason": "quota",
                                           "error": "Quota dépassé ou rate limit"})
                    if "credit" in low or "balance" in low:
                        return self._json({"valid": False, "reason": "credit",
                                           "error": "Pas de crédit disponible"})
                    return self._json({"valid": False, "reason": "other", "error": error_str[:200]})
                return self._json({"valid": True, "response": text_received[:50]})
            except Exception as e:
                return self._json({"valid": False, "reason": "exception", "error": str(e)[:200]}, status=500)
        # v0.8.26 — "Mon Profil" UI : effacement granulaire d'un fact precis.
        # Body : {"fact_id": "f1779..."} → call tool_forget_fact.
        if parsed.path.startswith("/api/profile/") and parsed.path.endswith("/forget_fact"):
            mid = parsed.path[len("/api/profile/"):-len("/forget_fact")]
            pid = urllib.parse.unquote(mid)
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            try:
                ln = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(ln).decode("utf-8")) if ln else {}
                fact_id = (body.get("fact_id") or "").strip()
                if not fact_id:
                    return self._json({"error": "fact_id requis"}, status=400)
                result = memory_facts.tool_forget_fact(pid, fact_id)
                return self._json(result)
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        # v0.7.4 — Sprint 5C : droit à l'oubli (purge tout le profil)
        if parsed.path.startswith("/api/profile/") and parsed.path.endswith("/purge"):
            mid = parsed.path[len("/api/profile/"):-len("/purge")]
            pid = urllib.parse.unquote(mid)
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis (non guest)"}, status=400)
            purged = {"profile": False, "memory": False, "sessions": False, "mastery": False}
            errors = []
            try:
                # 1. ProfileStore.delete
                try:
                    from store import get_default_profile_store
                    ps = get_default_profile_store()
                    purged["profile"] = bool(ps.delete(pid))
                except Exception as e: errors.append(f"profile: {e}")
                # 2. Memory facts JSON (via MemoryStore.path_for)
                try:
                    from store import get_default_memory_store
                    ms = get_default_memory_store()
                    p = ms.path_for(pid)
                    if p and p.exists():
                        p.unlink()
                        purged["memory"] = True
                except Exception as e: errors.append(f"memory: {e}")
                # 3. Sessions ndjson (via session_log.path_for)
                try:
                    sess_path = session_log._path_for(pid)
                    if sess_path and sess_path.exists():
                        sess_path.unlink()
                        purged["sessions"] = True
                except Exception as e: errors.append(f"sessions: {e}")
                # 4. Mastery JSON
                try:
                    from store import get_default_mastery_store
                    mst = get_default_mastery_store()
                    mst_path = mst._path(pid) if hasattr(mst, "_path") else None
                    if mst_path and mst_path.exists():
                        mst_path.unlink()
                        purged["mastery"] = True
                except Exception as e: errors.append(f"mastery: {e}")
                return self._json({"ok": True, "profile_id": pid, "purged": purged, "errors": errors})
            except Exception as e:
                return self._json({"error": str(e), "purged": purged}, status=500)
        # v0.6.4 — Sprint 3B : seed initial mastery depuis le diagnostic
        if parsed.path == "/api/diagnostic/seed":
            body = self._read_body()
            pid = (body.get("profile_id") or "").strip()
            results = body.get("results") or []
            if not pid or pid == "__guest__":
                return self._json({"error": "profile_id requis"}, status=400)
            if not isinstance(results, list):
                return self._json({"error": "results doit être une liste"}, status=400)
            try:
                from store import get_default_mastery_store
                ms = get_default_mastery_store()
                applied = 0
                for r in results:
                    if not isinstance(r, dict): continue
                    subj = r.get("subject")
                    skill_id = r.get("skill_id")
                    mastery = r.get("mastery")
                    if not subj or not skill_id or mastery is None: continue
                    try:
                        ms.set_mastery(pid, subj, skill_id, float(mastery))
                        applied += 1
                    except Exception as e:
                        sys.stderr.write(f"[diag-seed] {e}\n")
                # Log dans session_log (parent peut voir que le diag a été fait)
                try:
                    session_log.log_event(pid, "diagnostic_done", n_results=len(results), seeded=applied)
                except Exception: pass
                return self._json({"ok": True, "applied": applied, "received": len(results)})
            except Exception as e:
                return self._json({"error": str(e)}, status=500)
        if parsed.path == "/api/stt":
            qs = urllib.parse.parse_qs(parsed.query)
            language = (qs.get("language") or ["fr"])[0]
            # Whitelist langues Whisper (anti-abus)
            if language not in {"fr", "en", "es", "pt", "de", "it", "auto"}:
                return self._json({"error": f"language invalide: {language}"}, status=400)
            ln = int(self.headers.get("Content-Length", 0))
            if ln == 0:
                return self._json({"error": "empty audio"}, status=400)
            # Cap taille audio : 10 MB ≈ ~10 min audio raw (anti-DoS / abus upload)
            if ln > 10 * 1024 * 1024:
                return self._json({"error": "audio too large (max 10MB)"}, status=413)
            audio_bytes = self.rfile.read(ln)
            data_dir = ROOT / "data"
            data_dir.mkdir(exist_ok=True)
            # Sauvegarde fichier temp (faster-whisper accepte path)
            ext = ".webm" if self.headers.get("Content-Type", "").startswith("audio/webm") else ".wav"
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=data_dir) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name
            try:
                result = whisper_transcribe(tmp_path, language=language)
                return self._json(result)
            except Exception as e:
                sys.stderr.write(f"[serve-err] stt: {e}\n")
                return self._json({"error": str(e)}, status=500)
            finally:
                try: Path(tmp_path).unlink()
                except Exception: pass
        if parsed.path == "/api/tts":
            body = self._read_body()
            text = (body.get("text") or "").strip()
            voice = body.get("voice") or "fr-siwis"
            try:
                volume = float(body.get("volume", 1.0))
            except (TypeError, ValueError):
                volume = 1.0
            volume = max(0.0, min(2.0, volume))
            # v0.5.6 — speed param (clamp 0.6-1.6, default 1.0)
            try:
                speed = float(body.get("speed", 1.0))
            except (TypeError, ValueError):
                speed = 1.0
            speed = max(0.6, min(1.6, speed))
            # Validation INPUT (sécu) : cap longueur texte + whitelist voix
            if not text:
                return self._json({"error": "missing text"}, status=400)
            if len(text) > 2000:
                return self._json({"error": "text too long (max 2000 chars)"}, status=413)
            if voice not in VOICE_MAP:
                return self._json({"error": f"voice invalide (whitelist: {list(VOICE_MAP.keys())})"}, status=400)
            try:
                wav = piper_tts(text, voice, volume=volume, speed=speed)
                return self._wav(wav)
            except Exception as e:
                sys.stderr.write(f"[serve-err] tts: {e}\n")
                return self._json({"error": str(e)}, status=500)
        self.send_response(404)
        self.end_headers()


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """Threaded server : permet plusieurs requêtes simultanées.
    Critique pour SSE /api/chat (sinon bloque /api/avatars pendant 5-30s)."""
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    os.chdir(str(ROOT))
    (ROOT / "data").mkdir(exist_ok=True)
    # Phase 3 LLM live : init memory + safety audit
    memory_facts.set_memory_root(ROOT / "data" / "memory")
    safety.set_audit_path(ROOT / "data" / "logs" / "safety_audit.ndjson")
    # v0.5.3 — Étape 3 : init ProfileStore (utilisé par Étape 5 Settings drawer)
    from store import set_profile_root as _set_profile_root  # noqa: E402
    _set_profile_root(ROOT / "data")
    # v0.6.1 — Sprint 2A : init session_log (journal d'activité par profil enfant)
    session_log.set_root(ROOT / "data" / "sessions")
    # v0.6.2 — Sprint 3A : init skill_tree + mastery_store
    skill_tree.set_root(ROOT / "data" / "skill_trees")
    from store import set_mastery_root as _set_mastery_root  # noqa: E402
    _set_mastery_root(ROOT / "data" / "mastery")
    # v0.7.5 — Sprint 6 : init cloud_stats (compteur appels API par profil)
    cloud_stats.set_root(ROOT / "data" / "cloud_stats")
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as httpd:
        url = f"http://127.0.0.1:{PORT}/src/index.html"
        sys.stderr.write(f"[serve] ProjetEduc POC v0.7.10 (Cloud fix + mic indicator + avatar button) → {url}\n")
        sys.stderr.write(f"[serve] root: {ROOT}\n")
        sys.stderr.write(f"[serve] piper: {PIPER_EXE}\n")
        sys.stderr.write(f"[serve] ollama: http://{OLLAMA_HOST}:{OLLAMA_PORT} model={OLLAMA_MODEL}\n")
        sys.stderr.write(f"[serve] memory: {ROOT / 'data' / 'memory'}\n")
        sys.stderr.flush()
        httpd.serve_forever()
