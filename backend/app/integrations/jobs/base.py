"""Job provider interface.

A provider turns one external source into `RawJob`s. Providers never write to the database and never
invent values: anything the source doesn't supply stays None. Normalisation happens in
app/services/jobs/normalize.py.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

import httpx

from app.config import get_settings
from app.utils.logging import get_logger

log = get_logger(__name__)

_transport_override: httpx.AsyncBaseTransport | None = None


def set_transport_for_tests(transport: httpx.AsyncBaseTransport | None) -> None:
    """Route provider HTTP through a test transport (recorded responses). Tests only."""
    global _transport_override
    _transport_override = transport


class ProviderError(Exception):
    """A provider couldn't be fetched. Ingestion records it and carries on with other providers."""


@dataclass
class RawJob:
    source: str
    external_id: str
    title: str
    company: str
    url: str
    description: str  # HTML or text as supplied; normalised later
    description_is_html: bool = True
    description_is_snippet: bool = False  # e.g. Adzuna returns only a snippet
    location: str | None = None
    posted_at: datetime | None = None
    work_mode_hint: str | None = None  # provider's own value: remote/hybrid/on-site/...
    employment_hint: str | None = None  # provider's own value: full_time/Internship/...
    category: str | None = None
    tags: list[str] = field(default_factory=list)
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    salary_text: str | None = None
    salary_is_estimated: bool = False
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class FetchResult:
    jobs: list[RawJob]
    # True when `jobs` is the provider's complete current list for this scope, so anything we
    # previously stored from this scope and didn't see now has been taken down (expired).
    complete: bool


class JobProvider(Protocol):
    name: str
    attribution: str  # shown next to every job from this source
    request_gap_seconds: float  # pause between scopes of the same provider (politeness / ToS)

    def scopes(self) -> list[str]: ...

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult: ...


def http_client() -> httpx.AsyncClient:
    s = get_settings()
    return httpx.AsyncClient(
        timeout=httpx.Timeout(s.JOB_PROVIDER_TIMEOUT_SECONDS, connect=10.0),
        headers={"User-Agent": f"{s.APP_NAME} job ingestion (+{s.FRONTEND_URL})", "Accept": "application/json"},
        follow_redirects=True,
        transport=_transport_override,
    )


async def get_json(client: httpx.AsyncClient, url: str, params: dict | None = None, *, retries: int = 2) -> Any:
    """GET JSON with bounded retries on 429/5xx/timeouts (honouring Retry-After up to 30s)."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = await client.get(url, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = exc
        else:
            if resp.status_code == 200:
                try:
                    return resp.json()
                except ValueError as exc:
                    raise ProviderError(f"{url}: response was not JSON") from exc
            if resp.status_code == 404:
                raise ProviderError(f"{url}: not found (check the board/company name)")
            if resp.status_code in (401, 403):
                raise ProviderError(f"{url}: access denied (HTTP {resp.status_code}); check credentials")
            if resp.status_code not in (429, 500, 502, 503, 504):
                raise ProviderError(f"{url}: HTTP {resp.status_code}")
            last = ProviderError(f"{url}: HTTP {resp.status_code}")
            if attempt < retries:
                try:
                    wait = min(30.0, float(resp.headers.get("Retry-After", 0)))
                except ValueError:
                    wait = 0.0
                await asyncio.sleep(max(wait, 1.0 * 2**attempt))
                continue
        if attempt < retries:
            await asyncio.sleep(1.0 * 2**attempt)
    raise ProviderError(f"{url}: unavailable after {retries + 1} attempts ({type(last).__name__})") from last


def parse_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    from datetime import UTC

    v = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def from_epoch(value: Any, *, millis: bool = False) -> datetime | None:
    from datetime import UTC

    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(n / 1000 if millis else n, tz=UTC)
