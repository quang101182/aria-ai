"""ProfileStore — abstraction du stockage des profils enfants.

Implémentation actuelle : LocalJsonProfileStore (data/profiles.json, dict {id: profile}).
Implémentation future (Phase 8) : SqliteProfileStore + droit à l'oubli RGPD-K.

Schéma profile (Phase 1, sera enrichi Étape 5 — 11 champs validés par vote 3-LLM) :
{
  "id": "lucas_abc123",      # généré ou imposé
  "pseudo": "Lucas",
  "created_at": "2026-05-15T12:34:56",
  "updated_at": "2026-05-15T12:34:56",
  # Étape 5 (à venir) : dob, school_level, languages, interests, llm_pref, parent_password_hash,
  #                     screen_time_limit_min, pronoun_address ("neutral"/"masc"/"fem")
}

Le "__guest__" est un pseudo-id réservé : aucune persistance (read = vide, write = no-op).
"""
from __future__ import annotations

import json
import re
import secrets
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional

GUEST_PROFILE_ID = "__guest__"


def _is_guest(profile_id: str) -> bool:
    return (profile_id or "").strip() == GUEST_PROFILE_ID


class ProfileStore(ABC):
    """Contract : CRUD profils enfants."""

    @abstractmethod
    def list_all(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def get(self, profile_id: str) -> Optional[dict]:
        raise NotImplementedError

    @abstractmethod
    def create(self, pseudo: str, profile_id: Optional[str] = None) -> dict:
        raise NotImplementedError

    @abstractmethod
    def update(self, profile_id: str, **fields) -> Optional[dict]:
        raise NotImplementedError

    @abstractmethod
    def delete(self, profile_id: str) -> bool:
        """Droit à l'oubli — supprime profil + sa mémoire associée (à orchestrer ailleurs)."""
        raise NotImplementedError


class LocalJsonProfileStore(ProfileStore):
    """Impl par défaut : 1 fichier JSON central data/profiles.json.

    Concurrence : sérialisation read+write sans lock — un seul process (serveur HTTP local)
    suffit pour V0/V1 mono-utilisateur. Lock SQLite Phase 8.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "profiles.json"

    def _load(self) -> dict:
        if not self.path.exists():
            return {"profiles": {}}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"profiles": {}}

    def _save(self, data: dict) -> None:
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _sanitize_pid(profile_id: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_-]", "_", (profile_id or "").strip())[:64]

    def list_all(self) -> list[dict]:
        data = self._load()
        return list(data.get("profiles", {}).values())

    def get(self, profile_id: str) -> Optional[dict]:
        if _is_guest(profile_id):
            return None
        pid = self._sanitize_pid(profile_id)
        return self._load().get("profiles", {}).get(pid)

    def create(self, pseudo: str, profile_id: Optional[str] = None) -> dict:
        pseudo = (pseudo or "").strip()
        if not pseudo:
            raise ValueError("pseudo requis")
        if len(pseudo) > 40:
            raise ValueError("pseudo trop long (max 40)")
        data = self._load()
        profiles = data.get("profiles", {})
        if profile_id:
            pid = self._sanitize_pid(profile_id)
            if pid in profiles:
                raise ValueError(f"profile_id '{pid}' déjà utilisé")
        else:
            base = re.sub(r"[^a-zA-Z0-9]", "", pseudo.lower())[:20] or "child"
            pid = f"{base}_{secrets.token_hex(3)}"
            while pid in profiles:
                pid = f"{base}_{secrets.token_hex(3)}"
        now = datetime.now().isoformat(timespec="seconds")
        prof = {"id": pid, "pseudo": pseudo, "created_at": now, "updated_at": now}
        profiles[pid] = prof
        data["profiles"] = profiles
        self._save(data)
        return prof

    def update(self, profile_id: str, **fields) -> Optional[dict]:
        if _is_guest(profile_id):
            return None
        pid = self._sanitize_pid(profile_id)
        data = self._load()
        profiles = data.get("profiles", {})
        prof = profiles.get(pid)
        if not prof:
            return None
        protected = {"id", "created_at"}
        for k, v in fields.items():
            if k in protected:
                continue
            prof[k] = v
        prof["updated_at"] = datetime.now().isoformat(timespec="seconds")
        profiles[pid] = prof
        self._save(data)
        return prof

    def delete(self, profile_id: str) -> bool:
        if _is_guest(profile_id):
            return False
        pid = self._sanitize_pid(profile_id)
        data = self._load()
        profiles = data.get("profiles", {})
        if pid not in profiles:
            return False
        del profiles[pid]
        self._save(data)
        return True


_default_profile_store: Optional[ProfileStore] = None


def set_profile_root(root: Path) -> ProfileStore:
    """Initialise le ProfileStore par défaut. Idempotent."""
    global _default_profile_store
    _default_profile_store = LocalJsonProfileStore(root)
    return _default_profile_store


def get_default_profile_store() -> ProfileStore:
    if _default_profile_store is None:
        raise RuntimeError("ProfileStore non initialisé : appeler set_profile_root(path) d'abord")
    return _default_profile_store
