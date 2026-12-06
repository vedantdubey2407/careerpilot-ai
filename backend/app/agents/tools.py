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
from app.services.career import market, roadmap, skill_gap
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


@tool(response_format="content_and_artifact")
async def analyze_skill_gaps(
    config: RunnableConfig,
    target_role: str | None = None,
    job_id: str | None = None,
    location: str | None = None,
) -> tuple[str, Artifact]:
    """Skill gap analysis for a target role (default: the user's first target role) or one posting (job_id).
    Ranks gaps by importance using a curated role baseline plus demand across collected postings, and says
    how many postings that is. Statuses: 'not_mentioned' = not on their resume (they may still have it),
    'missing' = they said they don't have it, 'needs_improvement' = their own assessment."""
    uid = _uid(config)
    jid = _parse_uuid(job_id) if job_id else None
    if job_id and jid is None:
        return f"'{job_id}' is not a job id.", {"type": "error"}
    try:
        async with get_sessionmaker()() as db:
            res = await skill_gap.analyze(db, uid, role=target_role, job_id=jid, location=location)
    except AppError as exc:
        return exc.message, {"type": "error"}
    b = res["basis"]
    gaps = [
        {
            "rank": g["rank"],
            "skill": g["display"],
            "status": g["status_label"],
            "priority": g["priority_label"],
            "why": g["reasons"][:2],
            "hours": g["estimated_hours"],
        }
        for g in res["gaps"][:8]
    ]
    target = f"{b['job']['title']} at {b['job']['company']}" if b["mode"] == "job" else b["role"]
    data = {
        "target": target,
        "market_sample": (b.get("market") or {}).get("sample_size"),
        "caveat": (b.get("market") or {}).get("caveat"),
        "summary": res["summary"],
        "top_gaps": gaps,
        "on_profile": [s["display"] for s in res["strengths"][:12]],
        "note": res["note"],
    }
    if not res["profile_available"]:
        data["note"] = "No resume yet, so we can list what the role needs but not compare."
    return json.dumps(data), {
        "type": "skill_gaps",
        "target": target,
        "mode": b["mode"],
        "market": b.get("market"),
        "summary": res["summary"],
        "gaps": gaps,
        "strengths": data["on_profile"],
        "href": "/skills" + (f"?job={jid}" if jid else f"?role={target}" if target else ""),
    }


@tool(response_format="content_and_artifact")
async def get_market_insights(
    config: RunnableConfig, role: str | None = None, location: str | None = None
) -> tuple[str, Artifact]:
    """Most requested skills, common skill combinations, locations and remote share across the job postings
    collected here, filtered by role and/or location. Always quote the sample size; it is not the whole market."""
    _uid(config)
    async with get_sessionmaker()() as db:
        m = await market.insights(db, role, location)
    data = {
        "role": m["role"],
        "location": m["location"],
        "sample_size": m["sample_size"],
        "enough_data": m["sufficient"],
        "caveat": m["caveat"],
        "top_skills": [
            {"skill": s["display"], "postings": s["postings"], "share": s["share"]} for s in m["skills"][:12]
        ],
        "combinations": m["combinations"][:5],
        "locations": m["locations"][:5],
        "work_modes": m["work_modes"],
        "trends": m["trends"] if m["trends"]["available"] else {"available": False, "reason": m["trends"]["reason"]},
    }
    return json.dumps(data), {"type": "market", **data}


def _roadmap_card(rm_dict: dict) -> Artifact:
    return {
        "type": "roadmap",
        "id": rm_dict["id"],
        "title": rm_dict["title"],
        "target_role": rm_dict["target_role"],
        "progress": rm_dict["progress"],
        "milestones": [
            {"title": m["title"], "status": m["status"], "hours": m["estimated_hours"], "due": m["target_date"]}
            for m in rm_dict["milestones"]
        ],
        "warnings": rm_dict["basis"].get("warnings", []),
        "href": f"/roadmap?id={rm_dict['id']}",
    }


