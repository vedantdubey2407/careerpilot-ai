"""Agent tools over the existing, tested services.

Every tool:
- takes the user id from the run config (`configurable.user_id`), never from model arguments, so a
  model can't read another user's data;
- opens its own DB session (tools may run concurrently);
- returns (content, artifact): compact text for the model, and a structured card for the UI;
- reports failures as text the agent can react to, rather than raising.
Consequential actions (saving a job / updating application status) pause for the user's approval
with a LangGraph interrupt.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.types import interrupt
from sqlalchemy import select

from app.config import get_settings
from app.core.errors import AppError
from app.database.session import get_sessionmaker
from app.integrations.llm.client import LLMError
from app.models import Job, Recommendation, Resume, ResumeVersion
from app.models.enums import FeedbackType, SkillImportance
from app.repositories.resume_repository import CandidateRepository
from app.services.jobs.presenter import to_card, user_skill_names
from app.services.jobs.query_parser import parse_query
from app.services.jobs.search import hybrid_search
from app.services.matching.features import candidate_features, job_features
from app.services.matching.scorer import match
from app.services.matching.service import RecommendationService
from app.services.memory.service import MemoryService
from app.services.rag.service import RagService
from app.services.resume.analysis import analyze
from app.services.resume.improvement import improve_text
from app.services.resume.schemas import ParseResult
from app.services.resume.service import render_text
from app.services.skills.taxonomy import get_taxonomy

Artifact = dict[str, Any]


def _uid(config: RunnableConfig) -> uuid.UUID:
    return uuid.UUID(str(config["configurable"]["user_id"]))


def _job_card(job: Job, score: float | None = None) -> dict:
    return {
        "id": str(job.id),
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "work_mode": job.work_mode.value,
        "employment_type": job.employment_type.value,
        "experience_level": job.experience_level.value,
        "url": job.url,
        "is_demo": job.is_demo,
        "match_score": score,
    }


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value).strip())
    except ValueError:
        return None


async def _visible_job(db, job_id: str) -> Job | None:
    jid = _parse_uuid(job_id)
    if jid is None:
        return None
    job = await db.get(Job, jid)
    if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED):
        return None
    return job


async def _primary_version(db, user_id: uuid.UUID) -> tuple[Resume, ResumeVersion] | None:
    resume = (
        await db.execute(select(Resume).where(Resume.user_id == user_id, Resume.is_primary.is_(True)))
    ).scalar_one_or_none()
    if resume is None:
        return None
    v = (
        await db.execute(
            select(ResumeVersion)
            .where(ResumeVersion.resume_id == resume.id)
            .order_by(ResumeVersion.version_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return (resume, v) if v and v.parsed_data else None


# ====================================================================== resume agent
@tool(response_format="content_and_artifact")
async def get_candidate_profile(config: RunnableConfig) -> tuple[str, Artifact]:
    """Get the user's career profile: stated preferences, resume summary, education, experience, projects, skills."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        from app.models import UserProfile

        prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == uid))).scalar_one_or_none()
        repo = CandidateRepository(db)
        prof = await repo.get_profile(uid)
        skills = await repo.list_skills(uid)
        feats, exp = candidate_features(prefs, prof, skills)
    if prof is None and not skills:
        return "The user has no resume or profile skills yet.", {"type": "profile", "empty": True}
    skill_names = sorted(s.display for s in feats.skills.values())
    data = {
        "target_roles": feats.target_roles,
        "preferred_locations": feats.preferred_locations,
        "work_modes": feats.work_modes,
        "employment_types": feats.employment_types,
        "location": feats.location,
        "summary": (prof.summary if prof else None),
        "education": [
            {k: e.get(k) for k in ("institution", "degree", "field", "graduation_year")}
            for e in (prof.education if prof else [])
        ],
        "experience": [
            {k: e.get(k) for k in ("title", "company", "start", "end", "kind")}
            for e in (prof.experience if prof else [])
        ],
        "projects": [
            {"name": p.get("name"), "technologies": p.get("technologies")} for p in (prof.projects if prof else [])
        ],
        "skills": skill_names,
        "effective_years_experience": feats.effective_years,
        "is_student": feats.is_student,
    }
    return json.dumps(data, default=str), {
        "type": "profile",
        "skills": skill_names[:20],
        "experience_months": exp.total_months if exp else None,
    }


