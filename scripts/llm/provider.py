"""Interface abstraite LLMProvider — contract commun pour tous les backends."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Iterator, Optional


@dataclass
class ChatOptions:
    """Options de génération communes à tous les providers.
    Chaque provider adapte au format de son API (Ollama options, Anthropic params, etc.)."""
    temperature: float = 0.4
    max_tokens: int = 160
    stop: list[str] = field(default_factory=list)
    keep_alive: str = "10m"  # spécifique Ollama, ignoré par les autres


@dataclass
class Chunk:
    """Élément streamé par chat_stream(). Un seul des champs est rempli à la fois.

    Convention :
    - kind="text"      → delta texte incrémental dans `content`
    - kind="tool_call" → tool_call structuré dans `tool_name`+`tool_arguments`
    - kind="done"      → fin du stream, `eval_count` final
    - kind="error"     → erreur dans `error`
    """
    kind: str  # "text" | "tool_call" | "done" | "error"
    content: str = ""
    tool_name: str = ""
    tool_arguments: dict = field(default_factory=dict)
    eval_count: int = 0
    error: str = ""
    raw: dict = field(default_factory=dict)  # données brutes du provider


class LLMProvider(ABC):
    """Contract : chaque provider sait stream une conversation avec tools."""

    name: str = "base"

    @abstractmethod
    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict],
        options: Optional[ChatOptions] = None,
    ) -> Iterator[Chunk]:
        """Yield Chunk(...) au fur et à mesure de la génération.
        messages : format OpenAI [{role, content, ...}, ...]
        tools    : format OpenAI/Ollama [{type:"function", function:{name, description, parameters}}, ...]
        """
        raise NotImplementedError

    def supports_tool_calling(self) -> bool:
        """Le provider sait faire du tool_calling structuré ?"""
        return True

    def health_check(self) -> bool:
        """Test rapide : provider joignable + modèle chargé. Default True."""
        return True