@tool(response_format="content_and_artifact")
async def generate_learning_roadmap(
    config: RunnableConfig,
    target_role: str | None = None,
    job_id: str | None = None,
    weekly_hours: float | None = None,
    deadline: str | None = None,
) -> tuple[str, Artifact]:
    """Create a learning roadmap from the user's top skill gaps for a role or one posting: ordered
    milestones with topics, a practice project, official docs and rough hour estimates. weekly_hours and
    deadline (YYYY-MM-DD) set the schedule. Only call this when the user asks for a plan or roadmap."""
    from datetime import date as _date

    uid = _uid(config)
    jid = _parse_uuid(job_id) if job_id else None
    try:
        due = _date.fromisoformat(deadline) if deadline else None
    except ValueError:
        return f"'{deadline}' is not a date (use YYYY-MM-DD).", {"type": "error"}
    try:
        async with get_sessionmaker()() as db:
            rm = await roadmap.generate(
                db,
                uid,
                role=target_role,
                job_id=jid,
                deadline=due,
                weekly_hours=weekly_hours if weekly_hours and 0 < weekly_hours <= 80 else None,
                use_ai=False,  # the assistant's own answer is the AI step; keep this fast and deterministic
            )
            out = roadmap.serialize(rm)
    except AppError as exc:
        return exc.message, {"type": "error"}
    card = _roadmap_card(out)
    data = {
        "created": True,
        "title": out["title"],
        "milestones": [
            {
                "title": m["title"],
                "skills": [s["display"] for s in m["skills"]],
                "hours": m["estimated_hours"],
                "due": m["target_date"],
            }
            for m in out["milestones"]
        ],
        "total_hours": out["progress"]["hours_total"],
        "warnings": card["warnings"],
        "note": "Saved to the Roadmap page, where the user can edit, reorder and tick off milestones. "
        "Hours are rough estimates.",
    }
    return json.dumps(data), card


@tool(response_format="content_and_artifact")
async def get_my_roadmap(config: RunnableConfig) -> tuple[str, Artifact]:
    """The user's current learning roadmap and progress (milestones completed, hours, what's next, overdue)."""
    uid = _uid(config)
    async with get_sessionmaker()() as db:
        items = await roadmap.list_for_user(db, uid)
        if not items:
            return "The user has no roadmap yet.", {"type": "error"}
        out = roadmap.serialize(items[0])
    card = _roadmap_card(out)
    data = {
        "title": out["title"],
        "status": out["status"],
        "progress": out["progress"],
        "milestones": card["milestones"],
        "deadline": out["deadline"],
    }
    return json.dumps(data), card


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
    """The user's application tracker: every job they saved, applied to or are interviewing for, with status,
    dates and follow-up reminders."""
    from app.services import applications as apps_svc

    uid = _uid(config)
    async with get_sessionmaker()() as db:
        rows = await apps_svc.list_for_user(db, uid)
        ids = [a.job_id for a in rows if a.job_id]
        jobs = {j.id: j for j in (await db.execute(select(Job).where(Job.id.in_(ids)))).scalars()} if ids else {}
    items = []
    for a in rows:
        card = (
            _job_card(jobs[a.job_id])
            if a.job_id in jobs
            else {
                "id": None,
                "title": a.role,
                "company": a.company,
                "location": None,
                "is_demo": False,
                "match_score": None,
            }
        )
        items.append(
            {
                **card,
                "status": a.status.value,
                "application_id": str(a.id),
                "followup_at": a.followup_at.isoformat() if a.followup_at else None,
                "interview_at": a.interview_at.isoformat() if a.interview_at else None,
            }
        )
    lines = [
        f"- {i['status']}: {i['title']} at {i['company']} (application_id={i['application_id']}"
        + (f", job id={i['id']}" if i["id"] else "")
        + (f", follow up {i['followup_at'][:10]}" if i["followup_at"] else "")
        + (f", interview {i['interview_at'][:10]}" if i["interview_at"] else "")
        + ")"
        for i in items
    ]
    return ("\n".join(lines) or "The tracker is empty."), {"type": "applications", "items": items}


TrackStatus = Literal["saved", "interested", "applied", "assessment", "interview", "offer", "rejected", "withdrawn"]


@tool(response_format="content_and_artifact")
async def save_job(config: RunnableConfig, job_id: str, status: TrackStatus = "saved") -> tuple[str, Artifact]:
    """Add a collected job to the user's tracker or change its status. Asks the user to approve first.
    Never applies to the job on the user's behalf."""
    from app.services import applications as apps_svc

    uid = _uid(config)
    async with get_sessionmaker()() as db:
        job = await _visible_job(db, job_id)
    if job is None:
        return f"No visible job with id {job_id}.", {"type": "error"}
    decision = interrupt(
        {
            "action": "save_job",
            "summary": f"Mark “{job.title}” at {job.company} as {status} in your tracker?",
            "job": _job_card(job),
            "status": status,
        }
    )
    if not (isinstance(decision, dict) and decision.get("approved")):
        return "The user declined; nothing was changed.", {"type": "action", "done": False, "job": _job_card(job)}
    async with get_sessionmaker()() as db:
        if status in ("saved", "interested", "applied"):
            await RecommendationService(db).add_feedback(uid, job.id, FeedbackType(status), None)
            app = await apps_svc.for_job(db, uid, job.id)
            if app is not None and app.status.value != status:
                await apps_svc.update(db, uid, app.id, {"status": status})
        else:
            app = await apps_svc.for_job(db, uid, job.id)
            if app is None:
                await apps_svc.create(db, uid, {"job_id": job.id, "status": status})
            else:
                await apps_svc.update(db, uid, app.id, {"status": status})
    return f"Marked as {status} in the tracker.", {
        "type": "action",
        "done": True,
        "status": status,
        "job": _job_card(job),
    }


