"""OpenAIProvider — implémentation OpenAI Chat Completions API (Sprint 6 v0.7.8).

User paie sa propre clé (sk-...). Aucun serveur author impliqué.
Endpoint : https://api.openai.com/v1/chat/completions (compat tools/function calling).
Default model : gpt-4o-mini (équilibre qualité/coût pour pédagogie enfant).
"""
from __future__ import annotations

import http.client
import json
import sys
from typing import Iterator, Optional

from .provider import LLMProvider, Chunk, ChatOptions


# Prix OpenAI per million tokens — actualiser périodiquement
PRICING_PER_MTOK = {
    "gpt-4o-mini":   {"input": 0.15, "output": 0.60},   # USD per Mtok
    "gpt-4o":        {"input": 2.50, "output": 10.00},
    "gpt-4.1":       {"input": 2.00, "output": 8.00},
    "gpt-4.1-mini":  {"input": 0.40, "output": 1.60},
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p = PRICING_PER_MTOK.get(model, PRICING_PER_MTOK["gpt-4o-mini"])
    return (input_tokens * p["input"] + output_tokens * p["output"]) / 1_000_000


class OpenAIProvider(LLMProvider):
    """Provider OpenAI Chat Completions (stream SSE)."""

    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini",
                 host: str = "api.openai.com"):
        self.api_key = api_key
        self.model = model
        self.host = host

    def supports_tool_calling(self) -> bool:
        return True

    def health_check(self) -> bool:
        return bool(self.api_key and len(self.api_key) > 20)

    def chat_stream(self, messages: list[dict], tools: list[dict],
                    options: Optional[ChatOptions] = None) -> Iterator[Chunk]:
        opts = options or ChatOptions()
        if not self.api_key:
            yield Chunk(kind="error", error="openai: API key absente")
            yield Chunk(kind="done", eval_count=0)
            return

        # OpenAI accepte le format messages[{role, content, ...}] directement (compat Ollama).
        # Conversion `tool` role → `tool` (OpenAI). `tool_calls` côté assistant déjà compat.
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},  # pour avoir usage à la fin
            "temperature": opts.temperature,
            "max_tokens": max(64, min(2048, opts.max_tokens * 4)),
        }
        if tools:
            # Format OpenAI : déjà compatible avec ce qu'on envoie (function calling)
            payload["tools"] = tools
        if opts.stop:
            stops = [s for s in opts.stop if s and s.strip()][:4]
            if stops: payload["stop"] = stops

        conn = None
        try:
            conn = http.client.HTTPSConnection(self.host, timeout=60)
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            }
            conn.request("POST", "/v1/chat/completions",
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                         headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                err_body = resp.read()[:500].decode("utf-8", errors="replace")
                sys.stderr.write(f"[openai] HTTP {resp.status}: {err_body}\n")
                yield Chunk(kind="error", error=f"OpenAI HTTP {resp.status}: {err_body[:200]}")
                yield Chunk(kind="done", eval_count=0)
                return

            buf = b""
            usage_input = 0
            usage_output = 0
            tool_buffers = {}   # tool_call_id → {name, args_str}
            stream_done = False
            while not stream_done:
                try:
                    data = resp.read1(4096)
                except Exception as e:
                    sys.stderr.write(f"[openai-read-err] {e}\n")
                    break
                if not data:
                    break
                buf += data
                while b"\n" in buf and not stream_done:
                    line, _, buf = buf.partition(b"\n")
                    line = line.strip()
                    if not line:
                        continue
                    if not line.startswith(b"data:"):
                        continue
                    raw = line[5:].strip().decode("utf-8", errors="replace")
                    if not raw:
                        continue
                    if raw == "[DONE]":
                        stream_done = True
                        break
                    try:
                        ev = json.loads(raw)
                    except Exception:
                        continue
                    # Usage (envoyé en dernier chunk si stream_options.include_usage)
                    usage = ev.get("usage")
                    if usage:
                        usage_input = int(usage.get("prompt_tokens", 0))
                        usage_output = int(usage.get("completion_tokens", 0))
                    choices = ev.get("choices") or []
                    for ch in choices:
                        delta = ch.get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield Chunk(kind="text", content=content)
                        # Tool calls (format OpenAI)
                        tcs = delta.get("tool_calls") or []
                        for tc in tcs:
                            idx = tc.get("index", 0)
                            tid = tc.get("id") or f"tc_{idx}"
                            fn = tc.get("function") or {}
                            tb = tool_buffers.setdefault(tid, {"name": "", "args": "", "idx": idx})
                            if fn.get("name"): tb["name"] += fn["name"]
                            if fn.get("arguments"): tb["args"] += fn["arguments"]
                        # Finish reason → flush tool_calls
                        if ch.get("finish_reason") and tool_buffers:
                            for tid, tb in tool_buffers.items():
                                try:
                                    args = json.loads(tb["args"]) if tb["args"] else {}
                                except Exception:
                                    args = {}
                                yield Chunk(kind="tool_call",
                                            tool_name=tb["name"], tool_arguments=args,
                                            raw={"id": tid})
                            tool_buffers = {}
            cost = estimate_cost_usd(self.model, usage_input, usage_output)
            yield Chunk(kind="done", eval_count=usage_output,
                        raw={"usage_input": usage_input, "usage_output": usage_output,
                             "cost_usd": cost, "model": self.model})
        except Exception as e:
            sys.stderr.write(f"[openai-err] {type(e).__name__}: {e}\n")
            yield Chunk(kind="error", error=str(e))
            yield Chunk(kind="done", eval_count=0)
        finally:
            try:
                if conn: conn.close()
            except Exception: pass
