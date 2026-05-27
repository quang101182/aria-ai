"""ProjetEduc — Couche d'abstraction LLM (mode local + opt-in cloud).

Architecture (15/05) :
- LLMProvider (interface ABC) : contract commun chat_stream() + tools schema.
- OllamaProvider : implémentation actuelle (Qwen 7b local, fil rouge cible grand public).
- AnthropicProvider, OpenAIProvider, MistralProvider : à venir (mode user clé opt-in).

Le code métier (serve._do_chat, quiz_engine) appelle LLMRouter, jamais un provider direct.
Permet d'ajouter / changer un provider sans réécrire le pipeline.
"""
from .provider import LLMProvider, Chunk, ChatOptions
from .ollama_provider import OllamaProvider
from .anthropic_provider import AnthropicProvider, estimate_cost_usd as anthropic_cost
from .openai_provider import OpenAIProvider, estimate_cost_usd as openai_cost
from .mistral_provider import MistralProvider, estimate_cost_usd as mistral_cost
from .router import LLMRouter, get_default_router

estimate_cost_usd = anthropic_cost

__all__ = [
    "LLMProvider", "Chunk", "ChatOptions",
    "OllamaProvider", "AnthropicProvider", "OpenAIProvider", "MistralProvider",
    "anthropic_cost", "openai_cost", "mistral_cost", "estimate_cost_usd",
    "LLMRouter", "get_default_router",
]
