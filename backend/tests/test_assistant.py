"""Multi-agent assistant end to end: real graph, tools, Postgres checkpointer and SSE API; only the model's
replies are scripted (tests/fakes/openai_fake.py)."""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.agents.orchestrator import keyword_route, validate_citations
from app.database.session import get_sessionmaker
from app.integrations.jobs.demo import DemoProvider
from app.models import AgentTrace, RecommendationFeedback
from app.services.jobs.ingestion import IngestionService
from tests.conftest import register_and_login
from tests.fakes.openai_fake import render, system_text, tool_results
from tests.fixtures.resume_factory import build_pdf


# ---------------------------------------------------------------- unit: routing and citations
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Improve my resume summary", ["resume"]),
        ("Find backend jobs and explain my missing skills", ["job_discovery", "skill_gap"]),
        ("What are my best matches?", ["matching"]),
        ("Prepare me for an interview at Stripe", ["interview"]),
        ("Save the backend intern job", ["application"]),
        # Phrasings not in the routing dataset (which was used to refine these rules):
        ("Any openings for React developers in Pune?", ["job_discovery"]),
        ("How well do I fit the Stripe role?", ["matching"]),
        ("What should I learn to become a data engineer?", ["skill_gap"]),
        ("Bookmark that internship", ["application"]),
        ("Look for remote data jobs and rank them for me", ["job_discovery", "matching"]),
        ("Is my CV good enough for ML roles?", ["resume"]),
        ("Should I switch to data science?", ["career_coach"]),
        ("Should I focus on backend or ML roles given my profile?", ["career_coach"]),  # found by the agent eval
        ("hello", ["career_coach"]),
    ],
)
def test_keyword_router(text, expected):
    assert keyword_route(text) == expected


def test_citation_validation_removes_unknown_sources():
    sources = [{"id": "S1"}, {"id": "S2"}]
    text, used, removed = validate_citations("You interned at Quillstack [S1][S9]. Python [S2] [S1].", sources)
    assert text == "You interned at Quillstack [S1]. Python [S2] [S1]."
    assert used == ["S1", "S2"] and removed == ["S9"]


# ---------------------------------------------------------------- helpers
def events(resp: httpx.Response) -> list[dict]:
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def scripted(
    route: dict | Exception,
    agents: dict[str, list],
    answer: str,
    memories: list | None = None,
    fail_agents: tuple[str, ...] = (),
):
    """agents: label -> list of tool-call rounds (each a list of {"name", "args"}), then a summary string."""

    def respond(body: dict):
        sys = system_text(body)
        if "You route requests" in sys:
            if isinstance(route, Exception):
                return httpx.Response(200, json={"choices": [{"message": {"content": "not json at all"}}]})
            return render(body, {"content": json.dumps(route)})
        if "You extract durable career facts" in sys:
            return render(body, {"content": json.dumps({"memories": memories or []})})
        if "You are CareerPilot, a careers assistant" in sys:
            if isinstance(answer, int):  # an HTTP error status for the answer step
                return httpx.Response(answer, json={"error": {"message": "limit"}})
            return render(body, {"content": answer})
        for label, rounds in agents.items():
            if f"{label}:" in sys:
                if label in fail_agents:
                    return httpx.Response(500, json={"error": "boom"})
                done = sum(1 for m in body["messages"] if m["role"] == "assistant" and m.get("tool_calls"))
                if done < len(rounds) - 1:
                    return render(body, {"tool_calls": rounds[done]})
                return render(body, {"content": rounds[-1] + f" (saw {len(tool_results(body))} results)"})
        raise AssertionError(f"unexpected model call: {sys[:120]}")

    return respond


@pytest.fixture
async def setup(client, auth_headers, settings_env):
    settings_env(DEMO_JOBS_ENABLED="true")
    async with get_sessionmaker()() as db:
        await IngestionService(db).run([DemoProvider()], force=True)
    h = auth_headers(await register_and_login(client, "chat@example.com"))
    await client.post("/api/v1/resume/upload", headers=h, files={"file": ("a.pdf", build_pdf(), "application/pdf")})
    jobs = (await client.get("/api/v1/jobs?page_size=50", headers=h)).json()["items"]
    job = next(j for j in jobs if j["title"] == "Backend Engineer Intern")
    return h, job