# ====================================================================== interview agent
@tool(response_format="content_and_artifact")
async def generate_mock_interview(
    config: RunnableConfig, target_role: str | None = None, job_id: str | None = None, count: int = 6
) -> tuple[str, Artifact]:
    """Create a mock interview session (HR, behavioural, resume, project, technical and posting questions,
    grounded in the user's resume) that the user answers one question at a time on the Mock interviews page,
    where each answer is scored against a rubric. Call when the user wants to practise."""
    from app.services.interviews import service as iv

    uid = _uid(config)
    jid = _parse_uuid(job_id) if job_id else None
    try:
        async with get_sessionmaker()() as db:
            sess = iv.serialize(
                await iv.start(db, uid, role=target_role, job_id=jid, count=max(1, min(count, 10)), use_ai=False)
            )
    except AppError as exc:
        return exc.message, {"type": "error"}
    qs = [{"category": q["category_label"], "question": q["question"]} for q in sess["questions"]]
    return json.dumps({"created": True, "target": sess["target"], "questions": qs}), {
        "type": "interview",
        "id": sess["id"],
        "target": sess["target"],
        "questions": qs,
        "href": f"/interviews?id={sess['id']}",
    }


@tool(response_format="content_and_artifact")
async def get_interview_history(config: RunnableConfig) -> tuple[str, Artifact]:
    """The user's past mock interviews with per-criterion averages (1-5) and change since the previous one."""
    from app.services.interviews import service as iv

    uid = _uid(config)
    async with get_sessionmaker()() as db:
        rows = [iv.serialize(x, full=False) for x in await iv.history(db, uid)]
    items = [
        {
            "target": r["target"],
            "date": (r["created_at"] or "")[:10],
            "status": r["status"],
            "answered": r["progress"]["answered"],
            "result": r["result"],
        }
        for r in rows[:10]
    ]
    return (json.dumps(items) if items else "No mock interviews yet."), {"type": "interview_history", "items": items}


# ====================================================================== documents
@tool(response_format="content_and_artifact")
async def draft_document(
    config: RunnableConfig,
    kind: Literal[
        "cover_letter",
        "recruiter_outreach",
        "followup",
        "interview_introduction",
        "professional_summary",
        "linkedin_summary",
        "project_description",
    ],
    job_id: str | None = None,
    application_id: str | None = None,
    project: str | None = None,
) -> tuple[str, Artifact]:
    """Draft a career document from the user's resume (and the posting or tracker entry it's for), checked
    for invented facts. Saved on the Documents page for the user to edit and export. Follow-ups need an
    application_id from get_application_history; project descriptions need a project name from the resume."""
    from app.services import documents as docs

    uid = _uid(config)
    data = {
        "kind": kind,
        "job_id": _parse_uuid(job_id) if job_id else None,
        "application_id": _parse_uuid(application_id) if application_id else None,
        "project": project,
    }
    try:
        async with get_sessionmaker()() as db:
            d = docs.serialize(await docs.generate(db, uid, data))
    except AppError as exc:
        return exc.message, {"type": "error"}
    card = {
        "type": "document",
        "id": d["id"],
        "title": d["title"],
        "kind_label": d["kind_label"],
        "excerpt": d["content"][:400],
        "needs_review": d["needs_review"],
        "warnings": d["checks"].get("warnings", []),
        "href": f"/documents?id={d['id']}",
    }
    note = "Saved to Documents for the user to review and edit."
    if d["needs_review"]:
        note += " It failed some fact checks: " + " ".join(d["checks"]["errors"])
    return json.dumps({"title": d["title"], "content": d["content"], "note": note}), card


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
        analyze_skill_gaps,
        get_market_insights,
        generate_learning_roadmap,
        get_my_roadmap,
        search_my_documents,
        get_remembered_preferences,
        get_application_history,
        save_job,
        generate_mock_interview,
        get_interview_history,
        draft_document,
    )
}
