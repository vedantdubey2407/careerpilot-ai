"""Security sweeps across the whole API: sign-in on every route, no cross-user access to any owned
resource, account deletion, and security headers. New routes are covered automatically by the first test."""

from __future__ import annotations

import re
import uuid

import pytest
from sqlalchemy import inspect, select, text

from app.database.session import get_sessionmaker
from app.models import Conversation, User
from tests.conftest import register_and_login
from tests.fixtures.resume_factory import build_pdf, resume_text
from tests.test_career_intel import R, seed, user

PUBLIC = {
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/system/status"),
    ("GET", "/health"),
    ("GET", "/ready"),
}


def _routes(app):
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            if m.upper() not in ("HEAD", "OPTIONS"):
                yield m.upper(), path


async def test_every_route_requires_sign_in(client, app):
    checked = 0
    for method, path in _routes(app):
        if (method, path) in PUBLIC or not path.startswith("/api/"):
            continue
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
        r = await client.request(method, url, json={})
        assert r.status_code == 401, f"{method} {path} -> {r.status_code}"
        checked += 1
    assert checked > 60  # the sweep really ran over the API
    # Public routes stay public, and a bogus token is refused everywhere.
    assert (await client.get("/api/v1/system/status")).status_code == 200
    bad = {"Authorization": "Bearer not-a-token"}
    assert (await client.get("/api/v1/applications", headers=bad)).status_code == 401


async def test_no_cross_user_access(client, auth_headers, app, mock_llm):  # noqa: ARG001
    [jid] = await seed("Backend Engineer", 1, [("python", R, 1)])
    a = await user(client, auth_headers, "owner@example.com")
    b = await user(client, auth_headers, "intruder@example.com")
    mock_llm(lambda body: {"title": "Summary", "content": "Backend developer building Python APIs."})

    app_ = (await client.post("/api/v1/applications", headers=a, json={"job_id": str(jid)})).json()
    rm = (
        await client.post("/api/v1/career/roadmap", headers=a, json={"skills": ["kafka"], "role": "backend developer"})
    ).json()
    iv = (
        await client.post("/api/v1/interviews/start", headers=a, json={"role": "backend developer", "count": 2})
    ).json()
    doc = (await client.post("/api/v1/documents/generate", headers=a, json={"kind": "professional_summary"})).json()
    up = await client.post(
        "/api/v1/resume/upload", headers=a, files={"file": ("cv.pdf", build_pdf(resume_text()), "application/pdf")}
    )
    resume_id = up.json()["resume"]["id"] if "resume" in up.json() else up.json()["id"]
    async with get_sessionmaker()() as db:
        conv = Conversation(
            user_id=(await db.execute(select(User.id).where(User.email == "owner@example.com"))).scalar_one(),
            thread_id=uuid.uuid4().hex,
            title="Mine",
        )
        db.add(conv)
        await db.commit()
        conv_id = conv.id

    owned = [
        ("GET", f"/api/v1/applications/{app_['id']}"),
        ("PATCH", f"/api/v1/applications/{app_['id']}"),
        ("DELETE", f"/api/v1/applications/{app_['id']}"),
        ("GET", f"/api/v1/career/roadmap/{rm['id']}"),
        ("PATCH", f"/api/v1/career/roadmap/{rm['id']}"),
        ("GET", f"/api/v1/career/roadmap/{rm['id']}/reassess"),
        ("PATCH", f"/api/v1/career/roadmap/{rm['id']}/milestones/{rm['milestones'][0]['id']}"),
        ("DELETE", f"/api/v1/career/roadmap/{rm['id']}"),
        ("GET", f"/api/v1/interviews/{iv['id']}"),
        ("DELETE", f"/api/v1/interviews/{iv['id']}"),
        ("GET", f"/api/v1/documents/{doc['id']}"),
        ("PATCH", f"/api/v1/documents/{doc['id']}"),
        ("GET", f"/api/v1/documents/{doc['id']}/export"),
        ("DELETE", f"/api/v1/documents/{doc['id']}"),
        ("GET", f"/api/v1/resume/{resume_id}"),
        ("GET", f"/api/v1/resume/{resume_id}/report"),
        ("DELETE", f"/api/v1/resume/{resume_id}"),
        ("GET", f"/api/v1/career/conversations/{conv_id}"),
        ("DELETE", f"/api/v1/career/conversations/{conv_id}"),
    ]
    for method, url in owned:
        r = await client.request(
            method, url, headers=b, json={"title": "x", "notes": "x"} if method == "PATCH" else None
        )
        assert r.status_code == 404, f"{method} {url} -> {r.status_code}"
    answer = await client.post(
        "/api/v1/interviews/answer",
        headers=b,
        json={"session_id": iv["id"], "question_id": iv["questions"][0]["id"], "answer": "x"},
    )
    assert answer.status_code == 404
    # Lists show nothing of A's, and A still has everything.
    for url in (
        "/api/v1/applications",
        "/api/v1/documents",
        "/api/v1/career/roadmap",
        "/api/v1/interviews/history",
        "/api/v1/resume",
        "/api/v1/career/conversations",
    ):
        body = (await client.get(url, headers=b)).json()
        items = body["items"] if isinstance(body, dict) else body
        assert items == [], url
    for method, url in owned:
        if method == "GET" and not url.endswith("/report"):  # the report exists once parsing finishes
            assert (await client.get(url, headers=a)).status_code == 200, url


