"""End-to-end assistant evaluation: workflow completion, routing, tool selection, error recovery,
structured-output validity, latency and tokens.

    python -m app.evaluation.agents --delay 6      # uses the configured AI model; needs the database

Runs every request in evaluation/datasets/agent_workflows.json through the real orchestrator as a
temporary synthetic user (deleted afterwards), then reads what happened from `agent_traces`.
Metrics:
  completion          answer produced, not the degraded fallback, no unhandled error
  routing exact-set   specialists that ran == labelled specialists
  tool recall         share of labelled tool groups where at least one listed tool was called
  tool errors         tool calls that failed
  recovered           runs with a failed step that still produced an answer
  structured output   router plans produced by the model (not the keyword fallback)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
import uuid
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from app.agents.runtime import delete_thread, get_graph
from app.core.security import hash_password
from app.database.session import dispose_engine, get_sessionmaker
from app.models import AgentTrace, CandidateProfile, CandidateSkill, User, UserProfile
from app.models.enums import ExperienceLevel, TraceStatus
from app.repositories.skill_repository import ensure_skills
from app.services.skills.taxonomy import get_taxonomy

DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "agent_workflows.json"
SKILLS = ["python", "fastapi", "postgresql", "docker", "git", "sql", "redis"]


async def _make_user() -> uuid.UUID:
    tax = get_taxonomy()
    async with get_sessionmaker()() as db:
        u = User(
            email=f"agent-eval-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=hash_password(uuid.uuid4().hex),
            full_name="Eval User",
        )
        db.add(u)
        await db.flush()
        db.add(
            UserProfile(
                user_id=u.id,
                target_roles=["Backend Developer"],
                preferred_locations=["Bengaluru"],
                work_modes=["onsite", "hybrid", "remote"],
                employment_types=["internship", "full_time"],
                experience_level=ExperienceLevel.entry,
                onboarding_completed=True,
            )
        )
        db.add(
            CandidateProfile(
                user_id=u.id,
                full_name="Eval User",
                location="Bengaluru",
                summary="Final-year computer science student building Python backends.",
                education=[
                    {"institution": "Synthetic Institute of Technology", "degree": "B.E.", "graduation_year": 2027}
                ],
                experience=[
                    {
                        "company": "Synthetic Labs",
                        "title": "Backend Intern",
                        "start": "Jun 2025",
                        "end": "Aug 2025",
                        "bullets": ["Built REST APIs with FastAPI and PostgreSQL"],
                    }
                ],
                projects=[{"name": "Job tracker", "technologies": ["Python", "FastAPI", "PostgreSQL", "Docker"]}],
            )
        )
        ids = await ensure_skills(db, [(s, tax.display(s), tax.category(s)) for s in SKILLS])
        for s in SKILLS:
            db.add(CandidateSkill(user_id=u.id, skill_id=ids[s], evidence=[{"section": "skills"}], source="resume"))
        await db.commit()
        return u.id


async def _drop_user(uid: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:
        u = await db.get(User, uid)
        if u is not None:
            await db.delete(u)
            await db.commit()


async def run(delay: float = 0.0, limit: int | None = None) -> str:
    items = json.loads(DATASET.read_text())["items"][:limit]
    graph = await get_graph()
    uid = await _make_user()
    rows = []
    try:
        for i, it in enumerate(items):
            if i and delay:
                await asyncio.sleep(delay)
            run_id, thread = uuid.uuid4().hex, f"eval-{uuid.uuid4().hex}"
            cfg: RunnableConfig = {"configurable": {"thread_id": thread, "user_id": str(uid), "run_id": run_id}}
            start = time.perf_counter()
            error = None
            try:
                await graph.ainvoke({"messages": [HumanMessage(it["q"], id=uuid.uuid4().hex)]}, cfg)
                state = (await graph.aget_state(cfg)).values
            except Exception as exc:  # noqa: BLE001 - an unhandled failure is a result, not a crash
                error, state = type(exc).__name__, {}
            secs = time.perf_counter() - start
            await delete_thread(thread)
            async with get_sessionmaker()() as db:
                traces = list((await db.execute(select(AgentTrace).where(AgentTrace.run_id == run_id))).scalars())
            answer = next((m for m in reversed(state.get("messages", [])) if isinstance(m, AIMessage)), None)
            tools = {t.tool for t in traces if t.tool}
            tool_errors = sum(1 for t in traces if t.tool and t.status == TraceStatus.failed)
            failed_steps = sum(1 for t in traces if t.status == TraceStatus.failed)
            plan = state.get("plan", [])
            groups = it["tools"]
            rows.append(
                {
                    "q": it["q"],
                    "complete": bool(answer and str(answer.content).strip())
                    and not state.get("degraded")
                    and not error,
                    "routed": sorted(plan) == sorted(it["agents"]),
                    "plan": plan,
                    "routed_by": state.get("routed_by"),
                    "tool_recall": sum(1 for g in groups if tools & set(g)) / len(groups),
                    "tools": sorted(tools),
                    "tool_errors": tool_errors,
                    "failed_steps": failed_steps,
                    "recovered": failed_steps > 0 and bool(answer) and not error,
                    "error": error or state.get("degraded"),
                    "seconds": round(secs, 1),
                    "tokens": sum((t.input_tokens or 0) + (t.output_tokens or 0) for t in traces),
                }
            )
    finally:
        await _drop_user(uid)

    n = len(rows)
    with_fail = [r for r in rows if r["failed_steps"]]
    lines = [
        f"Assistant workflows: {n} requests",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Completion | {sum(r['complete'] for r in rows)}/{n} |",
        f"| Routing exact-set | {sum(r['routed'] for r in rows)}/{n} |",
        f"| Tool recall | {round(statistics.mean(r['tool_recall'] for r in rows), 3) if rows else 0} |",
        f"| Tool call errors | {sum(r['tool_errors'] for r in rows)} |",
        f"| Runs with a failed step | {len(with_fail)} "
        f"(recovered with an answer: {sum(r['recovered'] for r in with_fail)}) |",
        f"| Router plan from the model (valid structured output) | "
        f"{sum(r['routed_by'] == 'model' for r in rows)}/{n} |",
        f"| Seconds per request (median / max) | {statistics.median([r['seconds'] for r in rows]) if rows else 0} / "
        f"{max((r['seconds'] for r in rows), default=0)} |",
        f"| Tokens per request (median) | {statistics.median([r['tokens'] for r in rows]) if rows else 0} |",
        "",
        "Per request:",
    ]
    for r in rows:
        flag = "ok" if r["complete"] else f"INCOMPLETE ({r['error']})"
        lines.append(
            f"- {r['q']}: {flag}; plan {r['plan']} ({r['routed_by']}); tools {r['tools']}; "
            f"tool recall {r['tool_recall']}; {r['seconds']} s"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between requests (free-tier rate limits)")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()

    async def go() -> None:
        try:
            print(await run(a.delay, a.limit))
        finally:
            from app.agents.runtime import close_graph

            await close_graph()
            await dispose_engine()

    asyncio.run(go())


if __name__ == "__main__":
    main()
