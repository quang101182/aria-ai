# -*- coding: utf-8 -*-
"""ProjetEduc — Journal d'activité par profil enfant (Sprint 2A, v0.6.1).

Append-only `data/sessions/{profile_id}.ndjson` (1 ligne = 1 événement JSON).
Le parent consulte l'historique via le drawer (section "📊 Activité").

Events tracés :
- chat_turn   : {ts, profile_id, locale, eval_count, tools, subjects, elapsed_ms, msg_len}
- tts_speak   : {ts, profile_id, voice, speed, text_len}
- avatar_load : {ts, profile_id, avatar_key}

Cap volume : 5000 lignes par profil, rotation FIFO.
Pas de chiffrement V0.6 (local-first, parent gère le device).
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

_ROOT: Optional[Path] = None
_MAX_LINES = 5000


def set_root(path: Path) -> None:
    global _ROOT
    _ROOT = Path(path)
    _ROOT.mkdir(parents=True, exist_ok=True)


def _path_for(profile_id: str) -> Optional[Path]:
    if _ROOT is None:
        return None
    pid = re.sub(r"[^a-zA-Z0-9_-]", "_", (profile_id or "default").strip())[:64]
    return _ROOT / f"{pid}.ndjson"


def log_event(profile_id: str, kind: str, **payload) -> bool:
    """Append une ligne JSON dans le journal du profil. Échec silencieux."""
    if _ROOT is None:
        return False
    if not profile_id or profile_id == "__guest__":
        return False
    p = _path_for(profile_id)
    if p is None:
        return False
    try:
        entry = {"ts": datetime.now().isoformat(timespec="seconds"), "kind": str(kind)[:32], **payload}
        line = json.dumps(entry, ensure_ascii=False)
        # Append + rotation FIFO si nécessaire
        if p.exists() and p.stat().st_size > 2_000_000:  # ~5000 lignes ≈ 2MB
            try:
                lines = p.read_text(encoding='utf-8').splitlines()
                if len(lines) > _MAX_LINES:
                    lines = lines[-(_MAX_LINES // 2):]  # garde la moitié récente
                    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            except Exception:
                pass
        with p.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        return True
    except Exception as e:
        sys.stderr.write(f"[session_log] err: {e}\n")
        return False


def read_recent(profile_id: str, limit: int = 200) -> list[dict]:
    """Retourne les N derniers événements du profil (ordre chronologique)."""
    if _ROOT is None:
        return []
    p = _path_for(profile_id)
    if p is None or not p.exists():
        return []
    try:
        lines = p.read_text(encoding='utf-8').splitlines()
        out = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        return out
    except Exception:
        return []


def aggregate(profile_id: str, days: int = 30) -> dict:
    """Stats agrégées sur les N derniers jours pour le dashboard parent.
    Retourne : { total_turns, total_minutes_estimated, tools_count: {name: n},
                 subjects_count: {subject: n}, recent_avatars: [...], days_active }.
    """
    events = read_recent(profile_id, limit=5000)
    if not events:
        return {"total_turns": 0, "total_minutes_estimated": 0, "tools_count": {},
                "subjects_count": {}, "recent_avatars": [], "days_active": 0,
                "first_seen": None, "last_seen": None}
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    events = [e for e in events if e.get("ts", "") >= cutoff]
    total_turns = 0
    total_elapsed_ms = 0
    tools_count: dict[str, int] = {}
    subjects_count: dict[str, int] = {}
    avatars = []
    days_set = set()
    first_seen = None
    last_seen = None
    for e in events:
        ts = e.get("ts", "")
        if ts:
            day_part = ts.split("T")[0]
            days_set.add(day_part)
            if first_seen is None or ts < first_seen:
                first_seen = ts
            if last_seen is None or ts > last_seen:
                last_seen = ts
        if e.get("kind") == "chat_turn":
            total_turns += 1
            total_elapsed_ms += int(e.get("elapsed_ms", 0) or 0)
            for t in (e.get("tools") or []):
                tools_count[t] = tools_count.get(t, 0) + 1
            for s in (e.get("subjects") or []):
                subjects_count[s] = subjects_count.get(s, 0) + 1
        elif e.get("kind") == "avatar_load":
            av = e.get("avatar_key")
            if av:
                avatars.append(av)
    # garde les 8 avatars les plus récents (dédup)
    recent_avatars = []
    seen = set()
    for a in reversed(avatars):
        if a not in seen:
            seen.add(a)
            recent_avatars.append(a)
            if len(recent_avatars) >= 8: break
    return {
        "total_turns": total_turns,
        "total_minutes_estimated": int(total_elapsed_ms / 60000),
        "tools_count": dict(sorted(tools_count.items(), key=lambda x: -x[1])[:20]),
        "subjects_count": dict(sorted(subjects_count.items(), key=lambda x: -x[1])[:10]),
        "recent_avatars": recent_avatars,
        "days_active": len(days_set),
        "first_seen": first_seen,
        "last_seen": last_seen,
    }


def detect_subjects(text: str) -> list[str]:
    """Détecte heuristiquement les matières évoquées dans le content user.
    Permet au backend de marquer chaque chat_turn avec un set de subjects.
    """
    if not text:
        return []
    t = text.lower()
    out = set()
    if re.search(r"\b(math|addition|soustraction|multiplication|division|calcul|fois|plus|moins|chiffre)\b", t):
        out.add("maths")
    if re.search(r"\b(saturne|jupiter|terre|lune|soleil|planete|planète|cosmos|galaxie|étoile|etoile|univers|fusée|fusee|astronaute)\b", t):
        out.add("cosmos")
    if re.search(r"\b(pays|continent|capital|france|europe|afrique|asie|amerique|amérique|carte|monde|géographie|geographie)\b", t):
        out.add("geographie")
    if re.search(r"\b(animal|animaux|chien|chat|dinosaure|oiseau|poisson|insecte|mammifère|mammifere|reptile)\b", t):
        out.add("animaux")
    if re.search(r"\b(corps|squelette|cœur|coeur|poumon|cerveau|muscle|os|sang|digestion|respiration)\b", t):
        out.add("sciences")
    if re.search(r"\b(histoire|roi|reine|guerre|moyen[- ]?age|antiquité|antiquite|napoléon|napoleon|révolution|revolution|préhistoire|prehistoire)\b", t):
        out.add("histoire")
    if re.search(r"\b(english|anglais|hello|good morning|yes|no|please|thank|hola|español|espagnol)\b", t):
        out.add("langues")
    return sorted(out)
