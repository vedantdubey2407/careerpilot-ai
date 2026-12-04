from __future__ import annotations

import pytest

from tests.conftest import register_and_login

pytestmark = pytest.mark.asyncio


async def test_register_login_me(client, auth_headers):
    tokens = await register_and_login(client, "a@example.com")
    assert tokens["token_type"] == "bearer" and tokens["refresh_token"]
    r = await client.get("/api/v1/auth/me", headers=auth_headers(tokens))
    assert r.status_code == 200
    assert r.json()["email"] == "a@example.com"


async def test_duplicate_email_is_conflict(client):
    await register_and_login(client, "dup@example.com")
    r = await client.post("/api/v1/auth/register", json={"email": "DUP@example.com", "password": "Another1pass"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


async def test_weak_password_rejected(client):
    r = await client.post("/api/v1/auth/register", json={"email": "w@example.com", "password": "onlyletters"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_wrong_password_and_unknown_user_same_error(client):
    await register_and_login(client, "b@example.com")
    r1 = await client.post("/api/v1/auth/login", json={"email": "b@example.com", "password": "wrongpass1"})
    r2 = await client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrongpass1"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["error"] == r2.json()["error"]


async def test_password_is_hashed_not_stored_plain(client):
    from sqlalchemy import select

    from app.database.session import get_sessionmaker
    from app.models import User

    await register_and_login(client, "h@example.com", "PlainText123")
    async with get_sessionmaker()() as db:
        user = (await db.execute(select(User).where(User.email == "h@example.com"))).scalar_one()
    assert user.hashed_password.startswith("$argon2id$")
    assert "PlainText123" not in user.hashed_password


async def test_refresh_rotation_and_reuse_detection(client):
    tokens = await register_and_login(client, "r@example.com")
    old = tokens["refresh_token"]

    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 200
    new = r.json()["refresh_token"]
    assert new != old

    # Reusing the rotated token is treated as theft -> 401 and the family is revoked.
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 401 and r.json()["error"]["code"] == "refresh_reuse"
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": new})
    assert r.status_code == 401


async def test_refresh_via_cookie(client):
    await register_and_login(client, "c@example.com")
    # httpx client keeps the httpOnly cookie set at login
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text


async def test_logout_revokes_refresh(client):
    tokens = await register_and_login(client, "l@example.com")
    r = await client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    r = await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


async def test_invalid_and_missing_tokens(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    r = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


async def test_auth_rate_limit(client, monkeypatch):
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        codes = [
            (await c.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "x"})).status_code
            for _ in range(5)
        ]
    get_settings.cache_clear()
    assert codes[:3] == [401, 401, 401]
    assert 429 in codes[3:]


async def test_refresh_not_subject_to_strict_auth_limit(client, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.config import get_settings
    from app.main import create_app

    tokens = await register_and_login(client, "rl@example.com")
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        token = tokens["refresh_token"]
        for _ in range(4):
            r = await c.post("/api/v1/auth/refresh", json={"refresh_token": token})
            assert r.status_code == 200, r.text
            token = r.json()["refresh_token"]
    get_settings.cache_clear()
