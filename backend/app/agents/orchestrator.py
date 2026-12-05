"""Career Orchestrator: route → (run_agent)* → synthesize → remember.

- route: the model reads the conversation, rewrites the latest message as a standalone request and picks
  only the specialists it needs (0–3, in order). If the model fails, a keyword router takes over.
- run_agent: runs the next planned specialist (its own StateGraph) with the findings so far; loops back
  through a conditional edge until the plan is done. A specialist that errors or times out is recorded
  as a failed finding and the run continues.
- synthesize: retrieves passages from the user's documents, then streams the answer. Facts from
  documents must cite [S#]; citations to sources that don't exist are removed after generation.
- remember: with the user's consent, extracts durable career facts from their message (see memory).
State is checkpointed in Postgres per conversation thread, so follow-ups have context and approvals
(interrupts) can pause and resume a run.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph, add_messages
from langgraph.types import RetryPolicy
from pydantic import BaseModel, Field

from app.agents.agents import AGENTS, get_agent
from app.agents.tracing import record
from app.database.session import get_sessionmaker
from app.integrations.llm.chat_model import plain
from app.integrations.llm.client import LLMClient, LLMError, untrusted_block
from app.services.memory.service import MemoryService
from app.services.rag.service import RagService, Retrieved
from app.utils.logging import get_logger

log = get_logger(__name__)
AgentName = Literal["resume", "job_discovery", "matching", "skill_gap", "career_coach", "interview", "application"]
AGENT_TIMEOUT_S = 90
HISTORY = 8


class CareerState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    query: str
    plan: list[str]
    routed_by: str
    step: int
    findings: list[dict]
    cards: list[dict]
    sources: list[dict]
    citations: list[str]
    memories_saved: list[dict]


# ---------------------------------------------------------------------- routing
class RoutePlan(BaseModel):
    query: str = Field(description="The user's latest request rewritten to stand alone (resolve 'it', 'that job').")
    agents: list[AgentName] = Field(default_factory=list, max_length=3, description="Specialists needed, in order")
    needs_documents: bool = Field(False, description="True if the answer should quote the user's resume/saved jobs")


ROUTER_SYSTEM = (
    "You route requests in a career assistant. Pick only the specialists needed, in the order they should "
    "run (each sees the previous ones' findings). Usually one; at most three. Pick none for greetings or "
    "questions answerable without the user's data.\nSpecialists:\n"
    + "\n".join(f"- {a.name}: {a.purpose}" for a in AGENTS.values())
    + "\nExamples: 'Improve my resume summary' -> [resume]. 'Find backend jobs and explain my missing skills' -> "
    "[job_discovery, matching, skill_gap]. 'Save that job' -> [application]."
)

_KEYWORDS: list[tuple[str, str]] = [
    ("application", r"\b(save|saved|bookmark(ed)?|applied|apply|application|track(ing)?)\b"),
    ("resume", r"\b(resume|cv|summary|bullet|rewrite|reword)\b"),
    ("job_discovery", r"\b(find|search|look(ing)? for|openings?|postings?|vacanc\w*|jobs?|internships?|roles?)\b"),
    ("matching", r"\b(match|matches|fit|fits|score|scored|rank|best (jobs|roles)|recommend\w*)\b"),
    ("skill_gap", r"\b(missing|gap|gaps|lack|learn|upskill|what skills)\b"),
    ("interview", r"\b(interviews?|mock|prepare me|prep)\b"),
    ("career_coach", r"\b(career|path|goal|strategy|next steps?|advice|should i|switch)\b"),
]
_SEARCH = r"\b(find|search|look(ing)? for|any|are there|show me (some|new)|openings?)\b"


def keyword_route(text: str) -> list[str]:
    """Fallback router when the model router fails. General rules, applied in pipeline order:
    - job search only with a search verb (or when nothing else applies): "jobs" alone isn't a search;
    - matching alongside resume or skill-gap requests only when fit/score/rank is asked about;
    - the career coach only when no other specialist applies (it's the general default).
    """
    t = text.lower()
    hits = {name for name, pat in _KEYWORDS if re.search(pat, t)}
    if "application" in hits and not re.search(r"\b(save|saved|bookmark|mark|applied|track)", t):
        hits.discard("application")  # "applications" in a general question isn't an action
    if "job_discovery" in hits and not re.search(_SEARCH, t) and hits - {"job_discovery", "career_coach"}:
        hits.discard("job_discovery")
    if "matching" in hits and hits & {"resume", "skill_gap"} and not re.search(r"\b(fit|fits|rank|how well)\b", t):
        hits.discard("matching")
    if "career_coach" in hits and len(hits) > 1:
        hits.discard("career_coach")
    order = ["resume", "job_discovery", "matching", "skill_gap", "interview", "application", "career_coach"]
    return [a for a in order if a in hits][:3] or ["career_coach"]


def _history(messages: list[AnyMessage], n: int = HISTORY) -> str:
    out = []
    for m in messages[-n:]:
        role = "User" if isinstance(m, HumanMessage) else "Assistant"
        out.append(f"{role}: {str(m.content)[:1200]}")
    return "\n".join(out)


async def route(state: CareerState, config: RunnableConfig) -> dict[str, Any]:
    writer = get_stream_writer()
    writer({"type": "status", "text": "Planning"})
    msgs = state["messages"]
    latest = str(msgs[-1].content)
    start = time.perf_counter()
    try:
        res = await LLMClient().complete_json(
            system=ROUTER_SYSTEM,
            user="Conversation (latest last):\n" + untrusted_block("conversation", _history(msgs), 8000),
            schema=RoutePlan,
        )
        plan: list[str] = list(dict.fromkeys(str(a) for a in res.data.agents))[:3]
        query, routed_by = (res.data.query.strip() or latest), "model"
    except LLMError as exc:
        log.warning("router_fallback", error=type(exc).__name__)
        plan, query, routed_by = keyword_route(latest), latest, "keywords"
    await record(config, "orchestrator", node="route", latency_ms=(time.perf_counter() - start) * 1000)
    writer({"type": "plan", "agents": [{"name": a, "label": AGENTS[a].label} for a in plan], "routed_by": routed_by})
    # Reset per-turn fields; messages carry over from earlier turns via the checkpoint.
    return {
        "query": query,
        "plan": plan,
        "routed_by": routed_by,
        "step": 0,
        "findings": [],
        "cards": [],
        "sources": [],
        "citations": [],
        "memories_saved": [],
    }


# ---------------------------------------------------------------------- specialists
def next_step(state: CareerState) -> str:
    return "run_agent" if state.get("step", 0) < len(state.get("plan", [])) else "synthesize"


async def run_agent(state: CareerState, config: RunnableConfig) -> dict[str, Any]:
    name = state["plan"][state["step"]]
    spec = AGENTS[name]
    writer = get_stream_writer()
    writer({"type": "status", "text": spec.status, "agent": name})
    prior = "\n".join(f"- {f['label']}: {f['summary']}" for f in state.get("findings", []) if f.get("summary"))
    task = f"User request: {state['query']}" + (f"\n\nOther specialists found:\n{prior}" if prior else "")
    start = time.perf_counter()
    try:
        async with asyncio.timeout(AGENT_TIMEOUT_S):
            out = await get_agent(name).ainvoke(
                {"messages": [HumanMessage(task)], "rounds": 0}, {**config, "recursion_limit": 14}
            )
    except GraphBubbleUp:
        raise  # approvals (interrupts) must reach the caller
    except Exception as exc:  # noqa: BLE001 — one failing specialist mustn't sink the answer
        error = "timed out" if isinstance(exc, TimeoutError) else "failed"
        log.warning("agent_failed", agent=name, error=type(exc).__name__)
        await record(
            config,
            "orchestrator",
            node=f"run_agent.{name}",
            error=f"{error}: {type(exc).__name__}",
            latency_ms=(time.perf_counter() - start) * 1000,
        )
        writer({"type": "status", "text": f"{spec.label} {error}", "agent": name, "error": True})
        finding: dict[str, Any] = {"agent": name, "label": spec.label, "summary": "", "error": error}
        return {"findings": [*state.get("findings", []), finding], "step": state["step"] + 1}
    msgs = out["messages"]
    arts = [m.artifact for m in msgs if isinstance(m, ToolMessage) and isinstance(m.artifact, dict)]
    summary = str(msgs[-1].content) if isinstance(msgs[-1], AIMessage) else ""
    cards = [
        a
        for a in arts
        if a.get("type")
        in {
            "jobs",
            "job",
            "match",
            "skill_gap",
            "skill_priorities",
            "resume_analysis",
            "rewrite",
            "applications",
            "action",
        }
        and not a.get("empty")
    ]
    sources = [s for a in arts if a.get("type") == "sources" for s in a.get("items", [])]
    await record(config, "orchestrator", node=f"run_agent.{name}", latency_ms=(time.perf_counter() - start) * 1000)
    finding = {
        "agent": name,
        "label": spec.label,
        "summary": summary[:3000],
        "tools": [m.name for m in msgs if isinstance(m, ToolMessage)],
    }
    return {
        "findings": [*state.get("findings", []), finding],
        "cards": [*state.get("cards", []), *cards],
        "sources": [*state.get("sources", []), *sources],
        "step": state["step"] + 1,
    }


# ---------------------------------------------------------------------- answer
SYNTH_SYSTEM = """You are CareerPilot, a careers assistant for job seekers. Write the reply to the user.
Use only: the specialists' findings, the numbered SOURCES from the user's own documents, the remembered facts
the user agreed to share, and the conversation. Rules:
- Put [S#] right after any statement taken from a source. Only cite source numbers that exist.
- State job facts, scores and skills exactly as the findings give them. Never invent jobs, companies, numbers,
  employers, dates or resume content.
- Keep facts about the user separate from your own advice; put advice under a "Suggestions" heading or phrase it
  clearly as a suggestion.
- If something needed isn't available (no resume, no matching jobs, a specialist failed), say so plainly and say
  what would fix it. Don't guess.
- If a sample (invented) posting is mentioned, say it's sample data.
- Be concise: short paragraphs or bullets, markdown allowed, no tables wider than 4 columns."""

_CITE = re.compile(r"\[S(\d+)\]")


def _merge_sources(agent_sources: list[dict], retrieved: list[Retrieved]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    merged: list[dict] = []
    for s in [*agent_sources, *[r.as_card() for r in retrieved]]:
        key = (s["source_id"], s["snippet"][:120])
        if key in seen:
            continue
        seen.add(key)
        merged.append({**s, "id": f"S{len(merged) + 1}"})
    return merged[:8]


def validate_citations(text: str, sources: list[dict]) -> tuple[str, list[str], list[str]]:
    """Remove citations to sources that don't exist. Returns (text, used ids, removed ids)."""
    valid = {s["id"] for s in sources}
    used: list[str] = []
    removed: list[str] = []

    def fix(m: re.Match) -> str:
        sid = f"S{m.group(1)}"
        if sid in valid:
            if sid not in used:
                used.append(sid)
            return m.group(0)
        removed.append(sid)
        return ""

    return _CITE.sub(fix, text), used, removed


async def synthesize(state: CareerState, config: RunnableConfig) -> dict[str, Any]:
    writer = get_stream_writer()
    writer({"type": "status", "text": "Writing the answer"})
    user_id = uuid.UUID(str(config["configurable"]["user_id"]))
    async with get_sessionmaker()() as db:
        memories = await MemoryService(db).for_prompt(user_id)
        retrieved = await RagService(db).retrieve(user_id, state["query"], k=4)
    sources = _merge_sources(state.get("sources", []), retrieved)
    findings = (
        "\n\n".join(
            f"## {f['label']}\n" + (f"(this specialist {f['error']})" if f.get("error") else f["summary"])
            for f in state.get("findings", [])
        )
        or "(no specialists were needed)"
    )
    src_block = "\n\n".join(f"[{s['id']}] {s['title']}\n{s['snippet']}" for s in sources) or "(no relevant passages)"
    prompt = (
        f"Conversation so far:\n{_history(state['messages'][:-1], 6) or '(new conversation)'}\n\n"
        f"Latest request (standalone): {state['query']}\n\n"
        f"Specialist findings:\n{findings}\n\n"
        f"Remembered about the user (they agreed to this):\n{memories or '(nothing)'}\n\n"
        + untrusted_block("sources", src_block, 12000)
    )
    start = time.perf_counter()
    msg = await plain(0.3).ainvoke([SystemMessage(SYNTH_SYSTEM), HumanMessage(prompt)], config)
    await record(
        config, "orchestrator", node="synthesize", latency_ms=(time.perf_counter() - start) * 1000, message=msg
    )
    text, used, removed = validate_citations(str(msg.content), sources)
    if removed:
        log.warning("citations_removed", count=len(removed))
    return {"messages": [AIMessage(text, id=msg.id)], "sources": sources, "citations": used}


async def remember(state: CareerState, config: RunnableConfig) -> dict[str, Any]:
    user_id = uuid.UUID(str(config["configurable"]["user_id"]))
    human = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
    if human is None:
        return {"memories_saved": []}
    async with get_sessionmaker()() as db:
        saved = await MemoryService(db).extract_and_store(user_id, str(human.content), source_ref=human.id)
    items = [{"id": str(s.id), "category": s.category, "key": s.key, "value": s.value} for s in saved]
    if items:
        get_stream_writer()({"type": "memory", "items": items})
    return {"memories_saved": items}


def build_graph():
    g = StateGraph(CareerState)
    retry = RetryPolicy(max_attempts=2, initial_interval=1.0)
    g.add_node("route", route, retry_policy=retry)
    g.add_node("run_agent", run_agent)
    g.add_node("synthesize", synthesize, retry_policy=retry)
    g.add_node("remember", remember)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", next_step, {"run_agent": "run_agent", "synthesize": "synthesize"})
    g.add_conditional_edges("run_agent", next_step, {"run_agent": "run_agent", "synthesize": "synthesize"})
    g.add_edge("synthesize", "remember")
    g.add_edge("remember", END)
    return g
