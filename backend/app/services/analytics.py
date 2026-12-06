"""Career analytics and AI usage, computed from the user's own records.

Every number is a count or average over rows that exist; nothing is estimated or filled in. Sections that
don't have enough data say so (`available: false` with a reason) rather than showing zeros as if they
meant something. Rates always come with their numerator and denominator.
"""

from __future__ import annotations

import statistics
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError
from app.models import (
    AgentTrace,
    Application,
    CareerDocument,
    Conversation,
    ConversationMessage,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    Job,
    LearningProgress,
    LearningRoadmap,
    LLMCall,
    Recommendation,
    RecommendationRun,
    UserProfile,
)
from app.models.enums import ApplicationStatus as S
from app.models.enums import InterviewStatus, MessageRole, MilestoneStatus, TraceStatus
from app.services.career import market, skill_gap

REACHED_APPLIED = {S.applied, S.assessment, S.interview, S.offer}
STRONG = 75.0


def _week(d: datetime | date) -> date:
    day = d.date() if isinstance(d, datetime) else d
    return day - timedelta(days=day.weekday())


def _weeks(n: int, today: date | None = None) -> list[date]:
    start = _week(today or datetime.now(UTC).date())
    return [start - timedelta(weeks=i) for i in range(n - 1, -1, -1)]


def _rate(num: int, den: int) -> dict:
    return {"num": num, "den": den, "rate": round(num / den, 3) if den else None}


def _reached(app: Application) -> set[S]:
    seen = {S(h["status"]) for h in app.status_history or [] if h.get("status") in {x.value for x in S}}
    seen.add(app.status)
    if app.applied_at:
        seen.add(S.applied)
    return seen


