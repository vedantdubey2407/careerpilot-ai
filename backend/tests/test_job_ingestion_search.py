"""Ingestion guarantees, hybrid search behaviour and the jobs API (real Postgres + pgvector + Redis)."""

from __future__ import annotations

import copy

import httpx
import pytest
from sqlalchemy import func, select

from app.database.session import get_sessionmaker
from app.models import IngestionRun, Job, JobEmbedding
from app.models.enums import IngestionStatus
from app.services.jobs.ingestion import IngestionService
from tests.conftest import register_and_login
from tests.fixtures import provider_responses as R

pytestmark = pytest.mark.asyncio


async def _ingest(providers, force=True):
    async with get_sessionmaker()() as db:
        return await IngestionService(db).run(providers, force=force)


async def _count(*conds):
    async with get_sessionmaker()() as db:
        return (await db.execute(select(func.count()).select_from(Job).where(*conds))).scalar_one()


def _remotive():
    from app.integrations.jobs.remotive import RemotiveProvider

    return RemotiveProvider()


def _greenhouse():
    from app.integrations.jobs.greenhouse import GreenhouseProvider

    return GreenhouseProvider()


@pytest.fixture
def one_category(settings_env):
    settings_env(REMOTIVE_CATEGORIES="software-dev", GREENHOUSE_BOARDS="testcorp", ADMIN_EMAILS="admin@example.com")


class TestIngestion:
    async def test_idempotent_and_embedded(self, app, provider_http, one_category):  # noqa: ARG002
        provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE})
        [run] = await _ingest([_remotive()])
        assert run.status == IngestionStatus.succeeded and (run.created, run.embedded) == (2, 2)
        [again] = await _ingest([_remotive()])
        assert (again.created, again.updated, again.unchanged, again.embedded) == (0, 0, 2, 0)
        assert await _count() == 2
        async with get_sessionmaker()() as db:
            assert (await db.execute(select(func.count()).select_from(JobEmbedding))).scalar_one() == 2

    async def test_changed_content_updates_and_reembeds(self, app, provider_http, one_category):  # noqa: ARG002
        data = copy.deepcopy(R.REMOTIVE)
        provider_http({"remotive.com/api/remote-jobs": lambda r: httpx.Response(200, json=data)})
        await _ingest([_remotive()])
        data["jobs"][0]["description"] += "<p>Now also FastAPI.</p>"
        [run] = await _ingest([_remotive()])
        assert (run.updated, run.unchanged, run.embedded) == (1, 1, 1)

    async def test_cooldown_skips_without_force(self, app, provider_http, one_category):  # noqa: ARG002
        provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE})
        await _ingest([_remotive()])
        [run] = await _ingest([_remotive()], force=False)
        assert run.status == IngestionStatus.skipped and "cooldown" in run.error

    async def test_complete_fetch_expires_missing_jobs_but_failures_never_do(
        self,
        app,
        provider_http,
        one_category,  # noqa: ARG002
    ):
        data = copy.deepcopy(R.REMOTIVE)
        state = {"fail": False}

        def handler(request):
            return httpx.Response(503) if state["fail"] else httpx.Response(200, json=data)

        provider_http({"remotive.com/api/remote-jobs": handler})
        await _ingest([_remotive()])
        state["fail"] = True
        [failed] = await _ingest([_remotive()])
        assert failed.status == IngestionStatus.failed and failed.error
        assert await _count(Job.is_active.is_(True)) == 2  # a failed fetch proves nothing
        state["fail"] = False
        data["jobs"] = data["jobs"][:1]
        [run] = await _ingest([_remotive()])
        assert run.expired == 1
        assert await _count(Job.is_active.is_(True)) == 1

    async def test_one_provider_failing_does_not_stop_others(self, app, provider_http, one_category):  # noqa: ARG002
        provider_http(
            {"remotive.com/api/remote-jobs": lambda r: httpx.Response(500), "boards-api.greenhouse.io": R.GREENHOUSE}
        )
        runs = await _ingest([_remotive(), _greenhouse()])
        assert [r.status for r in runs] == [IngestionStatus.failed, IngestionStatus.succeeded]
        async with get_sessionmaker()() as db:
            assert (await db.execute(select(func.count()).select_from(IngestionRun))).scalar_one() == 2

    async def test_cross_source_duplicates_are_linked(self, app, provider_http, one_category):  # noqa: ARG002
        gh = copy.deepcopy(R.GREENHOUSE)
        gh["jobs"][0].update(
            title="Backend Engineer (Python)", company_name="Testwave Analytics", location={"name": "India"}
        )
        provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE, "boards-api.greenhouse.io": gh})
        await _ingest([_remotive()])
        [run] = await _ingest([_greenhouse()])
        assert run.duplicates == 1
        assert await _count(Job.duplicate_of_id.is_not(None)) == 1

    async def test_embeddings_unavailable_saves_jobs_and_keyword_search_works(
        self,
        app,
        client,
        auth_headers,
        provider_http,
        one_category,
        settings_env,  # noqa: ARG002
    ):
        settings_env(EMBEDDING_PROVIDER="none")
        provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE})
        [run] = await _ingest([_remotive()])
        assert run.status == IngestionStatus.succeeded and run.embedded == 0
        assert "without embeddings" in run.error
        h = auth_headers(await register_and_login(client, "noembed@example.com"))
        r = (await client.post("/api/v1/jobs/search", headers=h, json={"query": "backend python"})).json()
        assert r["mode_used"] == "keyword" and r["total"] >= 1
        assert any("Semantic search is unavailable" in n for n in r["notes"])


