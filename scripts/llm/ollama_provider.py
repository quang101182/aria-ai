"""OllamaProvider — implémentation locale (Qwen 7b par défaut, cible grand public).

Extrait depuis serve._do_chat (15/05). Code 100% local, pas de cloud, pas de clé API.
Bug-fixes intégrés depuis v0.1.0 :
- resp.read1() pour décoder Transfer-Encoding: chunked (pas resp.fp.readline())
- Defensive isinstance() checks contre lignes JSONL malformées
- Connection: close header pour fix urllib post-stream
"""
from __future__ import annotations

import http.client
import json
import sys
from typing import Iterator, Optional

from .provider import LLMProvider, Chunk, ChatOptions


class OllamaProvider(LLMProvider):
    """Provider Ollama local (HTTP /api/chat streaming JSONL)."""

    name = "ollama"

    def __init__(self, host: str = "localhost", port: int = 11434,
                 model: str = "qwen2.5:7b-instruct-q4_K_M"):
        self.host = host
        self.port = port
        self.model = model

    def health_check(self) -> bool:
        """Ping /api/tags. Retourne True si Ollama joignable + modèle dans la liste."""
        try:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=3)
            conn.request("GET", "/api/tags")
            resp = conn.getresponse()
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            models = {m.get("name") for m in data.get("models", [])}
            conn.close()
            return self.model in models or any(self.model in m for m in models)
        except Exception:
            return False

    def chat_stream(
        self,
        messages: list[dict],
        tools: list[dict],
        options: Optional[ChatOptions] = None,
    ) -> Iterator[Chunk]:
        """Stream Ollama → yields Chunk(...). Pattern de serve.py._do_chat."""
        opts = options or ChatOptions()
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "tools": tools,
            "options": {
                "temperature": opts.temperature,
                "num_predict": opts.max_tokens,
                "stop": opts.stop,
                "keep_alive": opts.keep_alive,
            },
        }
        conn = None
        try:
            conn = http.client.HTTPConnection(self.host, self.port, timeout=120)
            conn.request(
                "POST", "/api/chat",
                body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            resp = conn.getresponse()
            if resp.status != 200:
                err_body = resp.read()[:300].decode("utf-8", errors="replace")
                sys.stderr.write(f"[ollama] HTTP {resp.status}: {err_body}\n")
                yield Chunk(kind="error", error=f"Ollama HTTP {resp.status}", raw={"body": err_body})
                yield Chunk(kind="done", eval_count=0)
                return

            # Stream chunked JSONL — resp.read1() décode Transfer-Encoding: chunked.
            buf = b""
            stream_done = False
            while not stream_done:
                try:
                    data = resp.read1(4096)
                except Exception as e:
                    sys.stderr.write(f"[ollama-read1-err] {e}\n")
                    break
                if not data:
                    break
                buf += data
                while b"\n" in buf and not stream_done:
                    line, _, buf = buf.partition(b"\n")
                    if not line.strip():
                        continue
                    try:
                        chunk_obj = json.loads(line.decode("utf-8"))
                    except Exception:
                        continue
                    if not isinstance(chunk_obj, dict):
                        sys.stderr.write(f"[ollama-warn] non-dict chunk skipped: {chunk_obj!r}\n")
                        continue
                    msg = chunk_obj.get("message")
                    if not isinstance(msg, dict):
                        msg = {}

                    # Tool calls structurés (Ollama function calling)
                    tcs = msg.get("tool_calls")
                    if isinstance(tcs, list):
                        for tc in tcs:
                            if not isinstance(tc, dict):
                                continue
                            fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                            # v0.8.21 — normalize tool_name en minuscules (Qwen 7B Q4 capitalise
                            # parfois `Remember_fact` au lieu de `remember_fact` → tool rejeté).
                            tname = (fn.get("name") or "").strip().lower()
                            targs = fn.get("arguments", {})
                            if isinstance(targs, str):
                                try:
                                    targs = json.loads(targs)
                                except Exception:
                                    targs = {}
                            if not isinstance(targs, dict):
                                targs = {}
                            if tname:
                                yield Chunk(kind="tool_call", tool_name=tname, tool_arguments=targs)

                    # Texte incrémental
                    content = msg.get("content", "") or ""
                    if content:
                        yield Chunk(kind="text", content=content)

                    if chunk_obj.get("done"):
                        yield Chunk(kind="done", eval_count=int(chunk_obj.get("eval_count", 0) or 0))
                        stream_done = True
                        break
        except Exception as e:
            sys.stderr.write(f"[ollama-err] {type(e).__name__}: {e}\n")
            yield Chunk(kind="error", error=str(e))
            yield Chunk(kind="done", eval_count=0)
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass
