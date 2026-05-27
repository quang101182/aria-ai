"""AnthropicProvider — implémentation Claude via API Messages.

Sprint 6 v0.7.5. Validé par vote 3-LLM 14/05 :
- L'utilisateur paie sa propre clé API (saisie drawer parent)
- Routing transparent enfant (ne voit pas la différence local vs cloud)
- Fallback silencieux sur Qwen local si erreur
- Compteur coût € + appels visible drawer parent

API : https://docs.anthropic.com/en/api/messages
Default model : claude-sonnet-4-6 (équilibre qualité/coût pour pédagogie enfant)
"""
from __future__ import annotations

import http.client
import json
import sys
from typing import Iterator, Optional

from .provider import LLMProvider, Chunk, ChatOptions


# Prix Anthropic Sonnet 4.6 — à actualiser périodiquement
# Source : https://www.anthropic.com/pricing#api
PRICING_PER_MTOK = {
    "claude-sonnet-4-6":     {"input": 3.00, "output": 15.00},   # USD per million tokens
    "claude-opus-4-7":       {"input": 15.00, "output": 75.00},
    "claude-haiku-4-5":      {"input": 1.00, "output": 5.00},
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p = PRICING_PER_MTOK.get(model, PRICING_PER_MTOK["claude-sonnet-4-6"])
    return (input_tokens * p["input"] + output_tokens * p["output"]) / 1_000_000


class AnthropicProvider(LLMProvider):
    """Provider Anthropic Claude (HTTP API Messages).

    Supporte aussi le mode "gateway" pour proxy via base_url custom (ex. Cloudflare Worker proxy).
    - mode 'direct' (default) : api.anthropic.com + header x-api-key
    - mode 'gateway' : base_url custom + path prefix /api/claude + header Authorization: Bearer {api_key}
    """

    name = "anthropic"

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-5",
                 host: str = "api.anthropic.com", api_version: str = "2023-06-01",
                 path_prefix: str = "", auth_mode: str = "x-api-key"):
        self.api_key = api_key
        self.model = model
        self.host = host
        self.api_version = api_version
        self.path_prefix = path_prefix  # "" pour direct, "/api/claude" pour gateway
        self.auth_mode = auth_mode      # "x-api-key" ou "bearer"

    def supports_tool_calling(self) -> bool:
        return True

    def health_check(self) -> bool:
        return bool(self.api_key and len(self.api_key) > 20)

    def chat_stream(self, messages: list[dict], tools: list[dict],
                    options: Optional[ChatOptions] = None) -> Iterator[Chunk]:
        """Stream Anthropic Messages API → yields Chunk(...).
        Format Anthropic : system séparé de messages, tools dans body.
        On convertit le format Ollama-like (avec system dans messages[0]) au format Anthropic.
        """
        opts = options or ChatOptions()
        if not self.api_key:
            yield Chunk(kind="error", error="anthropic: API key absente")
            yield Chunk(kind="done", eval_count=0)
            return

        # Extrait le system prompt (Anthropic le veut séparé)
        # v0.8.9 — fix bug tool_use_id="auto" : convertit assistant Ollama-style
        # (content string + tool_calls[]) en blocks Anthropic [{type:text},{type:tool_use,id,name,input}]
        # et tool message → tool_result avec tool_use_id propagé depuis l'assistant précédent.
        system_prompt = None
        clean_messages = []
        for m in messages:
            role = m.get("role")
            if role == "system":
                if system_prompt is None: system_prompt = m.get("content", "")
                else: system_prompt += "\n\n" + (m.get("content", "") or "")
            elif role == "user":
                clean_messages.append({"role": "user", "content": m.get("content", "") or ""})
            elif role == "assistant":
                # Si l'assistant a des tool_calls (format Ollama: m["tool_calls"]),
                # on convertit en blocks Anthropic mixtes text + tool_use.
                tool_calls = m.get("tool_calls") or []
                text_content = m.get("content", "") or ""
                if tool_calls:
                    blocks = []
                    if text_content:
                        blocks.append({"type": "text", "text": text_content})
                    for tc in tool_calls:
                        fn = tc.get("function") or {}
                        tc_id = tc.get("id") or fn.get("id")
                        if not tc_id:
                            # Sans id, on skip ce tool_call (l'API rejette sinon).
                            # Cela ne devrait plus arriver depuis serve.py v0.8.9.
                            sys.stderr.write("[anthropic] WARN tool_call sans id, skip\n")
                            continue
                        clean_messages_args = fn.get("arguments") or tc.get("arguments") or {}
                        # arguments peut être string JSON (Ollama) ou dict (Anthropic) — normalise en dict
                        if isinstance(clean_messages_args, str):
                            try:
                                clean_messages_args = json.loads(clean_messages_args)
                            except Exception:
                                clean_messages_args = {}
                        blocks.append({
                            "type": "tool_use",
                            "id": tc_id,
                            "name": fn.get("name") or tc.get("name"),
                            "input": clean_messages_args,
                        })
                    if blocks:
                        clean_messages.append({"role": "assistant", "content": blocks})
                else:
                    clean_messages.append({"role": "assistant", "content": text_content})
            elif role == "tool":
                # Format Anthropic : tool_result → user message avec content list.
                # tool_use_id DOIT correspondre à l'id du bloc tool_use de l'assistant précédent.
                tu_id = m.get("tool_call_id") or m.get("tool_use_id") or m.get("id")
                if not tu_id:
                    sys.stderr.write("[anthropic] WARN tool message sans tool_call_id, skip\n")
                    continue
                clean_messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": tu_id,
                        "content": m.get("content", ""),
                    }],
                })
        if not clean_messages:
            yield Chunk(kind="error", error="anthropic: pas de message user/assistant")
            yield Chunk(kind="done", eval_count=0)
            return

        # Convertit tools Ollama format → Anthropic format
        anthropic_tools = []
        for t in (tools or []):
            fn = t.get("function") or {}
            anthropic_tools.append({
                "name": fn.get("name"),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            })

        payload = {
            "model": self.model,
            "max_tokens": max(64, min(4096, opts.max_tokens * 4)),  # Anthropic counte autrement
            "temperature": opts.temperature,
            "messages": clean_messages,
            "stream": True,
        }
        # Prompt caching ephemeral (TTL 5min) — pattern Anthropic standard.
        # Doc : https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching
        # Bénéficie aux 2 modes (harness + standalone cloud kid) : système Aria stable
        # tour à tour (template safety + capacities + profile + age + tools), seul le
        # memory_block change selon last_query (donc 1er tour cache_creation ~1.25x cost,
        # tours suivants cache_read ~0.1x cost ET TTFB réduit jusqu'à 50%).
        # Anthropic n'invalide PAS le cache si le suffixe (messages) change : il match
        # le préfixe le plus long. Donc cache hit même avec history qui grandit.
        if system_prompt:
            payload["system"] = [{
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }]
        if anthropic_tools:
            # cache_control sur le DERNIER tool : Anthropic cache tout ce qui précède
            # le marker (inclus). Donc tous les tools sont cached.
            tools_with_cache = [dict(t) for t in anthropic_tools]
            tools_with_cache[-1]["cache_control"] = {"type": "ephemeral"}
            payload["tools"] = tools_with_cache
        if opts.stop:
            # v0.7.7 — Anthropic refuse les stop_sequences whitespace-only ("\n\n\n").
            # On filtre + cap à 4.
            stops = [s for s in opts.stop if s and s.strip()][:4]
            if stops:
                payload["stop_sequences"] = stops

        conn = None
        try:
            conn = http.client.HTTPSConnection(self.host, timeout=60)
            headers = {
                "Content-Type": "application/json",
                "anthropic-version": self.api_version,
            }
            if self.auth_mode == "bearer":
                headers["Authorization"] = f"Bearer {self.api_key}"
            else:
                headers["x-api-key"] = self.api_key
            url_path = (self.path_prefix or "") + "/v1/messages"
            conn.request("POST", url_path,
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                         headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                err_body = resp.read()[:500].decode("utf-8", errors="replace")
                sys.stderr.write(f"[anthropic] HTTP {resp.status}: {err_body}\n")
                yield Chunk(kind="error", error=f"Anthropic HTTP {resp.status}: {err_body[:200]}")
                yield Chunk(kind="done", eval_count=0)
                return

            # Parse SSE stream Anthropic (events : message_start, content_block_start/delta/stop, message_delta, message_stop)
            buf = b""
            usage_input = 0
            usage_output = 0
            usage_cache_creation = 0  # tokens écrits dans le cache (1er tour ou cache miss)
            usage_cache_read = 0      # tokens lus du cache (= cache HIT, baisse latence)
            current_tool = None
            current_tool_json = ""
            stream_done = False
            while not stream_done:
                try:
                    data = resp.read1(4096)
                except Exception as e:
                    sys.stderr.write(f"[anthropic-read-err] {e}\n")
                    break
                if not data:
                    break
                buf += data
                while b"\n" in buf and not stream_done:
                    line, _, buf = buf.partition(b"\n")
                    line = line.strip()
                    if not line or line.startswith(b"event:") or line.startswith(b":"):
                        continue
                    if not line.startswith(b"data:"):
                        continue
                    raw = line[5:].strip().decode("utf-8", errors="replace")
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        ev = json.loads(raw)
                    except Exception:
                        continue
                    et = ev.get("type")
                    if et == "content_block_start":
                        cb = ev.get("content_block") or {}
                        if cb.get("type") == "tool_use":
                            current_tool = {"name": cb.get("name"), "id": cb.get("id")}
                            current_tool_json = ""
                    elif et == "content_block_delta":
                        delta = ev.get("delta") or {}
                        dtype = delta.get("type")
                        if dtype == "text_delta":
                            t = delta.get("text", "")
                            if t: yield Chunk(kind="text", content=t)
                        elif dtype == "input_json_delta" and current_tool:
                            current_tool_json += delta.get("partial_json", "") or ""
                    elif et == "content_block_stop":
                        if current_tool:
                            try:
                                args = json.loads(current_tool_json) if current_tool_json else {}
                            except Exception:
                                args = {}
                            yield Chunk(kind="tool_call", tool_name=current_tool["name"], tool_arguments=args,
                                        raw={"id": current_tool["id"]})
                            current_tool = None; current_tool_json = ""
                    elif et == "message_delta":
                        usage = ev.get("usage") or {}
                        if "output_tokens" in usage: usage_output = int(usage["output_tokens"])
                    elif et == "message_start":
                        msg = ev.get("message") or {}
                        usage = msg.get("usage") or {}
                        if "input_tokens" in usage: usage_input = int(usage["input_tokens"])
                        # Prompt caching usage — diagnostic hit/miss
                        if "cache_creation_input_tokens" in usage:
                            usage_cache_creation = int(usage["cache_creation_input_tokens"])
                        if "cache_read_input_tokens" in usage:
                            usage_cache_read = int(usage["cache_read_input_tokens"])
                    elif et == "message_stop":
                        stream_done = True
            # Estime le coût
            cost = estimate_cost_usd(self.model, usage_input, usage_output)
            # Log diagnostic cache hit/miss pour mesurer l'efficacité du prompt caching
            if usage_cache_creation or usage_cache_read:
                sys.stderr.write(
                    f"[anthropic-cache] input={usage_input} cache_creation={usage_cache_creation} "
                    f"cache_read={usage_cache_read} model={self.model}\n"
                )
            yield Chunk(kind="done", eval_count=usage_output,
                        raw={"usage_input": usage_input, "usage_output": usage_output,
                             "usage_cache_creation": usage_cache_creation,
                             "usage_cache_read": usage_cache_read,
                             "cost_usd": cost, "model": self.model})
        except Exception as e:
            sys.stderr.write(f"[anthropic-err] {type(e).__name__}: {e}\n")
            yield Chunk(kind="error", error=str(e))
            yield Chunk(kind="done", eval_count=0)
        finally:
            try:
                if conn: conn.close()
            except Exception: pass
