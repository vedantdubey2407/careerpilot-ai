"""Structured JSON logging with sensitive-field redaction.

Resume text, tokens, passwords and API keys must never reach the logs. The redaction
processor drops/masks known sensitive keys and email/phone patterns in string values.
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

SENSITIVE_KEYS = {
    "password",
    "hashed_password",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "api_key",
    "secret",
    "resume_text",
    "extracted_text",
    "content",
    "answer",
}
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Phone-like candidates; redacted only if they contain 10-15 digits (so ISO dates/ids survive).
_PHONE_CANDIDATE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
SAFE_KEYS = {"event", "timestamp", "level", "request_id", "path", "method", "status", "latency_ms"}


def _mask_phone(m: re.Match[str]) -> str:
    digits = sum(c.isdigit() for c in m.group(0))
    return "[REDACTED_PHONE]" if 10 <= digits <= 15 else m.group(0)


def redact_value(v: Any) -> Any:
    if isinstance(v, str):
        v = _EMAIL.sub("[REDACTED_EMAIL]", v)
        return _PHONE_CANDIDATE.sub(_mask_phone, v)
    return v


def _redact(_: Any, __: str, event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for k in list(event_dict):
        if k.lower() in SENSITIVE_KEYS:
            event_dict[k] = "[REDACTED]"
        elif k not in SAFE_KEYS:
            event_dict[k] = redact_value(event_dict[k])
    return event_dict


def configure_logging(level: str = "INFO", json: bool = True) -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level.upper())
    renderer = structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            _redact,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
