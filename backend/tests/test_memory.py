"""Persistent memory: consent, validated extraction, conflict resolution, editing, matching integration."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.database.session import get_sessionmaker
from app.integrations.jobs.demo import DemoProvider
from app.models import User
from app.models.enums import MemoryCategory
from app.services.jobs.ingestion import IngestionService
from app.services.memory.service import MemoryService, ProposedMemory, validate
from tests.conftest import register_and_login

SPEC_MSG = "I prefer backend engineering positions and remote opportunities or jobs in Bangalore."


def _m(**kw) -> ProposedMemory:
    base = dict(
        category="job_preference",
        key="work_modes",
        value="remote",
        items=["remote"],
        confidence=0.9,
        evidence="remote opportunities",
    )
    base.update(kw)
    return ProposedMemory(**base)


def test_validation_rules():
    assert validate(_m(), SPEC_MSG).items == ["remote"]
    assert validate(_m(items=["Remote", "WFH", "space station"]), SPEC_MSG).items == ["remote"]
    assert validate(_m(evidence="I love Berlin"), SPEC_MSG) is None  # evidence not in the message
    assert validate(_m(key="favourite_colour"), SPEC_MSG) is None  # key not allowed
    assert validate(_m(confidence=0.4), SPEC_MSG) is None  # below the floor
    assert validate(_m(items=["space station"]), SPEC_MSG) is None  # no valid enum items left
    assert validate(_m(category="career_goal", key="goal", value="  ", items=[]), SPEC_MSG) is None
    ok = validate(
        _m(key="preferred_locations", items=["Bangalore", "bangalore"], evidence="jobs in Bangalore"), SPEC_MSG
    )
    assert ok.items == ["Bangalore"]  # de-duplicated, free-text list kept as written


def _extraction_handler(memories):
    return lambda body: {"memories": memories}


SPEC_EXTRACTION = [
    {
        "category": "job_preference",
        "key": "target_roles",
        "value": "Backend engineering",
        "items": ["Backend Engineer"],
        "confidence": 0.9,
        "evidence": "I prefer backend engineering positions",
    },
    {
        "category": "job_preference",
        "key": "work_modes",
        "value": "Remote",
        "items": ["remote"],
        "confidence": 0.9,
        "evidence": "remote opportunities",
    },
    {
        "category": "job_preference",
        "key": "preferred_locations",
        "value": "Bangalore",
        "items": ["Bangalore"],
        "confidence": 0.85,
        "evidence": "jobs in Bangalore",
    },
    # Rejected: invented evidence, disallowed key, low confidence
    {
        "category": "career_goal",
        "key": "goal",
        "value": "Become a CTO",
        "items": [],
        "confidence": 0.9,
        "evidence": "I want to be a CTO",
    },
    {"category": "profile", "key": "age", "value": "21", "items": [], "confidence": 0.9, "evidence": "I prefer"},
    {
        "category": "skills",
        "key": "learning_now",
        "value": "Go",
        "items": ["Go"],
        "confidence": 0.3,
        "evidence": "backend",
    },
]


async def _uid(email: str):
    async with get_sessionmaker()() as db:
        return (await db.execute(select(User.id).where(User.email == email))).scalar_one()


async def _consent(client, h, on: bool):
    r = await client.patch("/api/v1/profile", headers=h, json={"memory_consent": on})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_no_consent_no_extraction(client, auth_headers, mock_llm):
    calls = mock_llm(_extraction_handler(SPEC_EXTRACTION))
    h = auth_headers(await register_and_login(client, "noconsent@example.com"))
    uid = await _uid("noconsent@example.com")
    async with get_sessionmaker()() as db:
        assert await MemoryService(db).extract_and_store(uid, SPEC_MSG, source_ref=None) == []
    assert calls == []  # the message never left the server
    lst = (await client.get("/api/v1/memory", headers=h)).json()
    assert lst["consent"] is False and lst["items"] == []


@pytest.mark.asyncio
async def test_spec_example_is_extracted_validated_and_superseded(client, auth_headers, mock_llm):
    mock_llm(_extraction_handler(SPEC_EXTRACTION))
    h = auth_headers(await register_and_login(client, "mem@example.com"))
    await _consent(client, h, True)
    uid = await _uid("mem@example.com")
    async with get_sessionmaker()() as db:
        saved = await MemoryService(db).extract_and_store(uid, SPEC_MSG, source_ref="msg-1")
    assert {(s.key, tuple(s.items)) for s in saved} == {
        ("target_roles", ("Backend Engineer",)),
        ("work_modes", ("remote",)),
        ("preferred_locations", ("Bangalore",)),
    }
    lst = (await client.get("/api/v1/memory", headers=h)).json()
    assert lst["consent"] is True and len(lst["items"]) == 3
    wm = next(i for i in lst["items"] if i["key"] == "work_modes")
    assert wm["evidence"] == "remote opportunities" and wm["source_type"] == "chat" and wm["source_ref"] == "msg-1"

    # Repeating the same fact doesn't create duplicates.
    async with get_sessionmaker()() as db:
        assert await MemoryService(db).extract_and_store(uid, SPEC_MSG, source_ref="msg-2") == []

    # A changed preference supersedes the old one; history is kept.
    mock_llm(
        _extraction_handler(
            [
                {
                    "category": "job_preference",
                    "key": "work_modes",
                    "value": "On-site",
                    "items": ["on-site"],
                    "confidence": 0.9,
                    "evidence": "I'd rather work on-site now",
                },
            ]
        )
    )
    async with get_sessionmaker()() as db:
        saved = await MemoryService(db).extract_and_store(uid, "Actually I'd rather work on-site now.", source_ref="m3")
    assert saved[0].items == ["onsite"] and saved[0].superseded is not None
    hist = (await client.get("/api/v1/memory?include_history=true", headers=h)).json()["items"]
    wms = [i for i in hist if i["key"] == "work_modes"]
    assert [w["is_active"] for w in wms] == [True, False] and wms[1]["valid_until"]


@pytest.mark.asyncio
async def test_edit_delete_and_isolation(client, auth_headers, mock_llm):
    mock_llm(_extraction_handler(SPEC_EXTRACTION))
    h = auth_headers(await register_and_login(client, "edit@example.com"))
    other = auth_headers(await register_and_login(client, "other@example.com"))
    await _consent(client, h, True)
    uid = await _uid("edit@example.com")
    async with get_sessionmaker()() as db:
        await MemoryService(db).extract_and_store(uid, SPEC_MSG, source_ref=None)
    items = (await client.get("/api/v1/memory", headers=h)).json()["items"]
    loc = next(i for i in items if i["key"] == "preferred_locations")

    assert (
        await client.patch(f"/api/v1/memory/{loc['id']}", headers=other, json={"items": ["Pune"]})
    ).status_code == 404
    assert (await client.delete(f"/api/v1/memory/{loc['id']}", headers=other)).status_code == 404
    assert (await client.get("/api/v1/memory", headers=other)).json()["items"] == []

    r = await client.patch(f"/api/v1/memory/{loc['id']}", headers=h, json={"items": ["Bengaluru", "Pune"]})
    assert r.status_code == 200 and r.json()["items"] == ["Bengaluru", "Pune"] and r.json()["user_edited"]
    # A lukewarm extraction can't overwrite a user edit.
    mock_llm(
        _extraction_handler(
            [
                {
                    "category": "job_preference",
                    "key": "preferred_locations",
                    "value": "Delhi",
                    "items": ["Delhi"],
                    "confidence": 0.7,
                    "evidence": "Delhi is fine",
                },
            ]
        )
    )
    async with get_sessionmaker()() as db:
        assert await MemoryService(db).extract_and_store(uid, "Delhi is fine too", source_ref=None) == []

    new_id = r.json()["id"]
    assert (await client.delete(f"/api/v1/memory/{new_id}", headers=h)).status_code == 200
    keys = {i["key"] for i in (await client.get("/api/v1/memory?include_history=true", headers=h)).json()["items"]}
    assert "preferred_locations" not in keys  # history for that key is gone too
    r = await client.delete("/api/v1/memory", headers=h)
    assert r.status_code == 200 and (await client.get("/api/v1/memory", headers=h)).json()["items"] == []


@pytest.mark.asyncio
async def test_remembered_preferences_feed_matching_only_with_consent(client, auth_headers, mock_llm, settings_env):
    settings_env(DEMO_JOBS_ENABLED="true")
    async with get_sessionmaker()() as db:
        await IngestionService(db).run([DemoProvider()], force=True)
    mock_llm(_extraction_handler(SPEC_EXTRACTION))
    h = auth_headers(await register_and_login(client, "match-mem@example.com"))
    await client.patch("/api/v1/profile/candidate", headers=h, json={"skills": ["Python", "FastAPI", "PostgreSQL"]})
    await _consent(client, h, True)
    uid = await _uid("match-mem@example.com")
    async with get_sessionmaker()() as db:
        await MemoryService(db).extract_and_store(uid, SPEC_MSG, source_ref=None)
        prefs = await MemoryService(db).job_preferences(uid)
    assert prefs == {
        "target_roles": ["Backend Engineer"],
        "work_modes": ["remote"],
        "preferred_locations": ["Bangalore"],
    }

    g = (await client.post("/api/v1/recommendations/generate", headers=h)).json()
    assert any("remembered preferences" in n for n in g["notes"])
    top = (await client.get("/api/v1/recommendations", headers=h)).json()["items"]
    blr = next(i for i in top if i["job"]["title"] == "Backend Engineer Intern")
    d = (await client.get(f"/api/v1/recommendations/{blr['id']}", headers=h)).json()
    assert d["breakdown"]["components"]["location"]["details"]["matched_preference"] == "Bangalore"

    # Consent off: memories stay (user can still see/delete them) but stop being used.
    await _consent(client, h, False)
    g = (await client.post("/api/v1/recommendations/generate", headers=h)).json()
    assert not any("remembered" in n for n in g["notes"])
    async with get_sessionmaker()() as db:
        assert await MemoryService(db).for_prompt(uid) == ""
        assert len(await MemoryService(db).active(uid, [MemoryCategory.job_preference])) == 3
