"""RAG: chunking, lazy indexing, hybrid retrieval and isolation (real Postgres + pgvector)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.database.session import get_sessionmaker
from app.integrations.jobs.demo import DemoProvider
from app.models import DocumentChunk, User
from app.services.jobs.ingestion import IngestionService
from app.services.rag.chunking import _pack, chunk_resume, chunk_text
from app.services.rag.service import RagService
from tests.conftest import register_and_login
from tests.fixtures.resume_factory import build_pdf, resume_text

PDF = "application/pdf"


def test_resume_chunks_by_section_without_contact_details():
    chunks = chunk_resume(resume_text())
    sections = [c.meta["section"] for c in chunks]
    assert sections[:3] == ["summary", "education", "experience"]
    joined = "\n".join(c.content for c in chunks)
    assert "asha.rao.dev@example.com" not in joined and "98450" not in joined and "linkedin" not in joined
    exp = next(c for c in chunks if c.meta["section"] == "experience")
    assert "Quillstack Labs" in exp.content and "Redis caching" in exp.content  # entry kept whole
    assert all(len(c.content) <= 1000 for c in chunks)


def test_packing_splits_oversize_with_overlap():
    long = " ".join(f"word{i}" for i in range(400))
    parts = _pack([long], max_chars=300, overlap=50)
    assert len(parts) > 3 and all(len(p) <= 300 for p in parts)
    assert parts[0].split()[-1] in parts[1]  # overlap carries context across the cut


def test_chunk_text_keeps_title_and_meta():
    cs = chunk_text("Para one.\n\nPara two.", title="Backend Intern at Acme", meta={"url": "u"})
    assert cs[0].content.startswith("Backend Intern at Acme\n") and cs[0].meta == {"url": "u", "part": 0}


@pytest.fixture
async def demo(app, settings_env):  # noqa: ARG001
    settings_env(DEMO_JOBS_ENABLED="true")
    async with get_sessionmaker()() as db:
        await IngestionService(db).run([DemoProvider()], force=True)


async def _user_with_resume(client, auth_headers, email):
    h = auth_headers(await register_and_login(client, email))
    r = await client.post("/api/v1/resume/upload", headers=h, files={"file": ("asha.pdf", build_pdf(), PDF)})
    assert r.status_code in (200, 201, 202), r.text
    async with get_sessionmaker()() as db:
        uid = (await db.execute(select(User.id).where(User.email == email))).scalar_one()
    return h, uid


@pytest.mark.asyncio
async def test_index_retrieve_and_reindex(client, auth_headers, demo):  # noqa: ARG001
    h, uid = await _user_with_resume(client, auth_headers, "rag@example.com")
    async with get_sessionmaker()() as db:
        rag = RagService(db)
        first = await rag.sync(uid)
        assert first == {"resume": 1, "job": 0}
        assert await rag.sync(uid) == {"resume": 0, "job": 0}  # idempotent

        # Tests use the lexical embedder: a paraphrase only needs to surface the right chunk in the top 3...
        hits = await rag.retrieve(uid, "Where did I do my backend internship and what did I build?")
        assert hits and all(x.source_type == "resume" for x in hits)
        assert any("Quillstack" in x.content for x in hits[:3])
        # ...while a query using the document's own words must rank it first.
        hits = await rag.retrieve(uid, "Quillstack Labs FastAPI Redis caching")
        assert "Quillstack" in hits[0].content and hits[0].id == "S1"
        assert [x.id for x in hits] == [f"S{i}" for i in range(1, len(hits) + 1)]
        assert "Your resume" in hits[0].title

    # Saving a job indexes its description for this user; retrieval can target jobs.
    jobs = (await client.get("/api/v1/jobs?page_size=50", headers=h)).json()["items"]
    backend = next(j for j in jobs if j["title"] == "Backend Engineer Intern")
    await client.post(
        "/api/v1/recommendations/feedback", headers=h, json={"job_id": backend["id"], "feedback": "saved"}
    )
    async with get_sessionmaker()() as db:
        rag = RagService(db)
        assert (await rag.sync(uid))["job"] == 1
        hits = await rag.retrieve(uid, "What does the saved backend internship require?", source_types=["job"])
        assert hits and all(x.source_type == "job" for x in hits)
        assert hits[0].source_id == backend["id"] and "Backend Engineer Intern" in hits[0].title
        assert await rag.counts(uid) == {"resume": 1, "job": 1}

    # Dismissing it removes the job's chunks on the next sync.
    await client.post(
        "/api/v1/recommendations/feedback", headers=h, json={"job_id": backend["id"], "feedback": "dismissed"}
    )
    async with get_sessionmaker()() as db:
        rag = RagService(db)
        await rag.sync(uid)
        assert (await rag.counts(uid)).get("job", 0) == 0


@pytest.mark.asyncio
async def test_retrieval_is_scoped_to_the_user(client, auth_headers, demo):  # noqa: ARG001
    _, a = await _user_with_resume(client, auth_headers, "rag-a@example.com")
    hb = auth_headers(await register_and_login(client, "rag-b@example.com"))
    async with get_sessionmaker()() as db:
        b = (await db.execute(select(User.id).where(User.email == "rag-b@example.com"))).scalar_one()
        rag = RagService(db)
        await rag.sync(a)
        assert await rag.retrieve(b, "Quillstack backend internship") == []
        assert await rag.retrieve(a, "Quillstack backend internship")
    assert hb


@pytest.mark.asyncio
async def test_deleting_the_resume_removes_its_chunks(client, auth_headers, demo):  # noqa: ARG001
    h, uid = await _user_with_resume(client, auth_headers, "rag-del@example.com")
    async with get_sessionmaker()() as db:
        await RagService(db).sync(uid)
    rid = (await client.get("/api/v1/resume", headers=h)).json()[0]["id"]
    assert (await client.delete(f"/api/v1/resume/{rid}", headers=h)).status_code in (200, 204)
    async with get_sessionmaker()() as db:
        await RagService(db).sync(uid)
        n = (
            await db.execute(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.user_id == uid))
        ).scalar_one()
    assert n == 0


@pytest.mark.asyncio
async def test_irrelevant_query_returns_nothing_rather_than_noise(client, auth_headers, demo):  # noqa: ARG001
    _, uid = await _user_with_resume(client, auth_headers, "rag-noise@example.com")
    async with get_sessionmaker()() as db:
        hits = await RagService(db).retrieve(uid, "zzqx quokka")
    assert hits == []
    assert uuid.UUID(str(uid))


def test_chunks_carry_contextual_headers():
    exp = next(c for c in chunk_resume(resume_text()) if c.meta["section"] == "experience")
    assert exp.content.startswith("Resume, Experience: work experience, jobs, internships\n")
    from app.services.rag.chunking import chunk_job

    job = chunk_job("Build APIs.", title="Backend Intern", company="Acme", location="Pune")[0]
    assert job.content.startswith("Saved job posting: Backend Intern at Acme (Pune)\n")


@pytest.mark.asyncio
async def test_old_chunker_version_is_reindexed(client, auth_headers, demo):  # noqa: ARG001
    _, uid = await _user_with_resume(client, auth_headers, "rag-version@example.com")
    async with get_sessionmaker()() as db:
        rag = RagService(db)
        await rag.sync(uid)
        for chunk in (await db.execute(select(DocumentChunk).where(DocumentChunk.user_id == uid))).scalars():
            chunk.meta = {**chunk.meta, "chunker": "1"}  # same resume version, older chunker
        await db.commit()
        assert (await rag.sync(uid))["resume"] == 1
        assert (await rag.sync(uid))["resume"] == 0
