"""Fixed-window rate limiting backed by Redis.

Used as a FastAPI dependency so limits can differ per route group (stricter on auth).
If Redis is unreachable we fail open but log it — availability over strictness for a
career tool — except in production where AUTH limits fail closed.
"""

from __future__ import annotations

import time

from fastapi import Request
from redis.exceptions import RedisError

from app.config import get_settings
from app.core.errors import RateLimitError
from app.core.redis import get_redis
from app.utils.logging import get_logger

log = get_logger(__name__)


def _client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
    return ip


def rate_limiter(scope: str, limit_setting: str = "API_RATE_LIMIT_PER_MINUTE", fail_closed_in_prod: bool = False):
    """`limit_setting` names a Settings attribute, read per request so config changes apply."""

    async def _dep(request: Request) -> None:
        s = get_settings()
        limit = int(getattr(s, limit_setting))
        window = int(time.time() // 60)
        key = f"rl:{scope}:{_client_key(request)}:{window}"
        try:
            r = get_redis()
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, 65)
        except RedisError:
            log.warning("rate_limit_redis_unavailable", scope=scope)
            if fail_closed_in_prod and s.is_production:
                raise RateLimitError("Rate limiter unavailable; try again shortly") from None
            return
        if count > limit:
            raise RateLimitError(f"Too many requests. Limit is {limit}/minute.")

    return _dep