@tool(response_format="content_and_artifact")
async def analyze_resume(config: RunnableConfig, target_role: str | None = None) -> tuple[str, Artifact]:
    """Score the user's primary resume with CareerPilot's transparent rubric (optionally for a target role)."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        pv = await _primary_version(db, uid)
    if pv is None:
        return "The user hasn't uploaded and parsed a resume yet.", {"type": "resume_analysis", "empty": True}
    resume, v = pv
    parsed = ParseResult.model_validate(v.parsed_data)
    report = analyze(parsed, v.extracted_text or render_text(parsed), target_role or v.target_role)
    content = {
        "overall_score": report.overall_score,
        "rubric_note": report.disclaimer,
        "categories": [{"name": c.label, "score": c.score, "applicable": c.applicable} for c in report.categories],
        "top_actions": report.top_actions,
        "strengths": report.strengths,
        "weak_bullets": [w.text for w in report.weak_bullets][:5],
    }
    art = {
        "type": "resume_analysis",
        "resume_id": str(resume.id),
        "overall_score": report.overall_score,
        "top_actions": report.top_actions[:4],
    }
    return json.dumps(content), art


@tool(response_format="content_and_artifact")
async def improve_resume_section(
    config: RunnableConfig,
    text: str,
    kind: Literal["bullet", "summary", "project_description"] = "bullet",
    target_role: str | None = None,
) -> tuple[str, Artifact]:
    """Rewrite one bullet / the summary / a project description from the user's resume. The rewrite is checked
    so it adds no new numbers, skills or names that aren't in the resume; if the check fails it is withheld."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        pv = await _primary_version(db, uid)
    if pv is None:
        return "No parsed resume to improve.", {"type": "rewrite", "empty": True}
    _, v = pv
    source = v.extracted_text or render_text(ParseResult.model_validate(v.parsed_data))
    if kind != "summary" and text.strip().lower() not in source.lower():
        return "That text isn't in the user's resume; only their own resume content can be rewritten.", {
            "type": "rewrite",
            "rejected": True,
        }
    try:
        out = await improve_text(kind, text, source, target_role)
    except LLMError as exc:
        return f"Rewrite unavailable: {exc}", {"type": "rewrite", "error": True}
    art = {
        "type": "rewrite",
        "kind": kind,
        "original": out.original,
        "improved": out.improved,
        "what_changed": out.what_changed,
        "passed_integrity_check": out.guard.passed,
    }
    if not out.guard.passed or not out.improved:
        return "The rewrite added facts not in the resume, so it was withheld. Suggest the user edit it manually.", art
    return json.dumps({k: art[k] for k in ("original", "improved", "what_changed")}), art


@tool(response_format="content_and_artifact")
async def extract_skills(text: str) -> tuple[str, Artifact]:
    """Find the skills (from CareerPilot's skill taxonomy) mentioned in any text, e.g. a pasted job description."""
    found = sorted({m.name for m in get_taxonomy().find(text)})
    tax = get_taxonomy()
    names = [tax.display(n) for n in found]
    return (", ".join(names) or "No known skills found."), {"type": "skills", "skills": names}


# ====================================================================== job discovery agent
@tool(response_format="content_and_artifact")
async def search_jobs(config: RunnableConfig, query: str, limit: int = 8) -> tuple[str, Artifact]:
    """Search active job postings with a natural-language query (role, skills, location, remote, level, type)."""
    uid = _uid(config)
    parsed = parse_query(query)
    async with get_sessionmaker()() as db:
        res = await hybrid_search(db, parsed.criteria, limit=max(1, min(limit, 15)))
        scores, _ = await RecommendationService(db).for_jobs(uid, [j.id for j, _ in res.jobs])
    cards = [_job_card(j, scores.get(j.id)) for j, _ in res.jobs]
    lines = [
        f"- id={c['id']} | {c['title']} | {c['company']} | {c['location'] or 'location n/a'} | {c['work_mode']}"
        f" | {c['experience_level']}" + (" | SAMPLE (not a real job)" if c["is_demo"] else "")
        for c in cards
    ]
    head = f"{res.total} postings match; interpreted as: {'; '.join(parsed.interpretation) or 'free text'}."
    return head + ("\n" + "\n".join(lines) if lines else "\nNo postings found."), {
        "type": "jobs",
        "query": query,
        "total": res.total,
        "interpretation": parsed.interpretation,
        "items": cards,
    }


