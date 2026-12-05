"""Tool-calling chat model for the LangGraph agents.

Same provider settings as `client.py` (OpenAI-compatible endpoint; OpenRouter by default). The primary
model falls back to LLM_FALLBACK_MODEL on errors. Tests route HTTP through the same transport override
as the JSON client, so agents are exercised end to end against scripted provider responses.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.config import get_settings
from app.integrations.llm import client as _client
from app.integrations.llm.client import LLMNotConfiguredError


def _model(name: str, temperature: float) -> ChatOpenAI:
    s = get_settings()
    headers = {}
    if s.LLM_PROVIDER == "openrouter":
        headers = {"HTTP-Referer": s.FRONTEND_URL, "X-Title": s.APP_NAME}
    kwargs: dict[str, Any] = {}
    if _client._transport_override is not None:
        kwargs["http_async_client"] = httpx.AsyncClient(transport=_client._transport_override)
    return ChatOpenAI(
        model=name,
        api_key=SecretStr(s.llm_api_key or ""),
        base_url=s.llm_base_url,
        timeout=s.LLM_TIMEOUT_SECONDS,
        max_retries=s.LLM_MAX_RETRIES,
        temperature=temperature,
        default_headers=headers or None,
        stream_usage=True,
        http_socket_options=(),  # keep httpx proxy auto-detection (HTTPS_PROXY etc.)
        **kwargs,
    )


def chat_models(temperature: float = 0.2) -> list[BaseChatModel]:
    s = get_settings()
    if not s.llm_configured:
        raise LLMNotConfiguredError(
            "The assistant needs an AI provider. Set LLM_PROVIDER, LLM_API_KEY (or OPENROUTER_API_KEY) and LLM_MODEL."
        )
    return [_model(m, temperature) for m in (s.LLM_MODEL, s.LLM_FALLBACK_MODEL) if m]


def with_tools(tools: Sequence[BaseTool], temperature: float = 0.2) -> Runnable:
    """Primary model with tools bound, falling back to the fallback model (same tools) on error."""
    primary, *rest = chat_models(temperature)
    bound = primary.bind_tools(list(tools))
    return bound.with_fallbacks([m.bind_tools(list(tools)) for m in rest]) if rest else bound


def plain(temperature: float = 0.2) -> Runnable:
    primary, *rest = chat_models(temperature)
    return primary.with_fallbacks(rest) if rest else primary
