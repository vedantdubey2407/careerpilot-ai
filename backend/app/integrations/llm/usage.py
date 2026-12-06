"""AI usage log: one `llm_calls` row per provider request (feature, model, outcome, latency, tokens).

Never stores prompts, completions, resume text or keys. The user id comes from the request (set by the auth
dependency) or from a background job; logging failures are swallowed so they can't break a request.
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar

from app.utils.logging import get_logger

log = get_logger(__name__)
_user: ContextVar[uuid.UUID | None] = ContextVar("llm_user", default=None)


def set_user(user_id: uuid.UUID | None) -> None:
    _user.set(user_id)


def classify(exc: BaseException | None) -> str:
    """Error category for an LLM failure (shown in observability; no provider text)."""
    if exc is None:
        return "unknown"
    text = f"{exc} {exc.__cause__ or ''}"
    m = re.search(r"HTTP (\d{3})", text)
    code = int(m.group(1)) if m else None
    if code == 429:
        return "rate_limit"
    if code in (401, 403):
        return "auth"
    if code == 404:
        return "model_not_found"
    if code is not None and code >= 500:
        return "provider_error"
    if code is not None:
        return "rejected"
    if "Timeout" in type(exc.__cause__).__name__ or "timed out" in text.lower():
        return "timeout"
    if "unexpected response" in text:
        return "bad_response"
    if "wrong format" in text:
        return "invalid_output"
    return "unavailable"


async def record(
    feature: str,
    model: str,
    *,
    ok: bool,
    latency_ms: float | None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    error_type: str | None = None,
) -> None:
    from app.database.session import get_sessionmaker
    from app.models import LLMCall

    try:
        async with get_sessionmaker()() as db:
            db.add(
                LLMCall(
                    user_id=_user.get(),
                    feature=feature[:60],
                    model=model[:200],
                    ok=ok,
                    error_type=error_type,
                    latency_ms=round(latency_ms, 1) if latency_ms is not None else None,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            )
            await db.commit()
    except Exception as exc:  # noqa: BLE001 - observability must never break the request
        log.warning("llm_usage_log_failed", error=type(exc).__name__)