@pytest.mark.asyncio
async def test_chat_requires_an_llm(client, auth_headers):
    h = auth_headers(await register_and_login(client, "nollm@example.com"))
    r = await client.post("/api/v1/career/chat", headers=h, json={"message": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"


@pytest.mark.asyncio
async def test_multi_agent_workflow_streams_and_cites(client, mock_llm, setup):
    h, job = setup
    mock_llm(
        scripted(
            {
                "query": "Find backend jobs and explain my missing skills",
                "agents": ["job_discovery", "matching", "skill_gap"],
            },
            {
                "Job Discovery Agent": [
                    [{"name": "search_jobs", "args": {"query": "backend internship"}}],
                    f"Found backend postings; top is {job['id']}.",
                ],
                "Matching Agent": [
                    [{"name": "explain_job_match", "args": {"job_id": job["id"]}}],
                    "Explained the fit.",
                ],
                "Skill Gap Agent": [
                    [{"name": "compare_candidate_skills", "args": {"job_id": job["id"]}}],
                    "Listed gaps.",
                ],
            },
            "The Backend Engineer Intern posting fits you; you built REST APIs with FastAPI [S1]. "
            "Missing: Django isn't on your profile [S7].\n\n## Suggestions\n- Add Django to a project.",
        )
    )
    r = await client.post(
        "/api/v1/career/chat", headers=h, json={"message": "Find backend jobs and explain my missing skills"}
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = events(r)
    types = [e["type"] for e in ev]
    assert types[0] == "conversation" and types[-1] == "done" and "error" not in types
    plan = next(e for e in ev if e["type"] == "plan")
    assert [a["name"] for a in plan["agents"]] == ["job_discovery", "matching", "skill_gap"] and plan[
        "routed_by"
    ] == "model"
    tools = [(e["tool"], e["status"]) for e in ev if e["type"] == "tool"]
    assert tools == [
        ("search_jobs", "start"),
        ("search_jobs", "end"),
        ("explain_job_match", "start"),
        ("explain_job_match", "end"),
        ("compare_candidate_skills", "start"),
        ("compare_candidate_skills", "end"),
    ]
    assert types.index("token") > types.index("plan")  # answer streamed after the specialists ran
    done = ev[-1]
    assert "[S7]" not in done["answer"] and "[S1]" in done["answer"]  # unknown citation removed
    assert done["citations"] == ["S1"] and done["sources"][0]["source_type"] == "resume"
    kinds = {c["type"] for c in done["cards"]}
    assert {"jobs", "match", "skill_gap"} <= kinds
    gap = next(c for c in done["cards"] if c["type"] == "skill_gap")
    assert gap["job"]["id"] == job["id"] and isinstance(gap["missing_required"], list)
    assert done["agents"] == ["job_discovery", "matching", "skill_gap"] and done["failed_agents"] == []
    assert {"label": "Open your matches", "href": "/recommendations"} in done["next_steps"]

    # Persisted conversation, traces, and checkpointed context for a follow-up.
    conv_id = ev[0]["id"]
    convs = (await client.get("/api/v1/career/conversations", headers=h)).json()
    assert convs[0]["id"] == conv_id and convs[0]["title"].startswith("Find backend jobs")
    detail = (await client.get(f"/api/v1/career/conversations/{conv_id}", headers=h)).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["meta"]["citations"] == ["S1"] and detail["pending_approval"] is None
    async with get_sessionmaker()() as db:
        traces = (await db.execute(select(AgentTrace))).scalars().all()
    nodes = {t.node for t in traces}
    assert {"route", "synthesize", "run_agent.job_discovery", "job_discovery.think"} <= nodes
    assert any(t.tool == "search_jobs" for t in traces) and all(
        t.input_tokens is not None for t in traces if t.node == "synthesize"
    )

    seen: list[dict] = []
    route_follow = {"query": "Prepare interview questions for the Backend Engineer Intern posting", "agents": []}
    base = scripted(route_follow, {}, "Here are questions.")

    def capture(body):
        seen.append(body)
        return base(body)

    mock_llm(capture)
    r2 = await client.post(
        "/api/v1/career/chat",
        headers=h,
        json={"message": "and interview questions for it?", "conversation_id": conv_id},
    )
    assert events(r2)[-1]["type"] == "done"
    router_call = next(b for b in seen if "You route requests" in system_text(b))
    assert (
        "Backend Engineer Intern posting fits you" in router_call["messages"][-1]["content"]
    )  # history from checkpoint


@pytest.mark.asyncio
async def test_single_agent_for_a_resume_request(client, mock_llm, setup):
    h, _ = setup
    mock_llm(
        scripted(
            {"query": "Improve my resume summary", "agents": ["resume"]},
            {"Resume Agent": [[{"name": "analyze_resume", "args": {}}], "Scored the resume."]},
            "Your resume scores well; tighten the summary.",
        )
    )
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "Improve my resume summary"}))
    assert [a["name"] for a in next(e for e in ev if e["type"] == "plan")["agents"]] == ["resume"]
    assert {e["agent"] for e in ev if e["type"] == "tool"} == {"resume"}
    card = next(c for c in ev[-1]["cards"] if c["type"] == "resume_analysis")
    assert 0 <= card["overall_score"] <= 100