@tool(response_format="content_and_artifact")
async def fetch_job_details(config: RunnableConfig, job_id: str) -> tuple[str, Artifact]:
    """Get one posting's full details: description, required/preferred skills, level, salary, location, source."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
        if job is None:
            return f"No visible job with id {job_id}.", {"type": "error"}
        mine = await user_skill_names(db, uid)
        card = to_card(job, mine)
    data = {
        **_job_card(job),
        "required_skills": card.required_skills,
        "preferred_skills": card.preferred_skills,
        "min_years": job.min_years,
        "posted_at": job.posted_at,
        "is_active": job.is_active,
        "source": job.source,
        "description": job.description[:4000],
    }
    return json.dumps(data, default=str), {"type": "job", "item": _job_card(job)}


@tool(response_format="content_and_artifact")
async def verify_job_freshness(job_id: str) -> tuple[str, Artifact]:
    """Check whether a posting is still active and when it was posted and last seen at its source."""
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
    if job is None:
        return f"No visible job with id {job_id}.", {"type": "error"}
    data = {
        "is_active": job.is_active,
        "posted_at": job.posted_at,
        "last_seen_at": job.last_seen_at,
        "expires_at": job.expires_at,
    }
    return json.dumps(data, default=str), {"type": "freshness", "job_id": str(job.id), **data}


# ====================================================================== matching agent
@tool(response_format="content_and_artifact")
async def rank_job_opportunities(config: RunnableConfig, limit: int = 8, refresh: bool = False) -> tuple[str, Artifact]:
    """The user's top job matches ranked by CareerPilot's match score (generates them if none exist or refresh=True)."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        svc = RecommendationService(db)
        rows, total, last = await svc.list_recommendations(uid, "active", max(1, min(limit, 15)), 0, None)
        if refresh or not rows:
            try:
                await svc.generate(uid)
            except AppError as exc:
                return exc.message, {"type": "error", "message": exc.message}
            rows, total, last = await svc.list_recommendations(uid, "active", max(1, min(limit, 15)), 0, None)
    cards = [_job_card(job, rec.score) for rec, job, _ in rows]
    lines = [
        f"- id={c['id']} | score {c['match_score']:.0f} | {c['title']} | {c['company']} | {c['location'] or 'n/a'}: "
        f"{rec.explanation.get('summary', '')}"
        for c, (rec, _, _) in zip(cards, rows, strict=True)
    ]
    return (f"{total} matches. Top {len(cards)}:\n" + "\n".join(lines)) if cards else "No matches yet.", {
        "type": "jobs",
        "query": "Your top matches",
        "total": total,
        "items": cards,
    }


@tool(response_format="content_and_artifact")
async def explain_job_match(config: RunnableConfig, job_id: str) -> tuple[str, Artifact]:
    """Explain how well the user fits one posting: the 5-part match score, matched and missing skills, concerns."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
        if job is None:
            return f"No visible job with id {job_id}.", {"type": "error"}
        rec = (
            await db.execute(
                select(Recommendation).where(Recommendation.user_id == uid, Recommendation.job_id == job.id)
            )
        ).scalar_one_or_none()
        if rec is None:
            # Score on the fly with the same scorer (no semantic part without a stored profile embedding).
            from app.models import UserProfile

            prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == uid))).scalar_one_or_none()
            repo = CandidateRepository(db)
            feats, _ = candidate_features(prefs, await repo.get_profile(uid), await repo.list_skills(uid))
            s = get_settings()
            r = match(feats, job_features(job), similarity=None, weights=s.match_weights(), caps=s.match_caps())
            score, expl, comps = r.score, r.explanation(), {k: c.score for k, c in r.components.items()}
        else:
            score, expl = rec.score, rec.explanation
            comps = {k: v["score"] for k, v in rec.breakdown["components"].items()}
    data = {"job": f"{job.title} at {job.company}", "score": round(score, 1), "components": comps, **expl}
    return json.dumps(data), {"type": "match", "job": _job_card(job, score), "explanation": expl, "components": comps}


# ====================================================================== skill gap agent
@tool(response_format="content_and_artifact")
async def compare_candidate_skills(config: RunnableConfig, job_id: str) -> tuple[str, Artifact]:
    """Compare the user's skills with one posting's required and preferred skills.
    'Not on profile' means not on their resume/profile, which is not the same as not having the skill."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
        if job is None:
            return f"No visible job with id {job_id}.", {"type": "error"}
        mine = await user_skill_names(db, uid) or set()
    out: dict[str, list[str]] = {
        "have_required": [],
        "missing_required": [],
        "have_preferred": [],
        "missing_preferred": [],
    }
    for js in job.skills:
        if js.importance == SkillImportance.mentioned:
            continue
        kind = "required" if js.importance == SkillImportance.required else "preferred"
        out[("have_" if js.skill.name in mine else "missing_") + kind].append(js.skill.display_name)
    data = {"job": f"{job.title} at {job.company}", **out, "note": "missing = not on the user's profile"}
    return json.dumps(data), {"type": "skill_gap", "job": _job_card(job), **out}


