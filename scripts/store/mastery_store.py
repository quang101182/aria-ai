# -*- coding: utf-8 -*-
"""MasteryStore — niveau de maîtrise par (profile_id, subject, skill_id).

Sprint 3A v0.6.2. Stockage : `data/mastery/{profile_id}.json`.
Schéma : { subject: { skill_id: { mastery: 0.0-1.0, attempts: int, correct: int,
                                  last_practiced: ISO, last_seen: ISO } } }

Mastery est calculé par EMA (Exponential Moving Average) à chaque tentative :
- Si correct : mastery = mastery * 0.7 + 1.0 * 0.3 (rapproche de 1)
- Si incorrect : mastery = mastery * 0.85 + 0.0 * 0.15 (descend lentement)

Permet une convergence rapide vers la maîtrise tout en étant pardonnant face
aux erreurs occasionnelles (cohérent avec pédagogie : 1 erreur ne casse pas tout).
"""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional


class MasteryStore(ABC):
    @abstractmethod
    def get_mastery_map(self, profile_id: str, subject: str) -> dict[str, float]:
        """Retourne { skill_id: mastery_0_1, ... } pour cette matière."""
        raise NotImplementedError

    @abstractmethod
    def record_attempt(self, profile_id: str, subject: str, skill_id: str, correct: bool) -> dict:
        """Enregistre une tentative + recalcule mastery (EMA). Retourne le record updated."""
        raise NotImplementedError

    @abstractmethod
    def get_full(self, profile_id: str) -> dict:
        """Retourne tout le mastery par matière pour le profil."""
        raise NotImplementedError


class LocalJsonMasteryStore(MasteryStore):
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, profile_id: str) -> Path:
        pid = re.sub(r"[^a-zA-Z0-9_-]", "_", (profile_id or "default").strip())[:64]
        return self.root / f"{pid}.json"

    def _load(self, profile_id: str) -> dict:
        p = self._path(profile_id)
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            return {}

    def _save(self, profile_id: str, data: dict) -> None:
        self._path(profile_id).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

    def get_mastery_map(self, profile_id: str, subject: str) -> dict[str, float]:
        data = self._load(profile_id)
        subj = data.get(subject, {})
        return {sid: float(rec.get("mastery", 0.0)) for sid, rec in subj.items()}

    def record_attempt(self, profile_id: str, subject: str, skill_id: str, correct: bool,
                       threshold: float = 0.85, elapsed_ms: int | None = None) -> dict:
        """Enregistre une tentative + EMA + ring buffer 10 dernières (Sprint 3C adaptive).
        Retourne le record + flag `skill_unlocked` si mastery vient de FRANCHIR le threshold.
        """
        data = self._load(profile_id)
        subj = data.setdefault(subject, {})
        rec = subj.setdefault(skill_id, {"mastery": 0.0, "attempts": 0, "correct": 0,
                                          "last_practiced": None, "last_seen": None,
                                          "recent": []})
        cur = float(rec.get("mastery", 0.0))
        was_below = cur < threshold
        if correct:
            new_mastery = min(1.0, cur * 0.7 + 0.3)
            rec["correct"] = int(rec.get("correct", 0)) + 1
        else:
            new_mastery = max(0.0, cur * 0.85)
        rec["mastery"] = round(new_mastery, 4)
        rec["attempts"] = int(rec.get("attempts", 0)) + 1
        # v0.6.6 Sprint 3C — ring buffer 10 dernières (correct, elapsed_ms)
        recent = list(rec.get("recent", []))
        recent.append({"c": bool(correct), "ms": int(elapsed_ms) if elapsed_ms else None,
                       "ts": datetime.now().isoformat(timespec='seconds')})
        if len(recent) > 10:
            recent = recent[-10:]
        rec["recent"] = recent
        now = datetime.now().isoformat(timespec='seconds')
        rec["last_practiced"] = now
        rec["last_seen"] = now
        self._save(profile_id, data)
        rec_out = dict(rec)
        rec_out["skill_unlocked"] = bool(was_below and new_mastery >= threshold)
        return rec_out

    def set_mastery(self, profile_id: str, subject: str, skill_id: str, value: float) -> None:
        """Force une valeur (utile pour le diagnostic initial)."""
        data = self._load(profile_id)
        subj = data.setdefault(subject, {})
        rec = subj.setdefault(skill_id, {"mastery": 0.0, "attempts": 0, "correct": 0,
                                          "last_practiced": None, "last_seen": None})
        rec["mastery"] = round(max(0.0, min(1.0, float(value))), 4)
        rec["last_seen"] = datetime.now().isoformat(timespec='seconds')
        self._save(profile_id, data)

    def get_full(self, profile_id: str) -> dict:
        return self._load(profile_id)


_default_store: Optional[MasteryStore] = None


def set_mastery_root(root: Path) -> MasteryStore:
    global _default_store
    _default_store = LocalJsonMasteryStore(root)
    return _default_store


def get_default_mastery_store() -> MasteryStore:
    if _default_store is None:
        raise RuntimeError("MasteryStore non initialisé : appeler set_mastery_root(path) d'abord")
    return _default_store