@pytest.mark.asyncio
async def test_router_falls_back_to_keywords(client, mock_llm, setup):
    h, _ = setup
    mock_llm(
        scripted(
            RuntimeError("bad router output"),
            {"Resume Agent": [[{"name": "analyze_resume", "args": {}}], "Done."]},
            "Answer.",
        )
    )
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "Rewrite my resume summary"}))
    plan = next(e for e in ev if e["type"] == "plan")
    assert plan["routed_by"] == "keywords" and [a["name"] for a in plan["agents"]] == ["resume"]
    assert ev[-1]["type"] == "done"


@pytest.mark.asyncio
async def test_failed_specialist_doesnt_sink_the_answer(client, mock_llm, setup):
    h, _ = setup
    mock_llm(
        scripted(
            {"query": "Find jobs", "agents": ["job_discovery", "matching"]},
            {
                "Job Discovery Agent": [["unused"], "x"],
                "Matching Agent": [[{"name": "rank_job_opportunities", "args": {"limit": 3}}], "Ranked."],
            },
            "I couldn't search jobs right now, but here are your matches.",
            fail_agents=("Job Discovery Agent",),
        )
    )
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "Find jobs for me"}))
    assert any(e["type"] == "status" and e.get("error") for e in ev)
    done = ev[-1]
    assert done["type"] == "done" and done["failed_agents"] == ["job_discovery"]
    assert any(c["type"] == "jobs" for c in done["cards"])  # the matching specialist still worked


