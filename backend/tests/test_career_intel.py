"""Skill gaps, market insights and learning roadmaps (real Postgres + Redis; LLM faked where used).

Postings here are synthetic TEST rows (source="test") inserted directly so sample sizes are exact."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.database.session import get_sessionmaker
from app.models import Job, JobSkill, LearningProgress
from app.models.enums import SkillImportance, WorkMode
from app.repositories.skill_repository import ensure_skills
from app.services.career import catalog, market
from app.services.career.roadmap import BANNED, schedule
from app.services.skills.taxonomy import get_taxonomy
from tests.conftest import register_and_login
from tests.test_recommendations_api import BACKEND_PROFILE, PREFS

R, P, M = SkillImportance.required, SkillImportance.preferred, SkillImportance.mentioned


@pytest.fixture(autouse=True)
def _fresh_market_cache():
    market.clear_cache()
    yield
    market.clear_cache()


async def seed(
    title: str,
    n: int,
    skills: list[tuple[str, SkillImportance, int]],
    *,
    location: str = "Bengaluru, Karnataka, India",
    country: str | None = "India",
    mode: WorkMode = WorkMode.onsite,
    days_ago: int = 3,
    active: bool = True,
) -> list[uuid.UUID]:
    """n postings titled `title`; skill (name, importance, k) is attached to the first k postings."""
    tax = get_taxonomy()
    now = datetime.now(UTC)
    ids = []
    async with get_sessionmaker()() as db:
        sid = await ensure_skills(db, [(s, tax.display(s), tax.category(s)) for s, _, _ in skills])
        for i in range(n):
            j = Job(
                source="test",
                external_id=uuid.uuid4().hex,
                title=title,
                company=f"Co {i}",
                location=location,
                country=country,
                work_mode=mode,
                description="TEST posting",
                url=f"https://example.test/{uuid.uuid4().hex}",
                posted_at=now - timedelta(days=days_ago),
                retrieved_at=now,
                last_seen_at=now,
                is_active=active,
                dedupe_hash=uuid.uuid4().hex,
            )
            db.add(j)
            await db.flush()
            for s, imp, k in skills:
                if i < k:
                    db.add(JobSkill(job_id=j.id, skill_id=sid[s], importance=imp))
            ids.append(j.id)
        await db.commit()
    return ids


async def user(client, auth_headers, email, profile=True, prefs=True):
    h = auth_headers(await register_and_login(client, email))
    if profile:
        assert (await client.patch("/api/v1/profile/candidate", headers=h, json=BACKEND_PROFILE)).status_code == 200
    if prefs:
        assert (await client.patch("/api/v1/profile/preferences", headers=h, json=PREFS)).status_code == 200
    return h


BACKEND_SKILLS = [("python", R, 25), ("docker", R, 15), ("kafka", P, 10), ("kubernetes", M, 6), ("aws", P, 12)]


# ---------------------------------------------------------------- market
async def test_market_counts_with_sample_sizes(client, auth_headers, app):  # noqa: ARG001
    await seed("Backend Engineer", 20, BACKEND_SKILLS)
    await seed("Backend Engineer", 5, BACKEND_SKILLS[:1], location="Remote", country=None, mode=WorkMode.remote)
    await seed("Senior Data Scientist", 6, [("python", R, 6), ("pandas", R, 6)])
    await seed("Software Engineer", 4, [("java", R, 4)])  # generic title: not counted as backend
    await seed("Backend Engineer", 3, BACKEND_SKILLS, active=False)  # closed postings don't count
    h = await user(client, auth_headers, "m@example.com", profile=False, prefs=False)

    m = (await client.get("/api/v1/career/market", headers=h, params={"role": "backend developer"})).json()
    assert m["role"] == "backend developer" and m["role_known"]
    assert m["sample_size"] == 25 and m["sufficient"] and m["total_active_postings"] == 35
    top = {s["skill"]: s for s in m["skills"]}
    assert top["python"]["postings"] == 25 and top["python"]["share"] == 1.0
    assert top["docker"]["postings"] == 15 and top["docker"]["required_postings"] == 15
    assert top["kafka"]["required_postings"] == 0
    assert m["skills"][0]["skill"] == "python"
    assert {"skills": ["Docker", "Python"], "postings": 15, "share": 0.6} in m["combinations"]
    assert m["work_modes"]["remote"] == 5 and m["work_modes"]["onsite"] == 20
    assert m["locations"][0] == {"location": "Bengaluru", "postings": 20}  # remote postings aren't a city
    assert "25" in m["caveat"] and "not the whole job market" in m["caveat"]
    assert m["sources"] == {"test": 25}
    assert m["trends"]["available"] is False and "30 postings" in m["trends"]["reason"]

    # Location: Bangalore matches Bengaluru; "remote" means remote postings; a country matches too.
    b = (
        await client.get("/api/v1/career/market", headers=h, params={"role": "Backend", "location": "Bangalore"})
    ).json()
    assert b["sample_size"] == 20
    r = (await client.get("/api/v1/career/market", headers=h, params={"location": "remote"})).json()
    assert r["sample_size"] == 5 and r["role"] is None
    i = (await client.get("/api/v1/career/market", headers=h, params={"location": "India"})).json()
    assert i["sample_size"] == 30

    # Small samples are shown but flagged.
    ds = (await client.get("/api/v1/career/market", headers=h, params={"role": "data scientist"})).json()
    assert ds["sample_size"] == 6 and not ds["sufficient"] and "anecdotal" in ds["caveat"]

    roles = (await client.get("/api/v1/career/roles", headers=h)).json()
    sizes = {x["role"]: x["postings"] for x in roles["roles"]}
    assert sizes["backend developer"] == 25 and sizes["data scientist"] == 6 and roles["min_sample"] == 20


async def test_market_trends_need_two_full_windows(app):  # noqa: ARG001
    await seed("Backend Engineer", 32, [("python", R, 32), ("rust", P, 12)], days_ago=2)
    await seed("Backend Engineer", 31, [("python", R, 31), ("rust", P, 2)], days_ago=40, active=False)
    async with get_sessionmaker()() as db:
        m = await market.insights(db, "backend developer")
    t = m["trends"]
    assert t["available"] and t["recent"]["postings"] == 32 and t["previous"]["postings"] == 31
    rising = {r["skill"]: r for r in t["rising"]}
    assert rising["rust"]["recent_postings"] == 12 and rising["rust"]["previous_postings"] == 2
    assert "python" not in rising and not t["falling"]
    assert m["sample_size"] == 32  # the closed postings feed trends only


# ---------------------------------------------------------------- skill gaps
async def test_role_gaps_statuses_and_self_assessment(client, auth_headers, app):  # noqa: ARG001
    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    h = await user(client, auth_headers, "gap@example.com")
    g = (await client.get("/api/v1/career/skill-gaps", headers=h)).json()  # defaults to first target role
    assert g["profile_available"] and g["basis"]["mode"] == "role" and g["basis"]["role"] == "backend developer"
    assert g["basis"]["market"]["sample_size"] == 25 and g["basis"]["market"]["sufficient"]
    req = {r["skill"]: r for r in g["requirements"]}
    assert req["python"]["status"] == "not_assessed" and "project" in req["python"]["evidence"]
    assert req["kafka"]["status"] == "not_mentioned" and "doesn't mean you lack it" in req["kafka"]["evidence"]
    assert any("In 10 of 25 matching postings" in x for x in req["kafka"]["reasons"])
    gaps = [x["skill"] for x in g["gaps"]]
    assert "kafka" in gaps and "python" not in gaps and "docker" not in gaps
    assert [x["rank"] for x in g["gaps"]] == list(range(1, len(gaps) + 1))
    prios = [x["priority"] for x in g["gaps"]]
    assert prios == sorted(prios, reverse=True)
    kafka = next(x for x in g["gaps"] if x["skill"] == "kafka")
    assert kafka["exercise"] and kafka["estimated_hours"] > 0 and kafka["priority_label"] in {"high", "medium", "low"}
    # Never a readiness percentage.
    assert not any("readiness" in k or "percent" in k for k in g["summary"])
    assert g["summary"]["gaps"] == len(gaps)

    async def status(skill):
        r = (await client.get("/api/v1/career/skill-gaps", headers=h)).json()
        return next(x for x in r["requirements"] if x["skill"] == skill)

    # "I don't have it" → missing (distinct from not mentioned); still a gap.
    assert (
        await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "Kafka", "status": "lack"})
    ).status_code == 200
    assert (await status("kafka"))["status"] == "missing"
    # "I have it" → on the profile, no longer a gap, and counted by matching.
    await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "kafka", "status": "have"})
    k = await status("kafka")
    assert k["status"] == "not_assessed" and k["evidence"] == "Added by you"
    skills = {s["skill"] for s in (await client.get("/api/v1/profile/skills", headers=h)).json()}
    assert "Kafka" in skills
    # A level on a resume skill: needs improvement is a (smaller) gap.
    await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "Docker", "status": "needs_improvement"})
    d = (await client.get("/api/v1/career/skill-gaps", headers=h)).json()
    dock = next(x for x in d["gaps"] if x["skill"] == "docker")
    assert dock["status"] == "needs_improvement" and dock["priority"] == pytest.approx(
        dock["importance"] * 0.6, abs=1e-3
    )
    # Clearing a level on a resume skill puts it back as the resume had it (it isn't deleted).
    await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "docker", "status": "clear"})
    dk = await status("docker")
    assert dk["status"] == "not_assessed" and "resume" in dk["evidence"].lower()
    # Clear removes the user's own entry.
    await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "kafka", "status": "clear"})
    assert (await status("kafka"))["status"] == "not_mentioned"
    bad = await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "x", "status": "maybe"})
    assert bad.status_code == 422


async def test_high_demand_outside_the_baseline_outranks_rare_baseline_skills(client, auth_headers, app):  # noqa: ARG001
    # Kubernetes isn't in the backend baseline but most postings ask for it; MySQL is a baseline skill few ask for.
    await seed("Backend Engineer", 25, [("python", R, 25), ("kubernetes", P, 20), ("mysql", P, 2)])
    h = await user(client, auth_headers, "demand@example.com")
    g = (await client.get("/api/v1/career/skill-gaps", headers=h, params={"role": "backend developer"})).json()
    rank = {x["skill"]: x["rank"] for x in g["gaps"]}
    k8s = next(x for x in g["gaps"] if x["skill"] == "kubernetes")
    assert rank["kubernetes"] < rank["mysql"] and k8s["baseline"] is None and k8s["priority_label"] == "high"


async def test_gaps_need_a_role_and_say_when_no_profile(client, auth_headers, app):  # noqa: ARG001
    await seed("Backend Engineer", 5, BACKEND_SKILLS)
    h = await user(client, auth_headers, "none@example.com", profile=False, prefs=False)
    r = await client.get("/api/v1/career/skill-gaps", headers=h)
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_target_role"
    g = (await client.get("/api/v1/career/skill-gaps", headers=h, params={"role": "Backend Engineer"})).json()
    assert g["profile_available"] is False and g["gaps"] == []
    assert all(x["status"] == "not_assessed" for x in g["requirements"])
    assert g["basis"]["market"]["sufficient"] is False and "curated baseline" in g["basis"]["method"]
    assert (await client.get("/api/v1/career/skill-gaps", params={"role": "x"})).status_code == 401


async def test_job_gaps(client, auth_headers, app):  # noqa: ARG001
    [jid] = await seed("Backend Engineer", 1, [("python", R, 1), ("kafka", R, 1), ("graphql", P, 1)])
    h = await user(client, auth_headers, "job@example.com")
    g = (await client.get("/api/v1/career/skill-gaps", headers=h, params={"job_id": str(jid)})).json()
    assert g["basis"]["mode"] == "job" and g["basis"]["job"]["title"] == "Backend Engineer"
    by = {r["skill"]: r for r in g["requirements"]}
    assert set(by) == {"python", "kafka", "graphql"}
    assert by["kafka"]["importance"] == 1.0 and by["graphql"]["importance"] == 0.6
    assert [x["skill"] for x in g["gaps"]] == ["kafka", "graphql"]
    nf = await client.get("/api/v1/career/skill-gaps", headers=h, params={"job_id": str(uuid.uuid4())})
    assert nf.status_code == 404


# ---------------------------------------------------------------- roadmaps
def test_schedule_and_warnings():
    start = date(2027, 1, 4)
    dates, info, warn = schedule([10, 10, 5], start, 10, None)
    assert dates == [date(2027, 1, 11), date(2027, 1, 18), date(2027, 1, 22)] and info["weeks"] == 2.5
    dates, info, warn = schedule([10, 10], start, 5, date(2027, 1, 20))
    assert warn and "past your deadline" in warn[0]
    dates, info, warn = schedule([60, 60], start, None, date(2027, 1, 18))
    assert info["hours_per_week_needed"] == 60 and "about 60 hours a week" in warn[0]
    assert dates[-1] == date(2027, 1, 18)
    assert schedule([5], start, None, None)[0] == [None]


def test_banned_wording():
    for bad in ("This guarantees an offer", "You'll be job-ready", "80% ready", "get hired fast", "readiness score"):
        assert BANNED.search(bad), bad
    assert not BANNED.search("Build a REST API with FastAPI and write tests for it")


def test_catalog_links_are_curated():
    for s in ("docker", "python", "kafka", "some unknown skill"):
        for r in catalog.resources(s):
            assert r["url"] is None or r["url"] in catalog.ALLOWED_RESOURCE_URLS
    assert catalog.hours("docker", "needs_improvement") == round(catalog.hours("docker", "not_mentioned") / 2)


async def test_roadmap_template_edit_complete_and_isolation(client, auth_headers, app):  # noqa: ARG001
    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    h = await user(client, auth_headers, "rm@example.com")
    r = await client.post("/api/v1/career/roadmap", headers=h, json={"weekly_hours": 10})
    assert r.status_code == 201, r.text
    rm = r.json()
    assert rm["generated_by"] == "template" and rm["status"] == "active" and rm["target_role"] == "backend developer"
    ms = rm["milestones"]
    planned = [s["skill"] for m in ms[:-1] for s in m["skills"]]
    assert "kafka" in planned and "python" not in planned
    assert ms[-1]["title"] == "Capstone project" and len(ms) == len(rm["basis"]["gaps"]) + 1
    due = [m["target_date"] for m in ms]
    assert all(due) and due == sorted(due)
    assert rm["basis"]["schedule"]["total_hours"] == sum(m["estimated_hours"] for m in ms)
    assert rm["basis"]["market"]["sample_size"] == 25 and "rough planning estimates" in rm["basis"]["estimates_note"]
    for m in ms:
        for res in m["resources"]:
            assert res["url"] is None or res["url"] in catalog.ALLOWED_RESOURCE_URLS
    p = rm["progress"]
    assert p == {**p, "milestones": len(ms), "completed": 0, "hours_completed": 0}
    assert not any("percent" in k or "readiness" in k for k in p)
    rid, first = rm["id"], ms[0]["id"]

    # Edit text; mark progress; completion is recorded.
    e = (
        await client.patch(
            f"/api/v1/career/roadmap/{rid}/milestones/{first}",
            headers=h,
            json={"title": "Kafka basics, my way", "topics": ["Topics", " ", "Consumers"]},
        )
    ).json()
    m0 = e["milestones"][0]
    assert m0["title"] == "Kafka basics, my way" and m0["topics"] == ["Topics", "Consumers"] and m0["user_edited"]
    c = (
        await client.patch(
            f"/api/v1/career/roadmap/{rid}/milestones/{first}",
            headers=h,
            json={"status": "completed", "progress_note": "done"},
        )
    ).json()
    assert c["milestones"][0]["completed_at"] and c["progress"]["completed"] == 1
    assert c["progress"]["hours_completed"] == ms[0]["estimated_hours"]
    async with get_sessionmaker()() as db:
        logs = (await db.execute(select(LearningProgress))).scalars().all()
    assert [(x.status.value, x.note) for x in logs] == [("completed", "done")]
    un = (
        await client.patch(
            f"/api/v1/career/roadmap/{rid}/milestones/{first}", headers=h, json={"status": "in_progress"}
        )
    ).json()
    assert un["milestones"][0]["completed_at"] is None

    # Add (from a skill), reorder, delete.
    a = (await client.post(f"/api/v1/career/roadmap/{rid}/milestones", headers=h, json={"skill": "Redis"})).json()
    assert a["milestones"][-1]["title"] == "Learn Redis" and a["milestones"][-1]["skills"][0]["skill"] == "redis"
    ids = [m["id"] for m in a["milestones"]]
    o = (await client.put(f"/api/v1/career/roadmap/{rid}/order", headers=h, json={"ids": ids[::-1]})).json()
    assert [m["id"] for m in o["milestones"]] == ids[::-1] and [m["position"] for m in o["milestones"]] == list(
        range(len(ids))
    )
    bad = await client.put(f"/api/v1/career/roadmap/{rid}/order", headers=h, json={"ids": ids[:1]})
    assert bad.status_code == 400
    d = (await client.delete(f"/api/v1/career/roadmap/{rid}/milestones/{ids[-1]}", headers=h)).json()
    assert len(d["milestones"]) == len(ids) - 1 and ids[-1] not in [m["id"] for m in d["milestones"]]

    # Finishing every milestone completes the roadmap; reopening one makes it active again.
    for m in d["milestones"]:
        last = (
            await client.patch(
                f"/api/v1/career/roadmap/{rid}/milestones/{m['id']}",
                headers=h,
                json={"status": "skipped" if m["title"] == "Capstone project" else "completed"},
            )
        ).json()
    assert last["status"] == "completed" and last["progress"]["skipped"] == 1
    re = (
        await client.patch(
            f"/api/v1/career/roadmap/{rid}/milestones/{first}", headers=h, json={"status": "not_started"}
        )
    ).json()
    assert re["status"] == "active"

    # Pace change reschedules open milestones; a past deadline is rejected.
    u = (
        await client.patch(f"/api/v1/career/roadmap/{rid}", headers=h, json={"weekly_hours": 40, "title": "Mine"})
    ).json()
    assert u["title"] == "Mine" and u["weekly_hours"] == 40 and u["milestones"][0]["target_date"]
    past = await client.patch(f"/api/v1/career/roadmap/{rid}", headers=h, json={"deadline": "2020-01-01"})
    assert past.status_code == 400

    # Isolation.
    other = await user(client, auth_headers, "other@example.com", profile=False, prefs=False)
    assert (await client.get(f"/api/v1/career/roadmap/{rid}", headers=other)).status_code == 404
    assert (
        await client.patch(f"/api/v1/career/roadmap/{rid}/milestones/{first}", headers=other, json={"title": "x"})
    ).status_code == 404
    assert (await client.get("/api/v1/career/roadmap", headers=other)).json() == []
    assert len((await client.get("/api/v1/career/roadmap", headers=h)).json()) == 1
    assert (await client.delete(f"/api/v1/career/roadmap/{rid}", headers=h)).status_code == 200
    assert (await client.get("/api/v1/career/roadmap", headers=h)).json() == []


async def test_roadmap_reassess_and_errors(client, auth_headers, app):  # noqa: ARG001
    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    nobody = await user(client, auth_headers, "np@example.com", profile=False)
    r = await client.post("/api/v1/career/roadmap", headers=nobody, json={})
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_profile"

    h = await user(client, auth_headers, "ra@example.com")
    rm = (await client.post("/api/v1/career/roadmap", headers=h, json={"skills": ["kafka", "aws"]})).json()
    assert {s["skill"] for m in rm["milestones"][:2] for s in m["skills"]} == {"kafka", "aws"}
    assert all(m["target_date"] is None for m in rm["milestones"])  # no pace given
    await client.put("/api/v1/career/skills/status", headers=h, json={"skill": "kafka", "status": "have"})
    ra = (await client.get(f"/api/v1/career/roadmap/{rm['id']}/reassess", headers=h)).json()
    assert ra["available"] and [x["skill"] for x in ra["now_on_profile"]] == ["kafka"]
    assert "Nothing in your roadmap changes" in ra["note"]
    again = (await client.get(f"/api/v1/career/roadmap/{rm['id']}", headers=h)).json()
    assert again["milestones"] == rm["milestones"]  # reassessing changes nothing

    # Everything already on the profile → no gaps → a clear error rather than an empty plan.
    [jid] = await seed("Backend Engineer", 1, [("python", R, 1)])
    e = await client.post("/api/v1/career/roadmap", headers=h, json={"job_id": str(jid)})
    assert e.status_code == 400 and e.json()["error"]["code"] == "no_gaps"


async def test_roadmap_ai_wording_is_validated(client, auth_headers, app, mock_llm):  # noqa: ARG001
    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    h = await user(client, auth_headers, "ai@example.com")

    texts = {
        "Kafka": {
            "title": "Event streaming with Kafka",
            "objective": "Produce and consume events reliably.",
            "topics": ["Topics and partitions", "Consumer groups"],
            "project": "Add a Kafka event log to your Job tracker project and replay it into PostgreSQL.",
        },
        "AWS": {
            "title": "AWS that guarantees an offer",
            "objective": "Deploy things on AWS quickly.",
            "topics": ["EC2", "S3"],
            "project": "Deploy your Job tracker on AWS with a managed database.",
        },
        "Kubernetes": {
            "title": "Containers at scale",
            "objective": "Run services in a cluster.",
            "topics": ["Pods", "Services"],
            "project": "Deploy your Chat app with Terraform and Kubernetes.",
        },
    }

    def reply(body):
        import re as _re

        text = body["messages"][-1]["content"]
        assert "<<<CANDIDATE PROFILE" in text and "Job tracker" in text
        ids = _re.findall(r"id (\d+): skills \[([^\]]+)\]", text)
        return {
            "title": "Backend roadmap",
            "milestones": [{"id": int(i), **texts[sk]} for i, sk in ids if sk in texts],
        }

    calls = mock_llm(reply)
    rm = (
        await client.post("/api/v1/career/roadmap", headers=h, json={"skills": ["kafka", "aws", "kubernetes"]})
    ).json()
    assert calls and rm["generated_by"] == "ai+template" and rm["title"] == "Backend roadmap"
    by_skill = {m["skills"][0]["skill"]: m for m in rm["milestones"][:3]}
    assert by_skill["kafka"]["title"] == "Event streaming with Kafka"
    assert by_skill["aws"]["title"] == "Learn AWS"  # banned promise → template text
    assert by_skill["kubernetes"]["title"] == "Learn Kubernetes"  # Terraform isn't in the plan or profile
    notes = " ".join(rm["basis"]["ai_notes"])
    assert "promises" in notes and "Terraform" in notes


async def test_roadmap_falls_back_when_ai_fails(client, auth_headers, app, mock_llm):  # noqa: ARG001
    import httpx

    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    h = await user(client, auth_headers, "aifail@example.com")
    mock_llm(lambda body: httpx.Response(401, json={"error": "bad key"}))
    rm = (await client.post("/api/v1/career/roadmap", headers=h, json={})).json()
    assert rm["generated_by"] == "template" and "standard template" in rm["basis"]["ai_notes"][0]


# ---------------------------------------------------------------- assistant tools and routing
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Make me a learning roadmap for backend roles", ["skill_gap"]),
        ("Which skills are most requested for data scientists in Bengaluru?", ["skill_gap"]),
        ("How am I doing on my roadmap?", ["skill_gap"]),
        ("What's in demand for frontend developers?", ["skill_gap"]),
    ],
)
def test_keyword_routing_for_career_intelligence(text, expected):
    from app.agents.orchestrator import keyword_route

    assert keyword_route(text) == expected


async def _call(tool, uid, **args):
    msg = await tool.ainvoke(
        {"args": args, "type": "tool_call", "id": "t1", "name": tool.name},
        config={"configurable": {"user_id": str(uid)}},
    )
    return msg.content, msg.artifact


async def test_assistant_tools(client, auth_headers, app):  # noqa: ARG001
    import json

    from app.agents import tools as T
    from app.models import User

    await seed("Backend Engineer", 25, BACKEND_SKILLS)
    await user(client, auth_headers, "tools@example.com")
    async with get_sessionmaker()() as db:
        uid = (await db.execute(select(User.id).where(User.email == "tools@example.com"))).scalar_one()

    text, art = await _call(T.analyze_skill_gaps, uid)
    data = json.loads(text)
    assert art["type"] == "skill_gaps" and data["market_sample"] == 25 and "not the whole job market" in data["caveat"]
    assert "Kafka" in [g["skill"] for g in data["top_gaps"]] and "Python" in data["on_profile"]
    assert art["href"].startswith("/skills")

    text, art = await _call(T.get_market_insights, uid, role="backend developer", location="Bengaluru")
    assert art["type"] == "market" and art["sample_size"] == 25 and art["top_skills"][0]["skill"] == "Python"

    text, art = await _call(T.get_my_roadmap, uid)
    assert art["type"] == "error" and "no roadmap" in text

    text, art = await _call(T.generate_learning_roadmap, uid, weekly_hours=8, deadline="not a date")
    assert art["type"] == "error"
    text, art = await _call(T.generate_learning_roadmap, uid, weekly_hours=8)
    assert art["type"] == "roadmap" and json.loads(text)["created"] and art["milestones"][0]["due"]
    assert art["progress"]["completed"] == 0 and art["href"] == f"/roadmap?id={art['id']}"
    text, art2 = await _call(T.get_my_roadmap, uid)
    assert art2["id"] == art["id"]

    text, art = await _call(T.analyze_skill_gaps, uid, job_id="nope")
    assert art["type"] == "error"