@pytest.fixture
async def seeded(app, provider_http, one_category):  # noqa: ARG001
    provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE, "boards-api.greenhouse.io": R.GREENHOUSE})
    await _ingest([_remotive(), _greenhouse()])


class TestSearchApi:
    async def test_requires_auth(self, client, seeded):  # noqa: ARG002
        assert (await client.post("/api/v1/jobs/search", json={"query": "python"})).status_code == 401

    async def test_natural_language_search_with_explanations(self, client, auth_headers, seeded):  # noqa: ARG002
        h = auth_headers(await register_and_login(client, "search@example.com"))
        r = await client.post(
            "/api/v1/jobs/search", headers=h, json={"query": "backend python jobs in Bangalore or remote India"}
        )
        body = r.json()
        assert r.status_code == 200 and body["mode_used"] == "hybrid"
        assert body["criteria"]["remote_ok"] is True and "Bengaluru" in body["criteria"]["locations"]
        assert body["interpretation"]
        titles = [hit["job"]["title"] for hit in body["hits"]]
        assert titles[0] == "Backend Engineer (Python)"
        top = body["hits"][0]
        assert top["explanation"]["keyword_rank"] == 1 and "python" in top["explanation"]["matched_terms"]
        assert top["job"]["attribution"] == "Remotive" and top["job"]["url"].startswith("https://remotive.com/")
        # The remote "Worldwide" intern posting passes the location filter but matches no query terms and
        # falls below the similarity floor, so it isn't padded into the results.
        assert "Data Analyst Intern" not in titles
        # Without a resume the card has no overlap (nothing to compare against).
        assert top["job"]["overlap"] is None

    async def test_filters(self, client, auth_headers, seeded):  # noqa: ARG002
        h = auth_headers(await register_and_login(client, "filters@example.com"))

        async def titles(criteria):
            r = await client.post("/api/v1/jobs/search", headers=h, json={"criteria": criteria})
            return {x["job"]["title"] for x in r.json()["hits"]}

        assert await titles({"employment_types": ["internship"]}) == {"Data Analyst Intern"}
        assert await titles({"work_modes": ["hybrid"]}) == {"Software Engineer, Platform"}
        assert await titles({"locations": ["Bengaluru"]}) == {"Software Engineer, Platform"}
        assert await titles({"skills": ["kubernetes"]}) == {"Backend Engineer (Python)", "Software Engineer, Platform"}
        assert await titles({"salary_min": 50000}) == {"Backend Engineer (Python)"}

    async def test_overlap_against_my_skills(self, client, auth_headers, seeded):  # noqa: ARG002
        h = auth_headers(await register_and_login(client, "overlap@example.com"))
        await client.patch("/api/v1/profile/candidate", headers=h, json={"skills": ["Python", "Docker"]})
        r = (await client.post("/api/v1/jobs/search", headers=h, json={"query": "backend python"})).json()
        ov = r["hits"][0]["job"]["overlap"]
        assert "Python" in ov["required_matched"]
        assert "PostgreSQL" in ov["required_not_in_profile"]

    async def test_detail_sources_and_admin_ingest(self, client, auth_headers, seeded):  # noqa: ARG002
        h = auth_headers(await register_and_login(client, "detail@example.com"))
        hit = (await client.post("/api/v1/jobs/search", headers=h, json={"query": "platform"})).json()["hits"][0]
        d = (await client.get(f"/api/v1/jobs/{hit['job']['id']}", headers=h)).json()
        assert "Hybrid role" in d["description"] and d["is_active"]
        assert isinstance(d["similar"], list)

        src = {s["source"]: s for s in (await client.get("/api/v1/jobs/sources", headers=h)).json()}
        assert src["remotive"]["enabled"] is False  # REMOTIVE_ENABLED not set; data came from the test run
        assert src["greenhouse"]["enabled"] and src["greenhouse"]["last_run"]["status"] == "succeeded"
        assert "demo" not in src

        r = await client.post("/api/v1/jobs/ingest", headers=h, json={})
        assert r.status_code == 403 and r.json()["error"]["code"] == "admin_only"
        ha = auth_headers(await register_and_login(client, "admin@example.com"))
        r = await client.post("/api/v1/jobs/ingest", headers=ha, json={"force": True})
        assert r.status_code == 200 and [x["source"] for x in r.json()] == ["greenhouse"]

    async def test_demo_jobs_hidden_unless_enabled(self, app, client, auth_headers, settings_env):  # noqa: ARG002
        from app.integrations.jobs.demo import DemoProvider

        await _ingest([DemoProvider()])
        h = auth_headers(await register_and_login(client, "demo@example.com"))
        assert (await client.post("/api/v1/jobs/search", headers=h, json={"query": "python"})).json()["total"] == 0
        settings_env(DEMO_JOBS_ENABLED="true")
        r = (await client.post("/api/v1/jobs/search", headers=h, json={"query": "python"})).json()
        assert r["total"] > 0 and all(x["job"]["is_demo"] for x in r["hits"])

    async def test_browse_list_and_unknown_job(self, client, auth_headers, seeded):  # noqa: ARG002
        h = auth_headers(await register_and_login(client, "browse@example.com"))
        r = (await client.get("/api/v1/jobs?work_mode=remote", headers=h)).json()
        assert r["total"] == 2 and {j["source"] for j in r["items"]} == {"remotive"}
        import uuid

        assert (await client.get(f"/api/v1/jobs/{uuid.uuid4()}", headers=h)).status_code == 404


def test_hashing_embedder_is_deterministic_and_dim_checked():
    import asyncio

    from app.services.embedding_service import EmbeddingUnavailableError, HashingEmbedder, _check

    e = HashingEmbedder(384)
    a, b = asyncio.run(e.embed(["python backend", "python backend"]))
    assert a == b and len(a) == 384 and abs(sum(x * x for x in a) - 1) < 1e-9
    with pytest.raises(EmbeddingUnavailableError, match="384"):
        _check([[0.0] * 10], 384, "m")
