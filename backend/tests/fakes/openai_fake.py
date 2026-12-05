"""TEST-ONLY scripted OpenAI-compatible provider (chat completions, tool calls, SSE streaming).

A `responder(body) -> dict` returns an assistant message: {"content": str} and/or
{"tool_calls": [{"name": ..., "args": {...}}]}. The fake renders it as a normal or streamed
(`"stream": true`) chat-completions response. Never used outside tests and the CI E2E fake server.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable

import httpx

_ids = itertools.count(1)


def _message(spec: dict) -> dict:
    msg: dict = {"role": "assistant", "content": spec.get("content")}
    if spec.get("tool_calls"):
        msg["tool_calls"] = [
            {
                "id": tc.get("id") or f"call_{next(_ids)}",
                "type": "function",
                "function": {"name": tc["name"], "arguments": json.dumps(tc.get("args", {}))},
            }
            for tc in spec["tool_calls"]
        ]
    return msg


def render(body: dict, spec: dict) -> httpx.Response:
    msg = _message(spec)
    usage = {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70}
    model = body.get("model", "test-model")
    if not body.get("stream"):
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": model,
                "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                "usage": usage,
            },
        )
    base = {"id": "chatcmpl-test", "object": "chat.completion.chunk", "created": 0, "model": model}
    chunks = []
    if msg.get("tool_calls"):
        delta = {
            "role": "assistant",
            "tool_calls": [{"index": i, **tc} for i, tc in enumerate(msg["tool_calls"])],
        }
        chunks.append({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
    if msg.get("content"):
        words = msg["content"].split(" ")
        for i, w in enumerate(words):
            piece = w + (" " if i < len(words) - 1 else "")
            chunks.append({**base, "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]})
    chunks.append({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage})
    text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=text.encode())


def transport(responder: Callable[[dict], dict], calls: list[dict] | None = None) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if calls is not None:
            calls.append(body)
        out = responder(body)
        return out if isinstance(out, httpx.Response) else render(body, out)

    return httpx.MockTransport(handle)


# ---- helpers for responders
def system_text(body: dict) -> str:
    return "\n".join(m.get("content") or "" for m in body["messages"] if m["role"] == "system")


def last_user(body: dict) -> str:
    for m in reversed(body["messages"]):
        if m["role"] == "user":
            c = m.get("content")
            return c if isinstance(c, str) else json.dumps(c)
    return ""


def tool_names(body: dict) -> list[str]:
    return [t["function"]["name"] for t in body.get("tools", [])]


def tool_results(body: dict) -> list[str]:
    return [m.get("content") or "" for m in body["messages"] if m["role"] == "tool"]
