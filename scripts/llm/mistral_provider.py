"""MistralProvider — Mistral AI Chat Completions (Sprint 6 v0.7.9).

User paie sa propre clé (clé Mistral console.mistral.ai). API compat OpenAI-like.
Endpoint : https://api.mistral.ai/v1/chat/completions
Default model : mistral-small-latest (équilibre qualité/coût).
"""
from __future__ import annotations

import http.client
import json
import sys
from typing import Iterator, Optional

from .provider import LLMProvider, Chunk, ChatOptions


# Prix Mistral per million tokens (mai 2026, à actualiser)
PRICING_PER_MTOK = {
    "mistral-large-latest": {"input": 2.00, "output": 6.00},
    "mistral-small-latest": {"input": 0.20, "output": 0.60},
    "mistral-medium-latest": {"input": 0.40, "output": 2.00},
    "ministral-8b-latest":  {"input": 0.10, "output": 0.10},
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p = PRICING_PER_MTOK.get(model, PRICING_PER_MTOK["mistral-small-latest"])
    return (input_tokens * p["input"] + output_tokens * p["output"]) / 1_000_000


class MistralProvider(LLMProvider):
    """Provider Mistral Chat Completions (stream SSE, format OpenAI-compat)."""

    name = "mistral"

    def __init__(self, api_key: str, model: str = "mistral-small-latest",
                 host: str = "api.mistral.ai"):
        self.api_key = api_key
        self.model = model
        self.host = host

    def supports_tool_calling(self) -> bool:
        return True

    def health_check(self) -> bool:
        return bool(self.api_key and len(self.api_key) > 16)

    def chat_stream(self, messages: list[dict], tools: list[dict],
                    options: Optional[ChatOptions] = None) -> Iterator[Chunk]:
        opts = options or ChatOptions()
        if not self.api_key:
            yield Chunk(kind="error", error="mistral: API key absente")
            yield Chunk(kind="done", eval_count=0)
            return
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": opts.temperature,
            "max_tokens": max(64, min(2048, opts.max_tokens * 4)),
        }
        if tools:
            payload["tools"] = tools
        if opts.stop:
            stops = [s for s in opts.stop if s and s.strip()][:4]
            if stops: payload["stop"] = stops
        conn = None
        try:
            conn = http.client.HTTPSConnection(self.host, timeout=60)
            headers = {"Content-Type": "application/json",
                       "Authorization": f"Bearer {self.api_key}",
                       "Accept": "application/json"}
            conn.request("POST", "/v1/chat/completions",
                         body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                         headers=headers)
            resp = conn.getresponse()
            if resp.status != 200:
                err_body = resp.read()[:500].decode("utf-8", errors="replace")
                sys.stderr.write(f"[mistral] HTTP {resp.status}: {err_body}\n")
                yield Chunk(kind="error", error=f"Mistral HTTP {resp.status}: {err_body[:200]}")
                yield Chunk(kind="done", eval_count=0)
                return
            buf = b""
            usage_input = 0; usage_output = 0
            tool_buffers = {}
            stream_done = False
            while not stream_done:
                try:
                    data = resp.read1(4096)
                except Exception: break
                if not data: break
                buf += data
                while b"\n" in buf and not stream_done:
                    line, _, buf = buf.partition(b"\n")
                    line = line.strip()
                    if not line or not line.startswith(b"data:"): continue
                    raw = line[5:].strip().decode("utf-8", errors="replace")
                    if not raw: continue
                    if raw == "[DONE]":
                        stream_done = True; break
                    try: ev = json.loads(raw)
                    except Exception: continue
                    usage = ev.get("usage")
                    if usage:
                        usage_input = int(usage.get("prompt_tokens", 0))
                        usage_output = int(usage.get("completion_tokens", 0))
                    for ch in (ev.get("choices") or []):
                        delta = ch.get("delta") or {}
                        content = delta.get("content")
                        if content: yield Chunk(kind="text", content=content)
                        for tc in (delta.get("tool_calls") or []):
                            idx = tc.get("index", 0)
                            tid = tc.get("id") or f"tc_{idx}"
                            fn = tc.get("function") or {}
                            tb = tool_buffers.setdefault(tid, {"name": "", "args": ""})
                            if fn.get("name"): tb["name"] += fn["name"]
                            if fn.get("arguments"): tb["args"] += fn["arguments"]
                        if ch.get("finish_reason") and tool_buffers:
                            for tid, tb in tool_buffers.items():
                                try: args = json.loads(tb["args"]) if tb["args"] else {}
                                except Exception: args = {}
                                yield Chunk(kind="tool_call", tool_name=tb["name"],
                                            tool_arguments=args, raw={"id": tid})
                            tool_buffers = {}
            cost = estimate_cost_usd(self.model, usage_input, usage_output)
            yield Chunk(kind="done", eval_count=usage_output,
                        raw={"usage_input": usage_input, "usage_output": usage_output,
                             "cost_usd": cost, "model": self.model})
        except Exception as e:
            sys.stderr.write(f"[mistral-err] {type(e).__name__}: {e}\n")
            yield Chunk(kind="error", error=str(e))
            yield Chunk(kind="done", eval_count=0)
        finally:
            try:
                if conn: conn.close()
            except Exception: pass
