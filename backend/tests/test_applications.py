"""Application tracker: CRUD, status history, duplicates, reminders, sync with match feedback, isolation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.database.session import get_sessionmaker
from app.models import RecommendationFeedback
from tests.conftest import register_and_login
from tests.test_career_intel import R, seed


async def _h(client, auth_headers, email):
    return auth_headers(await register_and_login(client, email))


async def test_manual_entries_status_history_and_duplicates(client, auth_headers, app):  # noqa: ARG001
    h = await _h(client, auth_headers, "track@example.com")
    r = await client.post("/api/v1/applications", headers=h, json={"company": "Acme", "role": "Backend Intern"})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["status"] == "saved" and a["job_id"] is None and [x["status"] for x in a["status_history"]] == ["saved"]

    dup = await client.post("/api/v1/applications", headers=h, json={"company": " acme ", "role": "backend  intern"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_application"
    assert dup.json()["error"]["details"]["id"] == a["id"]
    missing = await client.post("/api/v1/applications", headers=h, json={"company": "Acme"})
    assert missing.status_code == 400

    u = (
        await client.patch(
            f"/api/v1/applications/{a['id']}",
            headers=h,
            json={
                "status": "applied",
                "note": "via careers page",
                "recruiter_name": "Priya",
                "recruiter_email": "priya@acme.com",
            },
        )
    ).json()
    assert u["status"] == "applied" and u["applied_at"] and u["recruiter_email"] == "priya@acme.com"
    assert u["status_history"][-1]["status"] == "applied" and u["status_history"][-1]["note"] == "via careers page"
    interview = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    u = (
        await client.patch(
            f"/api/v1/applications/{a['id']}", headers=h, json={"status": "interview", "interview_at": interview}
        )
    ).json()
    assert [x["status"] for x in u["status_history"]] == ["saved", "applied", "interview"]
    bad = await client.patch(f"/api/v1/applications/{a['id']}", headers=h, json={"recruiter_email": "nope"})
    assert bad.status_code == 422
    assert (await client.patch(f"/api/v1/applications/{a['id']}", headers=h, json={"company": " "})).status_code == 400

    lst = (await client.get("/api/v1/applications", headers=h)).json()
    assert lst["total"] == 1 and lst["counts"]["interview"] == 1 and lst["counts"]["saved"] == 0
    assert (await client.get("/api/v1/applications", headers=h, params={"q": "acme"})).json()["total"] == 1
    assert (await client.get("/api/v1/applications", headers=h, params={"status": "offer"})).json()["total"] == 0

    other = await _h(client, auth_headers, "other-track@example.com")
    assert (await client.get(f"/api/v1/applications/{a['id']}", headers=other)).status_code == 404
    assert (
        await client.patch(f"/api/v1/applications/{a['id']}", headers=other, json={"notes": "x"})
    ).status_code == 404
    assert (await client.get("/api/v1/applications", headers=other)).json()["total"] == 0
    assert (await client.delete(f"/api/v1/applications/{a['id']}", headers=h)).status_code == 200
    assert (await client.get("/api/v1/applications", headers=h)).json()["total"] == 0


async def test_reminders(client, auth_headers, app):  # noqa: ARG001
    h = await _h(client, auth_headers, "remind@example.com")
    now = datetime.now(UTC)
    mk = lambda c, d, s="applied": client.post(  # noqa: E731
        "/api/v1/applications",
        headers=h,
        json={"company": c, "role": "Dev", "status": s, "followup_at": (now + timedelta(days=d)).isoformat()},
    )
    await mk("Overdue Co", -2)
    await mk("Soon Co", 3)
    await mk("Later Co", 30)
    await mk("Closed Co", -1, "rejected")
    r = (await client.get("/api/v1/applications/reminders", headers=h)).json()
    assert [x["company"] for x in r] == ["Overdue Co", "Soon Co"]
    assert r[0]["followup_due"] is True and r[1]["followup_due"] is False


async def test_tracker_and_match_feedback_stay_in_step(client, auth_headers, app):  # noqa: ARG001
    j1, j2 = await seed("Backend Engineer", 2, [("python", R, 2)])
    h = await _h(client, auth_headers, "sync@example.com")

    # Saving a match creates the tracker entry; "applied" moves it forward; "saved" later doesn't move it back.
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": str(j1), "feedback": "saved"})
    items = (await client.get("/api/v1/applications", headers=h)).json()["items"]
    assert len(items) == 1 and items[0]["job_id"] == str(j1) and items[0]["status"] == "saved"
    assert items[0]["role"] == "Backend Engineer" and items[0]["status_history"][0]["by"] == "matches"
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": str(j1), "feedback": "applied"})
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": str(j1), "feedback": "saved"})
    a = (await client.get("/api/v1/applications", headers=h)).json()["items"][0]
    assert a["status"] == "applied" and a["applied_at"]
    # Dismissing doesn't touch the tracker.
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": str(j1), "feedback": "dismissed"})
    assert (await client.get("/api/v1/applications", headers=h)).json()["items"][0]["status"] == "applied"

    # One entry per job.
    dup = await client.post("/api/v1/applications", headers=h, json={"job_id": str(j1)})
    assert dup.status_code == 409

    # Adding a collected job in the tracker records the matching feedback.
    t = (await client.post("/api/v1/applications", headers=h, json={"job_id": str(j2), "status": "interested"})).json()
    assert t["company"] == "Co 1" and t["job_url"].startswith("https://example.test/") and t["job"]["is_active"]
    async with get_sessionmaker()() as db:
        fb = (
            (await db.execute(select(RecommendationFeedback).where(RecommendationFeedback.job_id == j2)))
            .scalars()
            .all()
        )
    assert [f.feedback.value for f in fb] == ["interested"]

    # Undoing match feedback removes an entry only the match created; removing a tracker entry clears feedback.
    j3 = (await seed("Backend Engineer", 1, []))[0]
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": str(j3), "feedback": "saved"})
    assert (await client.get("/api/v1/applications", headers=h)).json()["total"] == 3
    await client.delete(f"/api/v1/recommendations/feedback/{j3}", headers=h)
    assert (await client.get("/api/v1/applications", headers=h)).json()["total"] == 2
    await client.delete(f"/api/v1/applications/{t['id']}", headers=h)
    async with get_sessionmaker()() as db:
        fb = (
            (await db.execute(select(RecommendationFeedback).where(RecommendationFeedback.job_id == j2)))
            .scalars()
            .all()
        )
    assert fb == []