async def test_account_deletion_removes_everything(client, auth_headers, app, mock_llm):  # noqa: ARG001
    from app.integrations.storage import get_storage

    [jid] = await seed("Backend Engineer", 1, [("python", R, 1)])
    h = await user(client, auth_headers, "leaving@example.com")
    keep = await user(client, auth_headers, "staying@example.com")
    mock_llm(lambda body: {"title": "Summary", "content": "Backend developer building Python APIs."})
    await client.post("/api/v1/applications", headers=h, json={"job_id": str(jid)})
    await client.post("/api/v1/applications", headers=keep, json={"job_id": str(jid)})
    await client.post("/api/v1/career/roadmap", headers=h, json={"skills": ["kafka"], "role": "backend developer"})
    await client.post("/api/v1/interviews/start", headers=h, json={"role": "backend developer", "count": 1})
    await client.post("/api/v1/documents/generate", headers=h, json={"kind": "professional_summary"})
    up = (
        await client.post(
            "/api/v1/resume/upload", headers=h, files={"file": ("cv.pdf", build_pdf(resume_text()), "application/pdf")}
        )
    ).json()
    async with get_sessionmaker()() as db:
        uid = (await db.execute(select(User.id).where(User.email == "leaving@example.com"))).scalar_one()
        key = (await db.execute(text("select storage_key from resumes where user_id = :u"), {"u": uid})).scalar_one()
    assert await get_storage().exists(key) if hasattr(get_storage(), "exists") else True

    wrong = await client.request("DELETE", "/api/v1/auth/me", headers=h, json={"password": "nope"})
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_password"
    ok = await client.request("DELETE", "/api/v1/auth/me", headers=h, json={"password": "Sup3rSecretPass"})
    assert ok.status_code == 200, ok.text
    assert (await client.get("/api/v1/auth/me", headers=h)).status_code == 401
    login = await client.post(
        "/api/v1/auth/login", json={"email": "leaving@example.com", "password": "Sup3rSecretPass"}
    )
    assert login.status_code == 401

    # No row anywhere still points at the user, and the resume file is gone.
    async with get_sessionmaker()() as db:
        conn = await db.connection()
        tables = await conn.run_sync(
            lambda c: [
                t
                for t in inspect(c).get_table_names()
                if "user_id" in {col["name"] for col in inspect(c).get_columns(t)}
            ]
        )
        for t in tables:
            n = (await db.execute(text(f"select count(*) from {t} where user_id = :u"), {"u": uid})).scalar_one()
            assert n == 0, t
    with pytest.raises(Exception):  # noqa: B017 - any storage "not found" error
        await get_storage().get(key)
    assert up
    # Other users are untouched.
    assert (await client.get("/api/v1/applications", headers=keep)).json()["total"] == 1


async def test_security_headers(client, app):  # noqa: ARG001
    r = await client.get("/api/v1/system/status")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer" and r.headers["cache-control"] == "no-store"
    _ = register_and_login
