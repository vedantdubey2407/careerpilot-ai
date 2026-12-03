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
                    "WHERE schemaname='public' AND tablename <> 'alembic_version'"
                )
            )
        ).scalar()
        await db.execute(text(f"TRUNCATE {tables} CASCADE"))
        await db.commit()
    await get_redis().flushdb()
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