async def overview(db: AsyncSession, user_id: uuid.UUID, weeks: int = 12) -> dict:
    s = get_settings()
    weeks_list = _weeks(weeks)
    since = datetime.combine(weeks_list[0], datetime.min.time(), tzinfo=UTC)

    # ------------------------------------------------ jobs and applications
    visible: list = [Job.is_active.is_(True), Job.duplicate_of_id.is_(None)]
    if not s.DEMO_JOBS_ENABLED:
        visible.append(Job.is_demo.is_(False))
    discovered = (await db.execute(select(func.count(Job.id)).where(*visible))).scalar_one()
    recs = (
        await db.execute(
            select(Recommendation.score, Job.title, Job.category)
            .join(Job, Job.id == Recommendation.job_id)
            .where(Recommendation.user_id == user_id)
        )
    ).all()
    apps = list((await db.execute(select(Application).where(Application.user_id == user_id))).scalars())
    reached = [_reached(a) for a in apps]
    n_applied = sum(1 for r in reached if r & REACHED_APPLIED or (S.rejected in r and S.applied in r))
    n_interview = sum(1 for r in reached if r & {S.interview, S.offer})
    n_offer = sum(1 for r in reached if S.offer in r)
    funnel = {
        "discovered": discovered,
        "matched": len(recs),
        "strong_matches": sum(1 for r in recs if r.score >= STRONG),
        "tracked": len(apps),
        "applied": n_applied,
        "interviews": n_interview,
        "offers": n_offer,
    }
    conversion = {
        "tracked_to_applied": _rate(n_applied, len(apps)),
        "applied_to_interview": _rate(n_interview, n_applied),
        "interview_to_offer": _rate(n_offer, n_interview),
    }
    status_counts = Counter(a.status.value for a in apps)
    status_distribution = [{"status": st.value, "count": status_counts.get(st.value, 0)} for st in S]

    added = Counter(_week(a.created_at) for a in apps if a.created_at >= since)
    applied_w = Counter(_week(a.applied_at) for a in apps if a.applied_at and a.applied_at >= since)
    over_time = [{"week": w.isoformat(), "added": added.get(w, 0), "applied": applied_w.get(w, 0)} for w in weeks_list]

    # ------------------------------------------------ matches by role and category
    tax_roles = [
        market.role_filter(r)
        for r in (
            "backend developer",
            "ai/ml engineer",
            "data scientist",
            "full stack developer",
            "frontend developer",
            "devops engineer",
        )
    ]
    by_role: dict[str, list[float]] = defaultdict(list)
    cats: Counter = Counter()
    for r in recs:
        role = next((rf.label for rf in tax_roles if rf.match(r.title)), "Other roles")
        by_role[role].append(r.score)
        cats[(r.category or "Not categorised").strip()[:60]] += 1
    top_roles = sorted(
        ({"role": k, "matches": len(v), "avg_score": round(statistics.mean(v), 1)} for k, v in by_role.items()),
        key=lambda x: (x["role"] == "Other roles", -float(x["avg_score"])),  # type: ignore[arg-type]
    )
    cat_items = cats.most_common()
    categories = [{"category": c, "count": n} for c, n in cat_items[:7]]
    if len(cat_items) > 7:
        categories.append({"category": "Other", "count": sum(n for _, n in cat_items[7:])})

    runs = list(
        (
            await db.execute(
                select(RecommendationRun)
                .where(RecommendationRun.user_id == user_id)
                .order_by(RecommendationRun.created_at.desc())
                .limit(20)
            )
        ).scalars()
    )[::-1]
    rec_trend = [
        {
            "at": r.created_at.isoformat(),
            "kept": r.kept,
            "avg_score": r.avg_score,
            "top_score": r.top_score,
            "strong": r.strong,
        }
        for r in runs
    ]

    # ------------------------------------------------ skills
    prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalar_one_or_none()
    target_role = prefs.target_roles[0] if prefs and prefs.target_roles else None
    skills_block: dict = {"available": False, "reason": "Add a target role in Settings to see skill demand."}
    if target_role:
        try:
            gaps = await skill_gap.analyze(db, user_id, role=target_role)
        except AppError as exc:
            skills_block = {"available": False, "reason": exc.message}
        else:
            mk = gaps["basis"].get("market") or {}
            status = {r["skill"]: r["status"] for r in gaps["requirements"]}
            m = await market.insights(db, target_role)
            skills_block = {
                "available": True,
                "role": gaps["basis"].get("role"),
                "sample_size": mk.get("sample_size", 0),
                "sufficient": mk.get("sufficient", False),
                "caveat": m["caveat"],
                "demand": [
                    {
                        "skill": x["display"],
                        "postings": x["postings"],
                        "share": x["share"],
                        "on_profile": status.get(x["skill"]) in ("strong", "intermediate", "not_assessed"),
                    }
                    for x in m["skills"][:10]
                ],
                "top_gaps": [
                    {"rank": g["rank"], "skill": g["display"], "priority": g["priority_label"], "status": g["status"]}
                    for g in gaps["gaps"][:5]
                ],
                "profile_available": gaps["profile_available"],
            }

    # ------------------------------------------------ learning
    roadmaps = list((await db.execute(select(LearningRoadmap).where(LearningRoadmap.user_id == user_id))).scalars())
    ms = [m for r in roadmaps if r.status != "archived" for m in r.milestones]
    done = [m for m in ms if m.status == MilestoneStatus.completed]
    completions = list(
        (
            await db.execute(
                select(LearningProgress.created_at).where(
                    LearningProgress.user_id == user_id,
                    LearningProgress.status == MilestoneStatus.completed,
                    LearningProgress.created_at >= since,
                )
            )
        ).scalars()
    )
    comp_w = Counter(_week(c) for c in completions)
    learning = {
        "roadmaps": len([r for r in roadmaps if r.status != "archived"]),
        "milestones": len(ms),
        "completed": len(done),
        "hours_total": round(sum(m.estimated_hours or 0 for m in ms if m.status != MilestoneStatus.skipped), 1),
        "hours_completed": round(sum(m.estimated_hours or 0 for m in done), 1),
        "completions_by_week": [{"week": w.isoformat(), "completed": comp_w.get(w, 0)} for w in weeks_list],
    }

    # ------------------------------------------------ interviews
    sessions = list(
        (
            await db.execute(
                select(InterviewSession)
                .where(InterviewSession.user_id == user_id)
                .order_by(InterviewSession.created_at)
            )
        ).scalars()
    )
    scored = [
        {"at": x.updated_at.isoformat(), "target": x.target_role, "overall": (x.summary or {})["result"]["overall"]}
        for x in sessions
        if x.status == InterviewStatus.completed and (x.summary or {}).get("result", {}).get("overall") is not None
    ]
    answers = (
        (
            await db.execute(
                select(InterviewAnswer.created_at)
                .join(InterviewQuestion, InterviewQuestion.id == InterviewAnswer.question_id)
                .join(InterviewSession, InterviewSession.id == InterviewQuestion.session_id)
                .where(InterviewSession.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )
    interviews = {"sessions": len(sessions), "answers": len(answers), "scored_sessions": scored[-20:]}

    # ------------------------------------------------ activity by week
    docs = (
        (await db.execute(select(CareerDocument.created_at).where(CareerDocument.user_id == user_id))).scalars().all()
    )
    chats = (
        (
            await db.execute(
                select(ConversationMessage.created_at)
                .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
                .where(
                    Conversation.user_id == user_id,
                    ConversationMessage.role == MessageRole.user,
                    ConversationMessage.created_at >= since,
                )
            )
        )
        .scalars()
        .all()
    )
    changes = Counter(
        _week(datetime.fromisoformat(h["at"]))
        for a in apps
        for h in a.status_history or []
        if h.get("at") and datetime.fromisoformat(h["at"]) >= since
    )
    ans_w = Counter(_week(t) for t in answers if t >= since)
    doc_w = Counter(_week(t) for t in docs if t >= since)
    chat_w = Counter(_week(t) for t in chats)
    activity = [
        {
            "week": w.isoformat(),
            "application_updates": changes.get(w, 0),
            "interview_answers": ans_w.get(w, 0),
            "documents": doc_w.get(w, 0),
            "milestones_completed": comp_w.get(w, 0),
            "assistant_messages": chat_w.get(w, 0),
        }
        for w in weeks_list
    ]

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "weeks": weeks,
        "funnel": funnel,
        "conversion": conversion,
        "status_distribution": status_distribution,
        "applications_over_time": over_time,
        "top_roles": top_roles,
        "job_categories": categories,
        "recommendation_trend": rec_trend,
        "skills": skills_block,
        "learning": learning,
        "interviews": interviews,
        "activity": activity,
    }


# ---------------------------------------------------------------- AI usage / observability
def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = max(0, min(len(v) - 1, round(p * (len(v) - 1))))
    return round(v[k])


def _cost(tokens_in: int, tokens_out: int) -> float | None:
    s = get_settings()
    if s.LLM_COST_INPUT_PER_MTOK is None or s.LLM_COST_OUTPUT_PER_MTOK is None:
        return None
    return round(tokens_in / 1e6 * s.LLM_COST_INPUT_PER_MTOK + tokens_out / 1e6 * s.LLM_COST_OUTPUT_PER_MTOK, 4)


async def ai_usage(db: AsyncSession, user_id: uuid.UUID | None, days: int = 30) -> dict:
    """AI calls by feature and assistant runs. `user_id=None` aggregates every user (operators only)."""
    since = datetime.now(UTC) - timedelta(days=days)
    q = select(LLMCall).where(LLMCall.created_at >= since)
    t = select(AgentTrace).where(AgentTrace.created_at >= since)
    if user_id is not None:
        q, t = q.where(LLMCall.user_id == user_id), t.where(AgentTrace.user_id == user_id)
    calls = list((await db.execute(q)).scalars())
    traces = list((await db.execute(t)).scalars())

    by_feature: dict[str, list[LLMCall]] = defaultdict(list)
    for c in calls:
        by_feature[c.feature].append(c)
    # Assistant model steps are traced per agent node; count them as their own feature.
    steps = [x for x in traces if x.model]
    features: list[dict] = []
    for name, rows in sorted(by_feature.items()):
        lat = [r.latency_ms for r in rows if r.ok and r.latency_ms is not None]
        tin, tout = sum(r.input_tokens for r in rows), sum(r.output_tokens for r in rows)
        features.append(
            {
                "feature": name,
                "calls": len(rows),
                "failed": sum(1 for r in rows if not r.ok),
                "errors": dict(Counter(r.error_type for r in rows if not r.ok and r.error_type)),
                "p50_ms": _pct(lat, 0.5),
                "p95_ms": _pct(lat, 0.95),
                "input_tokens": tin,
                "output_tokens": tout,
                "cost_usd": _cost(tin, tout),
                "models": dict(Counter(r.model for r in rows)),
            }
        )
    if steps:
        lat = [x.latency_ms for x in steps if x.status == TraceStatus.succeeded and x.latency_ms is not None]
        tin = sum(x.input_tokens or 0 for x in steps)
        tout = sum(x.output_tokens or 0 for x in steps)
        features.append(
            {
                "feature": "assistant_agents",
                "calls": len(steps),
                "failed": sum(1 for x in steps if x.status == TraceStatus.failed),
                "errors": {},
                "p50_ms": _pct(lat, 0.5),
                "p95_ms": _pct(lat, 0.95),
                "input_tokens": tin,
                "output_tokens": tout,
                "cost_usd": _cost(tin, tout),
                "models": dict(Counter(x.model for x in steps if x.model)),
            }
        )

    runs: dict[str, list[AgentTrace]] = defaultdict(list)
    for x in traces:
        runs[x.run_id].append(x)
    run_rows = []
    for trace_rows in runs.values():
        failed_nodes = [x for x in trace_rows if x.status == TraceStatus.failed]
        run_rows.append({"failed": bool(failed_nodes), "tools": sum(1 for x in trace_rows if x.tool)})
    tool_counts = Counter(x.tool for x in traces if x.tool)
    tool_fail = Counter(x.tool for x in traces if x.tool and x.status == TraceStatus.failed)
    tin_all = sum(int(f["input_tokens"]) for f in features)
    tout_all = sum(int(f["output_tokens"]) for f in features)
    s = get_settings()
    return {
        "days": days,
        "scope": "you" if user_id is not None else "all users",
        "totals": {
            "calls": sum(f["calls"] for f in features),
            "failed": sum(f["failed"] for f in features),
            "input_tokens": tin_all,
            "output_tokens": tout_all,
            "cost_usd": _cost(tin_all, tout_all),
            "cost_configured": s.LLM_COST_INPUT_PER_MTOK is not None and s.LLM_COST_OUTPUT_PER_MTOK is not None,
        },
        "features": sorted(features, key=lambda f: -f["calls"]),
        "assistant": {
            "runs": len(run_rows),
            "runs_with_failures": sum(1 for r in run_rows if r["failed"]),
            "tool_calls": sum(tool_counts.values()),
            "tools": [{"tool": k, "calls": v, "failed": tool_fail.get(k, 0)} for k, v in tool_counts.most_common(15)],
        },
        "note": "Metadata only: no prompts, answers or resume text are stored. Latency is per provider request.",
    }
