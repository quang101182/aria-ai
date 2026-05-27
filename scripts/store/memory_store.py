"""MemoryStore — abstraction du stockage des facts mémoire par profil.

Implémentation actuelle : LocalJsonMemoryStore (1 JSON par profil dans data/memory/).
Implémentation future (Phase 8) : SqliteMemoryStore + SQLCipher si V1 cloud.

API minimale (le métier dans memory_facts.py utilise UNIQUEMENT ces 3 méthodes) :
- load(profile_id) -> dict  : retourne {"facts": [...]} (vide si profil inexistant)
- save(profile_id, mem)     : écrit atomiquement
- path_for(profile_id)      : pour debug / migration / backup
"""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional


class MemoryStore(ABC):
    """Contract : stockage clé/valeur scopé profile_id, payload = dict JSON."""

    @abstractmethod
    def load(self, profile_id: str) -> dict:
        raise NotImplementedError

    @abstractmethod
    def save(self, profile_id: str, mem: dict) -> None:
        raise NotImplementedError

    def path_for(self, profile_id: str) -> Optional[Path]:
        """Path physique de stockage si pertinent (utile debug/backup). None si N/A."""
        return None


class LocalJsonMemoryStore(MemoryStore):
    """Impl par défaut : 1 fichier JSON par profil (data/memory/{profile_id}.json).
    Pattern hérité de memory_facts.py v0.5.2 — sémantique identique.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _sanitize_pid(profile_id: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_-]", "_", (profile_id or "default").strip())[:64]

    def path_for(self, profile_id: str) -> Path:
        return self.root / f"{self._sanitize_pid(profile_id)}.json"

    def load(self, profile_id: str) -> dict:
        p = self.path_for(profile_id)
        if not p.exists():
            return {"facts": []}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {"facts": []}

    def save(self, profile_id: str, mem: dict) -> None:
        p = self.path_for(profile_id)
        p.write_text(json.dumps(mem, ensure_ascii=False, indent=2), encoding="utf-8")


_default_store: Optional[MemoryStore] = None


def set_memory_root(root: Path) -> MemoryStore:
    """Initialise le store par défaut (LocalJson) avec ce root. Idempotent."""
    global _default_store
    _default_store = LocalJsonMemoryStore(root)
    return _default_store


def get_default_memory_store() -> MemoryStore:
    """Singleton process-wide. Lève si set_memory_root() pas appelé."""
    if _default_store is None:
        raise RuntimeError("MemoryStore non initialisé : appeler set_memory_root(path) d'abord")
    return _default_store
