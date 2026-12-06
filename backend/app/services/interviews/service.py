"""Mock interview sessions: start, answer one question at a time, finish with a summary, history.

Sessions are persistent: questions, every answer (re-answering keeps the earlier attempts) and evaluations
are stored. A summary averages each rubric criterion across the scored answers and compares it with the
previous finished session for the same target, so improvement is visible over time.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.integrations.llm import LLMError
from app.models import InterviewAnswer, InterviewQuestion, InterviewSession, Job
from app.models.enums import InterviewStatus
from app.models.enums import QuestionCategory as C
from app.services import candidate_context
from app.services.interviews import evaluation, questions
from app.services.skills.taxonomy import get_taxonomy
from app.utils.logging import get_logger

log = get_logger(__name__)


async def _target(db: AsyncSession, ctx, role: str | None, job_id: uuid.UUID | None) -> questions.Target:
    if job_id:
        job = await db.get(Job, job_id)
        if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED) or job.duplicate_of_id:
            raise NotFoundError("Job not found.")
        return questions.Target(f"{job.title} at {job.company}", job.title, job, questions.importance_order(job))
    role = (role or "").strip() or ctx.target_role()
    if not role:
        raise AppError("Choose a role or a job to practise for.", code="no_target")
    prof = get_taxonomy().role(role)
    skills = list(prof.core) + list(prof.common) if prof else []
    return questions.Target(role, role, None, skills)


async def start(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    role: str | None = None,
    job_id: uuid.UUID | None = None,
    count: int = 6,
    categories: list[C] | None = None,
    use_ai: bool = True,
) -> InterviewSession:
    ctx = await candidate_context.load(db, user_id)
    target = await _target(db, ctx, role, job_id)
    if categories:
        mix = [categories[i % len(categories)] for i in range(count)]
    else:
        mix = [c for c in questions.DEFAULT_MIX if c != C.job_specific or target.job][:count]
        while len(mix) < count:
            mix.append(C.technical)
    drafts: list[questions.Draft] = questions.templates(target, ctx, mix)
    notes: list[str] = []
    if use_ai and get_settings().llm_configured and ctx.has_resume:
        try:
            ai, notes = await questions.ai_questions(target, ctx, [d.category for d in drafts])
            drafts = [a or d for a, d in zip(ai, drafts, strict=False)] + drafts[len(ai) :]
        except LLMError as exc:
            log.warning("interview.questions_ai_failed", error=type(exc).__name__)
            notes = ["The AI step failed, so these are standard questions built from your resume and the role."]
    if not ctx.has_resume:
        notes.append("No resume yet, so there are no questions about your projects or roles.")
    s = InterviewSession(
        user_id=user_id,
        job_id=target.job.id if target.job else None,
        target_role=target.label[:200],
        status=InterviewStatus.active,
        summary={"notes": notes, "sources": sorted({d.source for d in drafts})},
    )
    for i, d in enumerate(drafts):
        s.questions.append(
            InterviewQuestion(
                position=i,
                category=d.category,
                question=d.question,
                context={"about": d.about, "source": d.source, **d.extra},
            )
        )
    db.add(s)
    await db.commit()
    return await get(db, user_id, s.id)


async def get(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> InterviewSession:
    s = (
        await db.execute(
            select(InterviewSession)
            .where(InterviewSession.id == session_id, InterviewSession.user_id == user_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if s is None:
        raise NotFoundError("Interview not found.")
    return s


async def answer(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, question_id: uuid.UUID, text: str
) -> tuple[InterviewSession, InterviewAnswer]:
    s = await get(db, user_id, session_id)
    if s.status != InterviewStatus.active:
        raise AppError("This interview is finished. Start a new one to practise again.", code="interview_finished")
    q = next((x for x in s.questions if x.id == question_id), None)
    if q is None:
        raise NotFoundError("Question not found in this interview.")
    text = text.strip()
    if not text:
        raise AppError("Write an answer first.")
    ctx = await candidate_context.load(db, user_id)
    ev = await evaluation.evaluate(q.category, q.question, (q.context or {}).get("about"), text, ctx.resume_text)
    a = InterviewAnswer(
        question_id=q.id,
        answer=text,
        scores={
            k: ev[k]
            for k in (
                "method",
                "scores",
                "average",
                "subjective",
                "strengths",
                "improvements",
                "improved_answer_withheld",
            )
            if k in ev
        }
        | ({"model": ev["model"]} if ev.get("model") else {}),
        feedback=ev["feedback"],
        improved_answer=ev["improved_answer"],
    )
    db.add(a)
    await db.commit()
    s = await get(db, user_id, session_id)
    return s, a


def _latest(q: InterviewQuestion) -> InterviewAnswer | None:
    return max(q.answers, key=lambda a: a.created_at) if q.answers else None


def summarize(s: InterviewSession) -> dict:
    per: dict[str, list[int]] = {c: [] for c in evaluation.CRITERIA}
    answered = scored = 0
    by_category: dict[str, list[float]] = {}
    for q in s.questions:
        a = _latest(q)
        if a is None:
            continue
        answered += 1
        meta = a.scores or {}
        sc = meta.get("scores") or {}
        if meta.get("average") is not None:
            scored += 1
            by_category.setdefault(q.category.value, []).append(meta["average"])
        for c, v in sc.items():
            if v.get("score") is not None:
                per[c].append(v["score"])
    averages = {c: round(sum(v) / len(v), 1) if v else None for c, v in per.items()}
    present = {c: v for c, v in averages.items() if v is not None}
    return {
        "questions": len(s.questions),
        "answered": answered,
        "scored": scored,
        "criteria": averages,
        "overall": round(sum(present.values()) / len(present), 1) if present else None,
        "strongest": max(present, key=lambda c: present[c]) if present else None,
        "weakest": min(present, key=lambda c: present[c]) if present else None,
        "by_category": {k: round(sum(v) / len(v), 1) for k, v in by_category.items()},
        "scale": "1–5 per criterion; HR and behavioural scores are judgements, not right or wrong",
    }


async def finish(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> InterviewSession:
    s = await get(db, user_id, session_id)
    summ = summarize(s)
    if summ["answered"] == 0:
        raise AppError("Answer at least one question before finishing.", code="nothing_answered")
    prev = (
        await db.execute(
            select(InterviewSession)
            .where(
                InterviewSession.user_id == user_id,
                InterviewSession.status == InterviewStatus.completed,
                InterviewSession.target_role == s.target_role,
                InterviewSession.id != s.id,
            )
            .order_by(InterviewSession.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    prev_result = (prev.summary or {}).get("result") if prev is not None else None
    if prev is not None and prev_result:
        before = prev_result["criteria"]
        summ["compared_with"] = {
            "session_id": str(prev.id),
            "date": prev.updated_at.isoformat(),
            "change": {
                c: round(summ["criteria"][c] - before[c], 1)
                for c in evaluation.CRITERIA
                if summ["criteria"].get(c) is not None and before.get(c) is not None
            },
        }
    s.status = InterviewStatus.completed
    s.summary = {**(s.summary or {}), "result": summ, "finished_at": datetime.now(UTC).isoformat()}
    await db.commit()
    return await get(db, user_id, session_id)


async def history(db: AsyncSession, user_id: uuid.UUID) -> list[InterviewSession]:
    rows = await db.execute(
        select(InterviewSession).where(InterviewSession.user_id == user_id).order_by(InterviewSession.created_at.desc())
    )
    return list(rows.scalars().all())


async def delete(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    s = await get(db, user_id, session_id)
    await db.delete(s)
    await db.commit()


def serialize_answer(a: InterviewAnswer) -> dict:
    sc = a.scores or {}
    return {
        "id": str(a.id),
        "answer": a.answer,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "method": sc.get("method"),
        "scores": sc.get("scores") or {},
        "average": sc.get("average"),
        "subjective": sc.get("subjective", False),
        "strengths": sc.get("strengths") or [],
        "improvements": sc.get("improvements") or [],
        "feedback": a.feedback,
        "improved_answer": a.improved_answer,
        "improved_answer_withheld": sc.get("improved_answer_withheld") or [],
    }


def serialize(s: InterviewSession, full: bool = True) -> dict:
    qs = []
    for q in s.questions:
        attempts = sorted(q.answers, key=lambda a: a.created_at)
        qs.append(
            {
                "id": str(q.id),
                "position": q.position,
                "category": q.category.value,
                "category_label": questions.CATEGORY_LABEL[q.category],
                "question": q.question,
                "about": (q.context or {}).get("about"),
                "source": (q.context or {}).get("source", "template"),
                "answers": [serialize_answer(a) for a in attempts] if full else [],
                "answered": bool(attempts),
            }
        )
    nxt = next((q for q in qs if not q["answered"]), None)
    summ = s.summary or {}
    return {
        "id": str(s.id),
        "target": s.target_role,
        "job_id": str(s.job_id) if s.job_id else None,
        "status": s.status.value,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "notes": summ.get("notes", []),
        "question_sources": summ.get("sources", []),
        "next_question_id": nxt["id"] if nxt else None,
        "progress": {"answered": sum(q["answered"] for q in qs), "questions": len(qs)},
        "result": summ.get("result"),
        "live": summarize(s) if s.status == InterviewStatus.active else None,
        "questions": qs,
        "criteria": evaluation.LABEL,
    }