@pytest.mark.asyncio
async def test_save_job_requires_approval(client, mock_llm, setup):
    h, job = setup
    script = scripted(
        {"query": "Save the Backend Engineer Intern job", "agents": ["application"]},
        {"Application Agent": [[{"name": "save_job", "args": {"job_id": job["id"], "status": "saved"}}], "Handled."]},
        "Done: the job is saved.",
    )
    mock_llm(script)
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "Save the backend intern job"}))
    assert ev[-1]["type"] == "approval" and ev[-1]["action"] == "save_job" and ev[-1]["job"]["id"] == job["id"]
    conv = ev[0]["id"]
    async with get_sessionmaker()() as db:
        assert (await db.execute(select(RecommendationFeedback))).scalars().all() == []  # nothing changed yet
    detail = (await client.get(f"/api/v1/career/conversations/{conv}", headers=h)).json()
    assert detail["pending_approval"]["action"] == "save_job"
    blocked = await client.post("/api/v1/career/chat", headers=h, json={"message": "hi", "conversation_id": conv})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "approval_pending"

    ev2 = events(await client.post(f"/api/v1/career/chat/{conv}/approve", headers=h, json={"approved": True}))
    assert ev2[-1]["type"] == "done"
    assert any(c["type"] == "action" and c["done"] for c in ev2[-1]["cards"])
    async with get_sessionmaker()() as db:
        fb = (await db.execute(select(RecommendationFeedback))).scalars().all()
    assert [(str(f.job_id), f.feedback.value) for f in fb] == [(job["id"], "saved")]
    again = await client.post(f"/api/v1/career/chat/{conv}/approve", headers=h, json={"approved": True})
    assert again.status_code == 409

    # Declining changes nothing.
    ev3 = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "Save it as applied"}))
    c3 = ev3[0]["id"]
    ev4 = events(await client.post(f"/api/v1/career/chat/{c3}/approve", headers=h, json={"approved": False}))
    assert any(c["type"] == "action" and not c["done"] for c in ev4[-1]["cards"])
    async with get_sessionmaker()() as db:
        assert len((await db.execute(select(RecommendationFeedback))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_memory_event_and_isolation(client, auth_headers, mock_llm, setup):
    h, _ = setup
    await client.patch("/api/v1/profile", headers=h, json={"memory_consent": True})
    mock_llm(
        scripted(
            {"query": "I prefer remote roles", "agents": []},
            {},
            "Noted.",
            memories=[
                {
                    "category": "job_preference",
                    "key": "work_modes",
                    "value": "Remote",
                    "items": ["remote"],
                    "confidence": 0.9,
                    "evidence": "I prefer remote roles",
                }
            ],
        )
    )
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "I prefer remote roles"}))
    mem = next(e for e in ev if e["type"] == "memory")
    assert mem["items"][0]["key"] == "work_modes" and ev[-1]["memories_saved"][0]["value"] == "Remote"
    conv = ev[0]["id"]

    other = auth_headers(await register_and_login(client, "intruder@example.com"))
    assert (await client.get(f"/api/v1/career/conversations/{conv}", headers=other)).status_code == 404
    assert (
        await client.post("/api/v1/career/chat", headers=other, json={"message": "x", "conversation_id": conv})
    ).status_code == 404
    assert (await client.delete(f"/api/v1/career/conversations/{conv}", headers=other)).status_code == 404
    assert (await client.get("/api/v1/career/conversations", headers=other)).json() == []

    from app.agents.runtime import get_graph

    assert (await client.delete(f"/api/v1/career/conversations/{conv}", headers=h)).status_code == 200
    detail = await client.get(f"/api/v1/career/conversations/{conv}", headers=h)
    assert detail.status_code == 404
    graph = await get_graph()
    convs = (await client.get("/api/v1/career/conversations", headers=h)).json()
    assert all(c["id"] != conv for c in convs)
    assert graph is not None


def test_provider_problem_messages():
    from app.agents.orchestrator import provider_problem

    class E(Exception):
        def __init__(self, status):
            self.status_code = status

    assert "rate limit" in provider_problem(E(429))
    assert "API key" in provider_problem(E(401))
    assert "LLM_MODEL" in provider_problem(E(404))
    assert "took too long" in provider_problem(TimeoutError())
    assert "returned an error" in provider_problem(E(500))


@pytest.mark.asyncio
async def test_answer_step_failure_keeps_what_the_specialists_found(client, mock_llm, setup):
    h, _ = setup
    mock_llm(
        scripted(
            {"query": "What are my best matches?", "agents": ["matching"]},
            {"Matching Agent": [[{"name": "rank_job_opportunities", "args": {"limit": 3}}], "Ranked."]},
            429,
        )
    )
    ev = events(await client.post("/api/v1/career/chat", headers=h, json={"message": "What are my best matches?"}))
    done = ev[-1]
    assert done["type"] == "done"
    assert done["answer"].startswith("I couldn't write a full answer: the AI provider's rate limit was reached")
    assert "cards below" in done["answer"] and done["degraded"]
    assert any(c["type"] == "jobs" for c in done["cards"])
    assert done["citations"] == []
