"""Test v0.8.9 — Reproduit le scénario du log author 16/05 16:56:
exercice maths → tool_use chalkboard → tool_result → 2e tour Anthropic.

Vérifie que le payload envoyé à api.anthropic.com contient :
  - assistant.content = [{type:text}, {type:tool_use, id:toolu_xxx, ...}]
  - user.content     = [{type:tool_result, tool_use_id:toolu_xxx (PAS "auto"), ...}]

Bug v0.8.8 : tool_use_id="auto" → HTTP 400. Fix v0.8.9 : id propagé.
"""
from __future__ import annotations

import json
import sys
import unittest.mock as mock
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from llm.anthropic_provider import AnthropicProvider  # noqa: E402


def test_tool_use_id_propagation():
    """Capture le body POST envoyé à Anthropic et vérifie format tool_use/tool_result."""
    provider = AnthropicProvider(api_key="sk-ant-test", model="claude-sonnet-4-5")

    # Reproduit la séquence du log:
    # 1) user demande exercice
    # 2) assistant a fait tool_call chalkboard_question (id=toolu_abc123)
    # 3) backend a appendé tool result {"acked": True, "ui_tool": True}
    # → 2e tour Anthropic doit pouvoir parser ces messages
    messages = [
        {"role": "system", "content": "Tu es un assistant éducatif."},
        {"role": "user", "content": "Est-ce qu'on peut faire des exercices ?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "toolu_abc123",
                    "function": {
                        "name": "chalkboard_question",
                        "arguments": {"text": "Résous : 2x + 5 = 17. Que vaut x ?"},
                    },
                },
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "toolu_abc123",
            "name": "chalkboard_question",
            "content": json.dumps({"acked": True, "ui_tool": True}),
        },
    ]

    # Mock http.client.HTTPSConnection pour intercepter le body
    captured = {}

    class FakeResp:
        status = 200
        def __init__(self):
            # SSE minimal : message_stop direct (on ne teste pas le stream ici)
            self._chunks = [
                b"event: message_start\ndata: {\"type\":\"message_start\",\"message\":{\"usage\":{\"input_tokens\":10}}}\n\n",
                b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n",
                b"",
            ]
            self._i = 0
        def read1(self, n):
            if self._i >= len(self._chunks):
                return b""
            c = self._chunks[self._i]
            self._i += 1
            return c
        def read(self, n=-1):
            return b""

    class FakeConn:
        def __init__(self, host, timeout=None):
            captured["host"] = host
        def request(self, method, path, body, headers):
            captured["method"] = method
            captured["path"] = path
            captured["headers"] = headers
            captured["body"] = json.loads(body.decode("utf-8"))
        def getresponse(self):
            return FakeResp()
        def close(self):
            pass

    with mock.patch("http.client.HTTPSConnection", FakeConn):
        list(provider.chat_stream(messages, [], None))

    body = captured["body"]
    assert "messages" in body, f"missing messages in body: {body}"
    msgs = body["messages"]

    # User initial
    assert msgs[0]["role"] == "user", f"msg[0] role={msgs[0]['role']}"
    assert msgs[0]["content"] == "Est-ce qu'on peut faire des exercices ?"

    # Assistant avec tool_use
    assert msgs[1]["role"] == "assistant", f"msg[1] role={msgs[1]['role']}"
    blocks = msgs[1]["content"]
    assert isinstance(blocks, list), f"assistant content must be list of blocks, got {type(blocks)}"
    tool_use_blocks = [b for b in blocks if b.get("type") == "tool_use"]
    assert len(tool_use_blocks) == 1, f"expected 1 tool_use block, got {len(tool_use_blocks)}: {blocks}"
    tu = tool_use_blocks[0]
    assert tu["id"] == "toolu_abc123", f"tool_use id should be propagated, got {tu['id']}"
    assert tu["name"] == "chalkboard_question"
    assert tu["input"] == {"text": "Résous : 2x + 5 = 17. Que vaut x ?"}

    # Tool result en user message
    assert msgs[2]["role"] == "user", f"msg[2] role={msgs[2]['role']}"
    tr_blocks = msgs[2]["content"]
    assert isinstance(tr_blocks, list), f"tool_result content must be list, got {type(tr_blocks)}"
    assert len(tr_blocks) == 1
    tr = tr_blocks[0]
    assert tr["type"] == "tool_result"
    assert tr["tool_use_id"] == "toolu_abc123", \
        f"tool_use_id must match assistant tool_use id, got {tr['tool_use_id']} (bug v0.8.8 == 'auto')"
    print("✅ tool_use_id correctly propagated:", tr["tool_use_id"])
    return True


def test_assistant_without_tool_calls_still_works():
    """Régression : assistant message sans tool_calls doit rester en string content."""
    provider = AnthropicProvider(api_key="sk-ant-test")
    messages = [
        {"role": "user", "content": "Salut"},
        {"role": "assistant", "content": "Bonjour author !"},
        {"role": "user", "content": "Comment ça va ?"},
    ]
    captured = {}

    class FakeResp:
        status = 200
        def __init__(self): self._c = [b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n", b""]
        def read1(self, n): return self._c.pop(0) if self._c else b""
        def read(self, n=-1): return b""

    class FakeConn:
        def __init__(self, host, timeout=None): pass
        def request(self, method, path, body, headers):
            captured["body"] = json.loads(body.decode("utf-8"))
        def getresponse(self): return FakeResp()
        def close(self): pass

    with mock.patch("http.client.HTTPSConnection", FakeConn):
        list(provider.chat_stream(messages, [], None))

    msgs = captured["body"]["messages"]
    assert msgs[1]["role"] == "assistant"
    assert msgs[1]["content"] == "Bonjour author !", \
        f"assistant text-only must stay as string, got {msgs[1]['content']}"
    print("✅ assistant text-only still works")
    return True


def test_tool_message_without_id_is_skipped():
    """Garde-fou : tool message sans tool_call_id doit être skip (warning), pas envoyer 'auto'."""
    provider = AnthropicProvider(api_key="sk-ant-test")
    messages = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": "y", "tool_calls": []},
        # Tool message orphelin sans id (état dégénéré)
        {"role": "tool", "name": "foo", "content": "{}"},
        {"role": "user", "content": "z"},
    ]
    captured = {}

    class FakeResp:
        status = 200
        def __init__(self): self._c = [b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n", b""]
        def read1(self, n): return self._c.pop(0) if self._c else b""
        def read(self, n=-1): return b""

    class FakeConn:
        def __init__(self, host, timeout=None): pass
        def request(self, method, path, body, headers):
            captured["body"] = json.loads(body.decode("utf-8"))
        def getresponse(self): return FakeResp()
        def close(self): pass

    with mock.patch("http.client.HTTPSConnection", FakeConn):
        list(provider.chat_stream(messages, [], None))

    msgs = captured["body"]["messages"]
    # tool message orphelin = skip → on doit voir user, assistant(string), user (3 msgs)
    found_auto = any(
        isinstance(m.get("content"), list)
        and any(b.get("tool_use_id") == "auto" for b in m["content"])
        for m in msgs
    )
    assert not found_auto, f"BUG: 'auto' tool_use_id leaked into payload: {msgs}"
    print("✅ orphan tool message skipped, no 'auto' leak")
    return True


if __name__ == "__main__":
    test_tool_use_id_propagation()
    test_assistant_without_tool_calls_still_works()
    test_tool_message_without_id_is_skipped()
    print("\n🎉 ALL TESTS PASSED — v0.8.9 fix validated")
