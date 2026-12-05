"""Integration test fixtures. Tests run against a real Postgres+pgvector database
(TEST_DATABASE_URL) migrated with Alembic, and a real Redis. No DB mocking."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://careerpilot:careerpilot@localhost:5432/careerpilot_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret-not-for-prod-0123456789"
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["API_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["AI_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["TASK_MODE"] = "inline"
os.environ["LLM_PROVIDER"] = "none"
# Deterministic lexical embeddings in tests (no model download). Real-model checks: docs/EVALUATION.md.
os.environ["EMBEDDING_PROVIDER"] = "hashing"
os.environ["DEMO_JOBS_ENABLED"] = "false"
os.environ["LOCAL_STORAGE_PATH"] = os.path.join(
    os.environ.get("TMPDIR", "/tmp"), f"careerpilot-test-storage-{os.getpid()}"
)

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def pytest_sessionstart(session):  # noqa: ARG001
    env = {**os.environ, "DATABASE_URL": TEST_DB}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, check=True, capture_output=True)


@pytest_asyncio.fixture
async def app():
    from app.config import get_settings

    get_settings.cache_clear()
    from app.integrations.storage import get_storage

    get_storage.cache_clear()
    from app.services.embedding_service import get_embedder

    get_embedder.cache_clear()
    from app.core.redis import close_redis, get_redis
    from app.database.session import dispose_engine, get_sessionmaker
    from app.main import create_app

    application = create_app()
    yield application
    async with get_sessionmaker()() as db:
        tables = (
            await db.execute(
                text(
                    "SELECT string_agg(quote_ident(tablename), ',') FROM pg_tables "
                    "WHERE schemaname='public' AND tablename NOT IN ('alembic_version', 'checkpoint_migrations')"
                )
            )
        ).scalar()
        await db.execute(text(f"TRUNCATE {tables} CASCADE"))
        await db.commit()
    await get_redis().flushdb()
    from app.agents.runtime import close_graph

    await close_graph()
    await dispose_engine()
    await close_redis()


@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def register_and_login(client: AsyncClient, email: str, password: str = "Sup3rSecretPass") -> dict:
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "T"})
    assert r.status_code == 201, r.text
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def auth_headers():
    def _h(tokens: dict) -> dict:
        return {"Authorization": f"Bearer {tokens['access_token']}"}

    return _h


@pytest.fixture
def mock_llm(monkeypatch):
    """Route LLM calls to an in-process fake (httpx.MockTransport). TEST-ONLY: never used outside tests.

    Usage: calls = mock_llm(handler) where handler(request_json) -> dict | httpx.Response.
    A dict is wrapped as a chat-completions response whose message content is json.dumps(dict).
    """
    import json

    import httpx

    from app.config import get_settings
    from app.integrations.llm.client import set_transport_for_tests

    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model-primary")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "test-model-fallback")
    monkeypatch.setenv("LLM_BASE_URL", "http://llm.test/v1")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    get_settings.cache_clear()
    calls: list[dict] = []

    def install(handler):
        def _handle(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            calls.append(body)
            out = handler(body)
            if isinstance(out, httpx.Response):
                return out
            content = out if isinstance(out, str) else json.dumps(out)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": content}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                },
            )

        set_transport_for_tests(httpx.MockTransport(_handle))
        return calls

    yield install
    set_transport_for_tests(None)
    get_settings.cache_clear()


@pytest.fixture
def provider_http(monkeypatch):
    """Serve recorded provider responses (httpx.MockTransport). TEST-ONLY.

    install({"substring-of-url": payload | callable(request) -> httpx.Response}); returns the request log.
    Unmatched URLs return 404. Request gaps between scopes are disabled for speed.
    """
    import httpx

    from app.integrations.jobs import base
    from app.integrations.jobs.adzuna import AdzunaProvider
    from app.integrations.jobs.arbeitnow import ArbeitnowProvider
    from app.integrations.jobs.greenhouse import GreenhouseProvider
    from app.integrations.jobs.lever import LeverProvider
    from app.integrations.jobs.remotive import RemotiveProvider

    for cls in (AdzunaProvider, ArbeitnowProvider, GreenhouseProvider, LeverProvider, RemotiveProvider):
        monkeypatch.setattr(cls, "request_gap_seconds", 0.0)
    monkeypatch.setattr(base.asyncio, "sleep", _no_sleep)
    seen: list[str] = []

    def install(routes: dict):
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            seen.append(url)
            for key in sorted(routes, key=len, reverse=True):
                if key in url:
                    out = routes[key]
                    return out(request) if callable(out) else httpx.Response(200, json=out)
            return httpx.Response(404, json={"error": "not found"})

        base.set_transport_for_tests(httpx.MockTransport(handler))
        return seen

    yield install
    base.set_transport_for_tests(None)


async def _no_sleep(*_a, **_k):
    return None


@pytest.fixture
def settings_env(monkeypatch):
    """Set env vars for one test and refresh cached settings/embedder."""
    from app.config import get_settings
    from app.services.embedding_service import get_embedder

    def apply(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, str(v))
        get_settings.cache_clear()
        get_embedder.cache_clear()

    yield apply
    get_settings.cache_clear()
    get_embedder.cache_clear()
