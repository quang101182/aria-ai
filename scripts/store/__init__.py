"""ProjetEduc — Couche d'abstraction stockage (memory + profiles).

Architecture (15/05 — Étape 3 refacto) :
- MemoryStore  : ABC + LocalJsonMemoryStore (data/memory/{profile_id}.json, 1 fichier par enfant)
- ProfileStore : ABC + LocalJsonProfileStore (data/profiles.json, CRUD profils enfants)

Permet de basculer vers SQLite/SQLCipher Phase 8 sans toucher au métier.
Pattern : `from store import get_default_memory_store, get_default_profile_store`.
"""
from .memory_store import MemoryStore, LocalJsonMemoryStore, get_default_memory_store, set_memory_root
from .profile_store import ProfileStore, LocalJsonProfileStore, get_default_profile_store, set_profile_root
from .mastery_store import MasteryStore, LocalJsonMasteryStore, get_default_mastery_store, set_mastery_root

__all__ = [
    "MemoryStore", "LocalJsonMemoryStore", "get_default_memory_store", "set_memory_root",
    "ProfileStore", "LocalJsonProfileStore", "get_default_profile_store", "set_profile_root",
    "MasteryStore", "LocalJsonMasteryStore", "get_default_mastery_store", "set_mastery_root",
]