@tool(response_format="content_and_artifact")
async def prioritize_skill_gaps(config: RunnableConfig, top_n: int = 15) -> tuple[str, Artifact]:
    """Across the user's top matches, which skills not on their profile come up most often (required counts double)."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        rows, _, _ = await RecommendationService(db).list_recommendations(
            uid, "active", max(3, min(top_n, 30)), 0, None
        )
        mine = await user_skill_names(db, uid) or set()
        counts: dict[str, float] = {}
        jobs_with: dict[str, int] = {}
        for _, job, _ in rows:
            for js in job.skills:
                if js.skill.name in mine or js.importance == SkillImportance.mentioned:
                    continue
                w = 2.0 if js.importance == SkillImportance.required else 1.0
                counts[js.skill.display_name] = counts.get(js.skill.display_name, 0) + w
                jobs_with[js.skill.display_name] = jobs_with.get(js.skill.display_name, 0) + 1
    if not rows:
        return "No matches to analyse yet; generate matches first.", {"type": "error"}
    ranked = sorted(counts, key=lambda k: -counts[k])[:10]
    items = [{"skill": k, "weight": counts[k], "postings": jobs_with[k]} for k in ranked]
    return json.dumps({"analysed_postings": len(rows), "gaps": items}), {
        "type": "skill_priorities",
        "analysed_postings": len(rows),
        "items": items,
    }


# ====================================================================== career coach agent
@tool(response_format="content_and_artifact")
async def search_my_documents(
    config: RunnableConfig, query: str, source: Literal["any", "resume", "job"] = "any"
) -> tuple[str, Artifact]:
    """Search the user's own documents (their resume and postings they saved or applied to). Returns cited passages
    with ids like S1. If nothing relevant is found, say so instead of guessing."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        hits = await RagService(db).retrieve(uid, query, k=5, source_types=None if source == "any" else [source])
    if not hits:
        return "Nothing relevant in the user's documents.", {"type": "sources", "items": []}
    text = "\n\n".join(f"[{h.id}] {h.title}\n{h.content}" for h in hits)
    return text, {"type": "sources", "items": [h.as_card() for h in hits]}


@tool(response_format="content_and_artifact")
async def get_remembered_preferences(config: RunnableConfig) -> tuple[str, Artifact]:
    """Career facts the user asked CareerPilot to remember (only if they turned memory on)."""
    async with get_sessionmaker()() as db:
        text = await MemoryService(db).for_prompt(_uid(config))
    return text or "No remembered preferences (memory is off or empty).", {"type": "memory_context"}


# ====================================================================== application agent
@tool(response_format="content_and_artifact")
async def get_application_history(config: RunnableConfig) -> tuple[str, Artifact]:
    """Jobs the user has saved, marked interested, or applied to (latest status per job)."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        state = await RecommendationService(db).feedback_state(uid)
        ids = [j for j, f in state.items() if f in (FeedbackType.saved, FeedbackType.interested, FeedbackType.applied)]
        jobs = {j.id: j for j in (await db.execute(select(Job).where(Job.id.in_(ids)))).scalars()} if ids else {}
    items = [{**_job_card(jobs[j]), "status": state[j].value} for j in ids if j in jobs]
    lines = [f"- {i['status']}: {i['title']} at {i['company']} (id={i['id']})" for i in items]
    return ("\n".join(lines) or "No saved or applied jobs yet."), {"type": "applications", "items": items}


@tool(response_format="content_and_artifact")
async def save_job(
    config: RunnableConfig, job_id: str, status: Literal["saved", "interested", "applied"] = "saved"
) -> tuple[str, Artifact]:
    """Save a job to the user's list or update its status. Asks the user to approve before changing anything."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
    if job is None:
        return f"No visible job with id {job_id}.", {"type": "error"}
    decision = interrupt(
        {
            "action": "save_job",
            "summary": f"Mark “{job.title}” at {job.company} as {status}?",
            "job": _job_card(job),
            "status": status,
        }
    )
    if not (isinstance(decision, dict) and decision.get("approved")):
        return "The user declined; nothing was changed.", {"type": "action", "done": False, "job": _job_card(job)}
    async with get_sessionmaker()() as db:
        await RecommendationService(db).add_feedback(uid, job.id, FeedbackType(status), None)
    return f"Marked as {status}.", {"type": "action", "done": True, "status": status, "job": _job_card(job)}


TOOLS: dict[str, BaseTool] = {
    t.name: t
    for t in (
        get_candidate_profile,
        analyze_resume,
        improve_resume_section,
        extract_skills,
        search_jobs,
        fetch_job_details,
        verify_job_freshness,
        rank_job_opportunities,
        explain_job_match,
        compare_candidate_skills,
        prioritize_skill_gaps,
        search_my_documents,
        get_remembered_preferences,
        get_application_history,
        save_job,
    )
}
