"""Recommendation generation, feedback and isolation (real Postgres + pgvector + Redis).

Uses the labelled sample dataset with the lexical (hashing) embedder."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.database.session import get_sessionmaker
from app.integrations.jobs.demo import DemoProvider
from app.models import CandidateProfile, Recommendation
from app.services.jobs.ingestion import IngestionService
from tests.conftest import register_and_login

pytestmark = pytest.mark.asyncio

BACKEND_PROFILE = {
    "location": "Bengaluru, India",
    "summary": "Final-year CS student building Python backends and APIs.",
    "education": [{"institution": "CMR Institute of Technology", "degree": "B.E.", "graduation_year": 2027}],
    "experience": [
        {
            "company": "Acme Labs",
            "title": "Backend Intern",
            "kind": "internship",
            "start": "Jun 2025",
            "end": "Aug 2025",
            "bullets": ["Built REST APIs with FastAPI and PostgreSQL"],
        }
    ],
    "projects": [
        {"name": "Job tracker", "technologies": ["Python", "FastAPI", "PostgreSQL", "Docker"]},
        {"name": "Chat app", "technologies": ["Python", "Redis"]},
    ],
    "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis", "Git", "SQL"],
}
PREFS = {
    "target_roles": ["Backend Engineer", "Python Developer"],
    "preferred_locations": ["Bengaluru"],
    "work_modes": ["onsite", "hybrid", "remote"],
    "employment_types": ["internship", "full_time"],
}


@pytest.fixture
async def demo(app, settings_env):  # noqa: ARG001
    settings_env(DEMO_JOBS_ENABLED="true")
    async with get_sessionmaker()() as db:
        await IngestionService(db).run([DemoProvider()], force=True)


async def _user(client, auth_headers, email, profile=True):
    h = auth_headers(await register_and_login(client, email))
    if profile:
        assert (await client.patch("/api/v1/profile/candidate", headers=h, json=BACKEND_PROFILE)).status_code == 200
        assert (await client.patch("/api/v1/profile/preferences", headers=h, json=PREFS)).status_code == 200
    return h


async def test_requires_profile(client, auth_headers, demo):  # noqa: ARG001
    h = await _user(client, auth_headers, "empty@example.com", profile=False)
    r = await client.post("/api/v1/recommendations/generate", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "profile_incomplete"
    assert (await client.post("/api/v1/recommendations/generate")).status_code == 401


async def test_generate_rank_and_explain(client, auth_headers, demo):  # noqa: ARG001
    h = await _user(client, auth_headers, "match@example.com")
    g = (await client.post("/api/v1/recommendations/generate", headers=h)).json()
    assert g["generated"] > 0 and g["semantic_available"] is True
    assert g["embedding_model"].startswith("hashing")
    assert any("lexical" in n for n in g["notes"])

    lst = (await client.get("/api/v1/recommendations", headers=h)).json()
    items = lst["items"]
    assert lst["total"] == g["generated"] and lst["generated_at"]
    assert lst["weights"] == {"skills": 0.3, "experience": 0.25, "semantic": 0.2, "location": 0.15, "preference": 0.1}
    scores = [i["score"] for i in items]
    assert scores == sorted(scores, reverse=True)
    titles = [i["job"]["title"] for i in items]
    # The backend intern posting in Bengaluru should beat clearly unrelated ones.
    assert titles[0] == "Backend Engineer Intern"
    assert titles.index("Backend Engineer Intern") < titles.index("Business Development Associate")
    assert titles.index("Python Developer Intern - Automation") < titles.index("Senior Data Scientist")

    top = items[0]
    assert top["job"]["is_demo"] and top["job"]["match_score"] == top["score"]
    assert "Python" in top["explanation"]["skills_matched"]
    assert top["explanation"]["summary"] and top["explanation"]["positives"]
    comps = top["components"]
    assert set(comps) == {"skills", "experience", "semantic", "location", "preference"}
    assert sum(c["contribution"] for c in comps.values()) == pytest.approx(top["score"], abs=0.1)

    d = (await client.get(f"/api/v1/recommendations/{top['id']}", headers=h)).json()
    assert d["breakdown"]["scoring_version"] == "match-v2"
    assert d["breakdown"]["weighted_score"] >= d["score"] and isinstance(d["breakdown"]["caps"], list)
    assert d["weighted_score"] >= d["score"] and isinstance(d["caps_applied"], list)
    skills = d["breakdown"]["components"]["skills"]["details"]["skills"]
    assert {"skill", "importance", "weight", "strength", "basis"} <= set(skills[0])

    # total_experience_months computed from the dated internship (Jun–Aug 2025 = 3 months)
    async with get_sessionmaker()() as db:
        p = (await db.execute(select(CandidateProfile))).scalars().one()
        assert p.total_experience_months == 3 and p.embedding is not None

    # Idempotent: regenerating doesn't duplicate rows
    await client.post("/api/v1/recommendations/generate", headers=h)
    async with get_sessionmaker()() as db:
        n = len((await db.execute(select(Recommendation))).scalars().all())
    assert n == g["generated"]


async def test_feedback_suppresses_and_filters(client, auth_headers, demo):  # noqa: ARG001
    h = await _user(client, auth_headers, "fb@example.com")
    await client.post("/api/v1/recommendations/generate", headers=h)
    items = (await client.get("/api/v1/recommendations", headers=h)).json()["items"]
    first, second, third = items[0]["job"]["id"], items[1]["job"]["id"], items[2]["job"]["id"]

    r = await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": first, "feedback": "saved"})
    assert r.status_code == 201 and r.json()["feedback"] == "saved"
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": second, "feedback": "dismissed"})
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": third, "feedback": "applied"})

    active = (await client.get("/api/v1/recommendations", headers=h)).json()["items"]
    assert second not in [i["job"]["id"] for i in active]
    saved = (await client.get("/api/v1/recommendations?status=saved", headers=h)).json()["items"]
    assert [i["job"]["id"] for i in saved] == [first] and saved[0]["feedback"] == "saved"
    new = (await client.get("/api/v1/recommendations?status=new", headers=h)).json()["items"]
    assert {first, second, third}.isdisjoint({i["job"]["id"] for i in new})

    # After regenerating, the dismissed job is gone entirely; saved/applied ones are kept.
    g = (await client.post("/api/v1/recommendations/generate", headers=h)).json()
    assert g["excluded_by_feedback"] == 1
    all_ids = {
        i["job"]["id"] for i in (await client.get("/api/v1/recommendations?status=all", headers=h)).json()["items"]
    }
    assert second not in all_ids and {first, third} <= all_ids

    # Feedback shows on job search/detail
    d = (await client.get(f"/api/v1/jobs/{first}", headers=h)).json()
    assert d["feedback"] == "saved" and d["match_score"] is not None

    # Latest feedback wins; undo removes it
    await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": first, "feedback": "interested"})
    assert (await client.get("/api/v1/recommendations?status=saved", headers=h)).json()["total"] == 0
    r = await client.delete(f"/api/v1/recommendations/feedback/{first}", headers=h)
    assert r.status_code == 200 and "2" in r.json()["message"]
    d = (await client.get(f"/api/v1/jobs/{first}", headers=h)).json()
    assert d["feedback"] is None

    # Validation
    bad = await client.post("/api/v1/recommendations/feedback", headers=h, json={"job_id": first, "feedback": "love"})
    assert bad.status_code == 422
    missing = await client.post(
        "/api/v1/recommendations/feedback",
        headers=h,
        json={"job_id": "00000000-0000-0000-0000-000000000001", "feedback": "saved"},
    )
    assert missing.status_code == 404


async def test_dismissed_company_lowers_similar_postings(client, auth_headers, demo):  # noqa: ARG001
    h = await _user(client, auth_headers, "co@example.com")
    await client.post("/api/v1/recommendations/generate", headers=h)
    items = (await client.get("/api/v1/recommendations?status=all", headers=h)).json()["items"]
    target = next(i for i in items if i["job"]["title"] == "Python Developer Intern - Automation")
    before = target["components"]["preference"]["score"]
    dismiss = next(i for i in items if i["job"]["title"] == "Backend Engineer Intern")
    await client.post(
        "/api/v1/recommendations/feedback", headers=h, json={"job_id": dismiss["job"]["id"], "feedback": "not_relevant"}
    )
    await client.post("/api/v1/recommendations/generate", headers=h)
    items = (await client.get("/api/v1/recommendations?status=all", headers=h)).json()["items"]
    after = next(i for i in items if i["job"]["id"] == target["job"]["id"])
    d = (await client.get(f"/api/v1/recommendations/{after['id']}", headers=h)).json()
    fb = d["breakdown"]["components"]["preference"]["details"]["feedback"]
    assert fb["disliked_count"] == 1 and fb["disliked_similarity"] is not None
    assert after["components"]["preference"]["score"] <= before


async def test_saving_from_search_adds_a_scored_match(client, auth_headers, demo):  # noqa: ARG001
    h = await _user(client, auth_headers, "savesearch@example.com")
    hit = (await client.post("/api/v1/jobs/search", headers=h, json={"query": "devops kubernetes"})).json()["hits"][0]
    assert hit["job"]["match_score"] is None
    await client.post(
        "/api/v1/recommendations/feedback", headers=h, json={"job_id": hit["job"]["id"], "feedback": "saved"}
    )
    saved = (await client.get("/api/v1/recommendations?status=saved", headers=h)).json()["items"]
    assert [i["job"]["id"] for i in saved] == [hit["job"]["id"]] and saved[0]["score"] > 0
    # Without a profile, feedback is still recorded
    h2 = await _user(client, auth_headers, "noprof@example.com", profile=False)
    r = await client.post(
        "/api/v1/recommendations/feedback", headers=h2, json={"job_id": hit["job"]["id"], "feedback": "saved"}
    )
    assert r.status_code == 201
    assert (await client.get(f"/api/v1/jobs/{hit['job']['id']}", headers=h2)).json()["feedback"] == "saved"


async def test_users_cannot_see_each_others_recommendations(client, auth_headers, demo):  # noqa: ARG001
    a = await _user(client, auth_headers, "a@example.com")
    b = await _user(client, auth_headers, "b@example.com")
    await client.post("/api/v1/recommendations/generate", headers=a)
    rec = (await client.get("/api/v1/recommendations", headers=a)).json()["items"][0]
    assert (await client.get(f"/api/v1/recommendations/{rec['id']}", headers=b)).status_code == 404
    assert (await client.get("/api/v1/recommendations", headers=b)).json()["total"] == 0
    await client.post(
        "/api/v1/recommendations/feedback", headers=a, json={"job_id": rec["job"]["id"], "feedback": "saved"}
    )
    d = (await client.get(f"/api/v1/jobs/{rec['job']['id']}", headers=b)).json()
    assert d["feedback"] is None and d["match_score"] is None


async def test_without_embeddings_scores_use_other_components(client, auth_headers, demo, settings_env):  # noqa: ARG001
    h = await _user(client, auth_headers, "noemb@example.com")
    settings_env(DEMO_JOBS_ENABLED="true", EMBEDDING_PROVIDER="none")
    g = (await client.post("/api/v1/recommendations/generate", headers=h)).json()
    assert g["semantic_available"] is False and g["generated"] > 0
    assert any("unavailable" in n for n in g["notes"])
    top = (await client.get("/api/v1/recommendations", headers=h)).json()["items"][0]
    assert top["components"]["semantic"]["score"] is None
    assert top["components"]["semantic"]["effective_weight"] == 0
