"""LLMRouter — choisit le provider selon la préférence utilisateur + le mode.

Mode A (conversation libre) → provider local par défaut, tools complets.
Mode B (exercice scripté)   → provider local OU cloud opt-in, prompt minimal paraphrase.

À venir (Phase API externe) :
- profile.llm_preference = 'local' / 'claude' / 'openai' / 'mistral'
- LLMRouter.get_provider(profile) → instance correspondante
- Stockage chiffré clé API (DPAPI Windows, Keychain Mac)
"""
from __future__ import annotations

from typing import Optional

from .provider import LLMProvider
from .ollama_provider import OllamaProvider


class LLMRouter:
    """Sélectionne le provider à utiliser pour une session donnée."""

    def __init__(self):
        self._providers: dict[str, LLMProvider] = {}

    def register(self, key: str, provider: LLMProvider) -> None:
        self._providers[key] = provider

    def get_provider(self, preference: str = "local", *, fallback: bool = True) -> Optional[LLMProvider]:
        """Retourne le provider correspondant à la préférence.
        Si fallback=True et le provider demandé n'est pas dispo → fallback sur 'local'.
        """
        pref = (preference or "local").lower()
        p = self._providers.get(pref)
        if p and p.health_check():
            return p
        if fallback and pref != "local":
            p = self._providers.get("local")
            if p:
                return p
        return p

    def list_available(self) -> list[str]:
        """Liste des providers actuellement enregistrés ET joignables (health OK)."""
        return [k for k, p in self._providers.items() if p.health_check()]


_default_router: Optional[LLMRouter] = None


def get_default_router() -> LLMRouter:
    """Singleton process-wide. Initialise au 1er appel avec OllamaProvider local."""
    global _default_router
    if _default_router is None:
        _default_router = LLMRouter()
        _default_router.register("local", OllamaProvider())
    return _default_router
