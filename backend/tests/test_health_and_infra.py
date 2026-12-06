from __future__ import annotations

import pytest

from app.utils.logging import _redact


@pytest.mark.asyncio
async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_ready_checks_db_pgvector_redis(client):
    r = await client.get("/ready")
    body = r.json()
    assert r.status_code == 200, body
    assert body["checks"]["database"]["ok"]
    assert body["checks"]["pgvector"]["ok"]
    assert body["checks"]["redis"]["ok"]
    # Integrations are reported honestly, never claimed when unconfigured.
    assert "llm" in body["integrations"]


@pytest.mark.asyncio
async def test_error_envelope_and_request_id(client):
    r = await client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "http_error"
    assert r.headers.get("x-request-id")


@pytest.mark.asyncio
async def test_pgvector_hnsw_indexes_exist(app):  # noqa: ARG001
    from sqlalchemy import text

    from app.database.session import get_sessionmaker

    async with get_sessionmaker()() as db:
        rows = (
            (await db.execute(text("SELECT indexname FROM pg_indexes WHERE indexdef ILIKE '%hnsw%'"))).scalars().all()
        )
    assert {"ix_job_embeddings_hnsw", "ix_document_chunks_hnsw"} <= set(rows)


def test_log_redaction():
    out = _redact(None, "info", {"event": "x", "password": "p", "note": "mail me at a.b@c.com or +91 98765 43210"})
    assert out["password"] == "[REDACTED]"
    assert "a.b@c.com" not in out["note"] and "98765" not in out["note"]
    # Dates and ids must survive redaction.
    keep = _redact(None, "info", {"event": "x", "when": "2026-12-04", "id": "45b899440c7e49c6"})
    assert keep["when"] == "2026-12-04" and keep["id"] == "45b899440c7e49c6"


def test_production_refuses_default_secrets(monkeypatch):
    from app.config import Settings

    s = Settings(ENVIRONMENT="production")
    with pytest.raises(RuntimeError):
        s.assert_production_safe()


@pytest.mark.asyncio
async def test_system_status_reports_without_secrets(client):
    r = await client.get("/api/v1/system/status")
    assert r.status_code == 200
    body = r.json()
    assert body["integrations"]["llm"]["configured"] is False
    assert abs(sum(body["scoring_weights"].values()) - 1.0) < 1e-9
    assert "key" not in r.text.lower() and "secret" not in r.text.lower()


def test_production_refuses_unsafe_settings():
    import pytest

    from app.config import Settings

    strong = "x" * 40
    ok = dict(
        ENVIRONMENT="production",
        SECRET_KEY=strong,
        JWT_SECRET_KEY=strong,
        CORS_ORIGINS="https://careerpilot.example.com",
        FRONTEND_URL="https://careerpilot.example.com",
        DEMO_JOBS_ENABLED="false",
        STORAGE_PROVIDER="s3",
    )
    Settings(**ok).assert_production_safe()
    for bad in ({"JWT_SECRET_KEY": "short"}, {"CORS_ORIGINS": "*"}, {"DEMO_JOBS_ENABLED": "true"}):
        with pytest.raises(RuntimeError):
            Settings(**{**ok, **bad}).assert_production_safe()
    warns = Settings(
        **{**ok, "FRONTEND_URL": "http://x.example.com", "STORAGE_PROVIDER": "local"}
    ).production_warnings()
    assert any("https" in w for w in warns) and any("STORAGE_PROVIDER" in w for w in warns)
    assert Settings(ENVIRONMENT="development").production_warnings() == []
