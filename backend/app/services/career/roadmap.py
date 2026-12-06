"""Learning roadmaps built from a skill gap analysis.

Structure (which skills, in what order, how many hours, which official docs) is decided deterministically
from the gap analysis and the curated catalog. The AI, when configured, only rewrites the wording of each
milestone (title, objective, topics, project) and every piece of that text is validated: it must keep the
milestone's skills, stay within length limits, mention no skill outside the roadmap or the user's profile,
and make no promises about jobs or readiness. Any milestone that fails validation keeps the template text.

Users can edit everything afterwards, reorder, add and delete milestones, and mark progress. Progress is
reported as milestones and hours completed, never as a job-readiness percentage.
"""

from __future__ import annotations

import math
import re
import uuid
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.integrations.llm import LLMError, get_llm_client, untrusted_block
from app.models import CandidateProfile, LearningMilestone, LearningProgress, LearningRoadmap
from app.models.enums import MilestoneStatus
from app.services.career import catalog, skill_gap
from app.services.skills.taxonomy import get_taxonomy
from app.utils.logging import get_logger

log = get_logger(__name__)

MAX_SKILLS = 6
MIN_SKILLS = 1
CAPSTONE_SHARE = 0.2
CAPSTONE_MIN_HOURS = 10.0
HEAVY_WEEKLY_HOURS = 25

# Wording a roadmap must never contain: promises about outcomes and readiness scores.
BANNED = re.compile(
    r"guarantee|job[- ]ready|interview[- ]ready|readiness|ready for (?:the|any|a) (?:job|role)|"
    r"land (?:a|the|your) (?:job|role|offer)|get (?:you )?hired|secure (?:a|the) (?:job|role|offer)|"
    r"\b\d{1,3}\s?%|percent",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- LLM wording
class MilestoneText(BaseModel):
    id: int
    title: str = Field(min_length=3, max_length=120)
    objective: str = Field(min_length=10, max_length=400)
    topics: list[str] = Field(min_length=2, max_length=8)
    project: str = Field(min_length=20, max_length=700)


class RoadmapText(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    milestones: list[MilestoneText]


SYSTEM = (
    "You write learning roadmaps for a career platform. The structure is fixed: you only write the wording "
    "for each milestone you are given. Rules:\n"
    "- Keep each milestone about its listed skills. The project must use at least one of them.\n"
    "- Do not mention technologies outside the roadmap's skills or the candidate's listed skills.\n"
    "- Don't claim the candidate has experience they don't list. Refer to their projects only by the names "
    "given.\n"
    "- No promises about jobs, offers, interviews or readiness, and no percentages.\n"
    "- Be concrete: objectives say what they will be able to do; topics are short noun phrases; projects are "
    "specific and buildable in the estimated hours.\n"
    "Return the same milestone ids you were given."
)


def _validate_text(m: MilestoneText, skills: list[str], allowed: set[str]) -> str | None:
    """Why this milestone text is unacceptable, or None if it's fine."""
    blob = " ".join([m.title, m.objective, m.project, *m.topics])
    if BANNED.search(blob):
        return "promises an outcome or uses a percentage"
    if any(len(t) > 120 or not t.strip() for t in m.topics):
        return "topic too long or empty"
    tax = get_taxonomy()
    if skills and not any(x.name in skills for x in tax.find(m.project)):
        names = [catalog.display(s).lower() for s in skills]
        if not any(n in m.project.lower() for n in names):
            return "project doesn't use the milestone's skills"
    foreign = {x.name for x in tax.find(blob)} - allowed
    if foreign:
        return f"mentions skills outside the roadmap: {', '.join(sorted(catalog.display(f) for f in foreign))}"
    return None


async def _ai_wording(
    role_label: str, drafts: list[dict], have: list[str], project_names: list[str]
) -> tuple[str | None, dict[int, MilestoneText], list[str]]:
    client = get_llm_client()
    lines = []
    for i, d in enumerate(drafts):
        sk = ", ".join(catalog.display(s) for s in d["skills"])
        lines.append(
            f"id {i}: skills [{sk}]; status {d.get('gap_status', 'capstone')}; about {d['estimated_hours']:.0f} "
            f"hours; template project: {d['project']}"
        )
    profile = "Skills on the candidate's profile: " + (", ".join(catalog.display(s) for s in have[:40]) or "none")
    profile += ". Their projects: " + (", ".join(project_names[:8]) or "none listed") + "."
    user = (
        f"Target: {role_label}.\nMilestones:\n"
        + "\n".join(lines)
        + "\n\n"
        + untrusted_block("candidate profile", profile, 4000)
    )
    res = await client.complete_json(
        feature="roadmap_wording", system=SYSTEM, user=user, schema=RoadmapText, temperature=0.3
    )
    allowed = {s for d in drafts for s in d["skills"]} | set(have)
    allowed |= {n for n, sd in get_taxonomy().skills.items() if sd.category == "fundamentals"}
    accepted: dict[int, MilestoneText] = {}
    rejected: list[str] = []
    for m in res.data.milestones:
        if not 0 <= m.id < len(drafts) or m.id in accepted:
            continue
        why = _validate_text(m, drafts[m.id]["skills"], allowed)
        if why:
            rejected.append(f"milestone {m.id + 1}: {why}")
        else:
            accepted[m.id] = m
    title = res.data.title if not BANNED.search(res.data.title) else None
    return title, accepted, rejected


# ---------------------------------------------------------------- planning
def _draft(gap: dict) -> dict:
    s = gap["skill"]
    disp = catalog.display(s)
    verb = "Strengthen" if gap["status"] == "needs_improvement" else "Learn"
    return {
        "title": f"{verb} {disp}",
        "objective": f"Be able to use {disp} confidently in a real project and explain your choices.",
        "topics": catalog.topics(s),
        "resources": catalog.resources(s),
        "project": catalog.exercise(s),
        "estimated_hours": catalog.hours(s, gap["status"]),
        "skills": [s],
        "gap_status": gap["status"],
    }


def _capstone(chosen: list[dict], role_label: str) -> dict:
    top = sorted(chosen, key=lambda g: -g["priority"])[:3]
    names = [catalog.display(g["skill"]) for g in top]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    hours = max(CAPSTONE_MIN_HOURS, round(CAPSTONE_SHARE * sum(catalog.hours(g["skill"], g["status"]) for g in chosen)))
    return {
        "title": "Capstone project",
        "objective": f"Show the new skills together in one finished project relevant to {role_label}.",
        "topics": ["Scope and plan", "Build", "Tests", "Deploy or package", "Write-up"],
        "resources": [],
        "project": f"Build one project that uses {joined} together on a problem typical of {role_label} work. "
        "Deploy or package it, and write a README that explains the design and its trade-offs.",
        "estimated_hours": float(hours),
        "skills": [g["skill"] for g in top],
    }


def schedule(
    hours: list[float], start: date, weekly_hours: float | None, deadline: date | None
) -> tuple[list[date | None], dict, list[str]]:
    total = sum(hours)
    info: dict = {"total_hours": total, "start": start.isoformat()}
    warnings: list[str] = []
    rate = weekly_hours
    if not rate and deadline:
        weeks = max((deadline - start).days / 7, 1 / 7)
        rate = total / weeks
        info["hours_per_week_needed"] = round(rate, 1)
        if rate > HEAVY_WEEKLY_HOURS:
            warnings.append(
                f"Finishing by {deadline.isoformat()} needs about {rate:.0f} hours a week. Consider a later "
                "deadline or fewer skills."
            )
    if not rate:
        info["weeks"] = None
        return [None] * len(hours), info, warnings
    info["weeks"] = round(total / rate, 1)
    dates: list[date] = []
    cum = 0.0
    for h in hours:
        cum += h
        dates.append(start + timedelta(days=math.ceil(cum / rate * 7)))
    info["end"] = dates[-1].isoformat() if dates else None
    if weekly_hours and deadline and dates and dates[-1] > deadline:
        warnings.append(
            f"At {weekly_hours:g} hours a week this plan runs to {dates[-1].isoformat()}, past your deadline of "
            f"{deadline.isoformat()}. Add hours, drop a milestone, or move the deadline."
        )
    return list[date | None](dates), info, warnings


async def generate(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    role: str | None = None,
    job_id: uuid.UUID | None = None,
    location: str | None = None,
    deadline: date | None = None,
    weekly_hours: float | None = None,
    max_skills: int = MAX_SKILLS,
    skills: list[str] | None = None,
    use_ai: bool = True,
    today: date | None = None,
) -> LearningRoadmap:
    today = today or date.today()
    if deadline and deadline <= today:
        raise AppError("The deadline must be in the future.", code="bad_deadline")
    analysis = await skill_gap.analyze(db, user_id, role=role, job_id=job_id, location=location)
    if not analysis["profile_available"]:
        raise AppError("Upload a resume first so the roadmap can start from what you already know.", code="no_profile")
    gaps = analysis["gaps"]
    if skills:
        wanted = {get_taxonomy().normalize(s) or s.lower() for s in skills}
        chosen = [g for g in gaps if g["skill"] in wanted]
    else:
        chosen = [g for g in gaps if g["priority_label"] != "low"][:max_skills]
        if len(chosen) < MIN_SKILLS:
            chosen = gaps[:max_skills]
    if not chosen:
        raise AppError(
            "There are no skill gaps to plan for: everything this analysis looks for is already on your profile.",
            code="no_gaps",
        )
    chosen.sort(key=lambda g: (catalog.learning_order(g["skill"]), -g["priority"]))
    basis_in = analysis["basis"]
    role_label = (
        f"{basis_in['job']['title']} at {basis_in['job']['company']}" if basis_in["mode"] == "job" else basis_in["role"]
    )
    drafts = [_draft(g) for g in chosen]
    if len(chosen) > 1:
        drafts.append(_capstone(chosen, role_label))

    generated_by, ai_notes = "template", []
    title = f"Roadmap: {role_label}"
    if use_ai and get_settings().llm_configured:
        profile = (
            await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
        ).scalar_one_or_none()
        ev, _, _ = await skill_gap.candidate_evidence(db, user_id)
        have = [s for s, e in ev.items() if e.status in skill_gap.HAVE_STATUSES]
        projects = [str(p.get("name")) for p in (profile.projects if profile else []) if p.get("name")]
        try:
            ai_title, accepted, rejected = await _ai_wording(role_label, drafts, have, projects)
            for i, m in accepted.items():
                drafts[i].update(
                    title=m.title.strip(),
                    objective=m.objective.strip(),
                    project=m.project.strip(),
                    topics=[t.strip() for t in m.topics],
                )
            if accepted:
                generated_by = "ai" if len(accepted) == len(drafts) else "ai+template"
            if ai_title:
                title = ai_title.strip()
            ai_notes = rejected
        except LLMError as exc:
            log.warning("roadmap.ai_failed", error=type(exc).__name__)
            ai_notes = ["The AI wording step failed, so milestones use the standard template text."]

    dates, sched, warnings = schedule([d["estimated_hours"] for d in drafts], today, weekly_hours, deadline)
    rm = LearningRoadmap(
        user_id=user_id,
        title=title[:300],
        target_role=role_label[:200],
        deadline=deadline,
        weekly_hours=weekly_hours,
        status="active",
        generated_by=generated_by,
        basis={
            "analysis_version": analysis["version"],
            "mode": basis_in["mode"],
            "role": basis_in.get("role"),
            "job": basis_in.get("job"),
            "location": basis_in.get("location"),
            "market": basis_in.get("market"),
            "method": basis_in.get("method"),
            "gaps": [
                {k: g[k] for k in ("skill", "display", "status", "priority", "priority_label", "importance_label")}
                for g in chosen
            ],
            "schedule": sched,
            "warnings": warnings,
            "ai_notes": ai_notes,
            "generated_at": datetime.now(UTC).isoformat(),
            "estimates_note": "Hours are rough planning estimates, not measured learning times.",
        },
    )
    for i, (d, due) in enumerate(zip(drafts, dates, strict=True)):
        rm.milestones.append(
            LearningMilestone(
                position=i,
                title=d["title"][:300],
                objective=d["objective"],
                topics=d["topics"],
                resources=d["resources"],
                project=d["project"],
                estimated_hours=d["estimated_hours"],
                skills=d["skills"],
                target_date=due,
                status=MilestoneStatus.not_started,
            )
        )
    db.add(rm)
    await db.commit()
    return await get(db, user_id, rm.id)


# ---------------------------------------------------------------- reading
async def get(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> LearningRoadmap:
    rm = (
        await db.execute(
            select(LearningRoadmap)
            .where(LearningRoadmap.id == roadmap_id, LearningRoadmap.user_id == user_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if rm is None:
        raise NotFoundError("Roadmap not found.")
    return rm


async def list_for_user(db: AsyncSession, user_id: uuid.UUID) -> list[LearningRoadmap]:
    rows = await db.execute(
        select(LearningRoadmap).where(LearningRoadmap.user_id == user_id).order_by(LearningRoadmap.created_at.desc())
    )
    items = list(rows.scalars().all())
    order = {"active": 0, "completed": 1, "archived": 2}
    return sorted(items, key=lambda r: order.get(r.status, 3))


def progress(rm: LearningRoadmap, today: date | None = None) -> dict:
    today = today or date.today()
    ms = rm.milestones
    done = [m for m in ms if m.status == MilestoneStatus.completed]
    counted = [m for m in ms if m.status != MilestoneStatus.skipped]
    nxt = next((m for m in ms if m.status in (MilestoneStatus.in_progress, MilestoneStatus.not_started)), None)
    overdue = [
        m
        for m in ms
        if m.target_date
        and m.target_date < today
        and m.status in (MilestoneStatus.not_started, MilestoneStatus.in_progress)
    ]
    return {
        "milestones": len(ms),
        "completed": len(done),
        "in_progress": sum(1 for m in ms if m.status == MilestoneStatus.in_progress),
        "skipped": sum(1 for m in ms if m.status == MilestoneStatus.skipped),
        "hours_total": round(sum(m.estimated_hours or 0 for m in counted), 1),
        "hours_completed": round(sum(m.estimated_hours or 0 for m in done), 1),
        "next_milestone_id": str(nxt.id) if nxt else None,
        "overdue": len(overdue),
    }


# ---------------------------------------------------------------- editing
async def _reschedule(rm: LearningRoadmap, today: date | None = None) -> list[str]:
    """Spread the unfinished milestones from today using the roadmap's pace or deadline."""
    today = today or date.today()
    open_ms = [m for m in rm.milestones if m.status in (MilestoneStatus.not_started, MilestoneStatus.in_progress)]
    dates, sched, warnings = schedule([m.estimated_hours or 0 for m in open_ms], today, rm.weekly_hours, rm.deadline)
    for m, d in zip(open_ms, dates, strict=True):
        m.target_date = d
    rm.basis = {**(rm.basis or {}), "schedule": sched, "warnings": warnings}
    return warnings


def _sync_status(rm: LearningRoadmap) -> None:
    if rm.status == "archived" or not rm.milestones:
        return
    finished = all(m.status in (MilestoneStatus.completed, MilestoneStatus.skipped) for m in rm.milestones)
    rm.status = "completed" if finished else "active"


async def update_roadmap(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID, data: dict) -> LearningRoadmap:
    rm = await get(db, user_id, roadmap_id)
    if "title" in data and data["title"]:
        rm.title = data["title"].strip()[:300]
    pace_changed = False
    if "deadline" in data:
        if data["deadline"] and data["deadline"] <= date.today():
            raise AppError("The deadline must be in the future.", code="bad_deadline")
        rm.deadline = data["deadline"]
        pace_changed = True
    if "weekly_hours" in data:
        rm.weekly_hours = data["weekly_hours"]
        pace_changed = True
    if "status" in data and data["status"]:
        rm.status = data["status"]
        if rm.status != "archived":
            _sync_status(rm)
    if pace_changed:
        await _reschedule(rm)
    await db.commit()
    return await get(db, user_id, roadmap_id)


async def delete_roadmap(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> None:
    rm = await get(db, user_id, roadmap_id)
    await db.delete(rm)
    await db.commit()


def _milestone(rm: LearningRoadmap, milestone_id: uuid.UUID) -> LearningMilestone:
    for m in rm.milestones:
        if m.id == milestone_id:
            return m
    raise NotFoundError("Milestone not found.")


CONTENT_FIELDS = ("title", "objective", "topics", "project", "estimated_hours", "target_date", "notes", "resources")


async def update_milestone(
    db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID, milestone_id: uuid.UUID, data: dict
) -> LearningRoadmap:
    rm = await get(db, user_id, roadmap_id)
    m = _milestone(rm, milestone_id)
    for k in CONTENT_FIELDS:
        if k in data:
            v = data[k]
            if k == "title" and not (v or "").strip():
                raise AppError("A milestone needs a title.")
            if k == "topics":
                v = [t.strip() for t in v if t and t.strip()]
            if k == "resources":
                v = [r for r in v if (r.get("title") or "").strip()]
            setattr(m, k, v.strip() if isinstance(v, str) else v)
            m.user_edited = True
    if "status" in data and data["status"] and data["status"] != m.status:
        m.status = MilestoneStatus(data["status"])
        m.completed_at = datetime.now(UTC) if m.status == MilestoneStatus.completed else None
        db.add(LearningProgress(user_id=user_id, milestone_id=m.id, status=m.status, note=data.get("progress_note")))
        _sync_status(rm)
    await db.commit()
    return await get(db, user_id, roadmap_id)


async def add_milestone(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID, data: dict) -> LearningRoadmap:
    rm = await get(db, user_id, roadmap_id)
    skill = data.get("skill")
    canon = (get_taxonomy().normalize(skill) or skill.strip().lower()) if skill else None
    if canon:
        d = _draft({"skill": canon, "status": data.get("gap_status") or "not_mentioned"})
    else:
        d = {
            "title": "",
            "objective": None,
            "topics": [],
            "resources": [],
            "project": None,
            "estimated_hours": None,
            "skills": [],
        }
    for k in ("title", "objective", "topics", "project", "estimated_hours", "target_date", "notes"):
        if data.get(k) not in (None, "", []):
            d[k] = data[k]
    if not (d.get("title") or "").strip():
        raise AppError("A milestone needs a title or a skill.")
    pos = len(rm.milestones)
    after = data.get("after_id")
    if after:
        pos = _milestone(rm, after).position + 1
        for m in rm.milestones:
            if m.position >= pos:
                m.position += 1
        await db.flush()
    m = LearningMilestone(
        roadmap_id=rm.id,
        position=pos,
        title=d["title"].strip()[:300],
        objective=d.get("objective"),
        topics=d.get("topics") or [],
        resources=d.get("resources") or [],
        project=d.get("project"),
        estimated_hours=d.get("estimated_hours"),
        skills=d.get("skills") or [],
        target_date=d.get("target_date"),
        notes=d.get("notes"),
        user_edited=True,
    )
    db.add(m)
    if rm.status == "completed":
        rm.status = "active"
    await db.commit()
    return await get(db, user_id, roadmap_id)


async def delete_milestone(
    db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID, milestone_id: uuid.UUID
) -> LearningRoadmap:
    rm = await get(db, user_id, roadmap_id)
    m = _milestone(rm, milestone_id)
    rm.milestones.remove(m)
    await db.flush()
    for i, x in enumerate(rm.milestones):
        x.position = i
    _sync_status(rm)
    await db.commit()
    return await get(db, user_id, roadmap_id)


async def reorder(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID, ids: list[uuid.UUID]) -> LearningRoadmap:
    rm = await get(db, user_id, roadmap_id)
    have = {m.id for m in rm.milestones}
    if set(ids) != have or len(ids) != len(have):
        raise AppError("Send every milestone id of this roadmap exactly once.", code="bad_order")
    # Two passes so the (roadmap, position) ordering never collides mid-update.
    await db.execute(
        update(LearningMilestone)
        .where(LearningMilestone.roadmap_id == rm.id)
        .values(position=LearningMilestone.position + 10000)
    )
    for i, mid in enumerate(ids):
        await db.execute(update(LearningMilestone).where(LearningMilestone.id == mid).values(position=i))
    await db.commit()
    return await get(db, user_id, roadmap_id)


async def reassess(db: AsyncSession, user_id: uuid.UUID, roadmap_id: uuid.UUID) -> dict:
    """Compare the roadmap with a fresh gap analysis. Suggests changes; changes nothing."""
    rm = await get(db, user_id, roadmap_id)
    b = rm.basis or {}
    job_id = uuid.UUID(b["job"]["id"]) if b.get("mode") == "job" and b.get("job") else None
    try:
        analysis = await skill_gap.analyze(
            db, user_id, role=b.get("role") if not job_id else None, job_id=job_id, location=b.get("location")
        )
    except NotFoundError:
        return {"available": False, "reason": "The job this roadmap was built for is no longer available."}
    planned = {s for m in rm.milestones for s in (m.skills or [])}
    status = {r["skill"]: r for r in analysis["requirements"]}
    now_on_profile = [
        {"skill": s, "display": catalog.display(s), "status": status[s]["status_label"]}
        for s in sorted(planned)
        if s in status and status[s]["status"] in ("strong", "intermediate", "not_assessed")
    ]
    new_gaps = [
        {k: g[k] for k in ("skill", "display", "status", "priority_label", "reasons")}
        for g in analysis["gaps"]
        if g["skill"] not in planned and g["priority_label"] in ("high", "medium")
    ][:6]
    was = {g["skill"] for g in b.get("gaps", [])}
    return {
        "available": True,
        "now_on_profile": now_on_profile,
        "new_gaps": new_gaps,
        "previously_planned": sorted(was),
        "market": analysis["basis"].get("market"),
        "progress": progress(rm),
        "note": "Suggestions only. Nothing in your roadmap changes unless you edit it.",
    }


def serialize(rm: LearningRoadmap) -> dict:
    return {
        "id": str(rm.id),
        "title": rm.title,
        "target_role": rm.target_role,
        "deadline": rm.deadline.isoformat() if rm.deadline else None,
        "weekly_hours": rm.weekly_hours,
        "status": rm.status,
        "generated_by": rm.generated_by,
        "basis": rm.basis or {},
        "created_at": rm.created_at.isoformat() if rm.created_at else None,
        "updated_at": rm.updated_at.isoformat() if rm.updated_at else None,
        "progress": progress(rm),
        "milestones": [
            {
                "id": str(m.id),
                "position": m.position,
                "title": m.title,
                "objective": m.objective,
                "topics": m.topics or [],
                "resources": m.resources or [],
                "project": m.project,
                "estimated_hours": m.estimated_hours,
                "skills": [{"skill": s, "display": catalog.display(s)} for s in (m.skills or [])],
                "target_date": m.target_date.isoformat() if m.target_date else None,
                "notes": m.notes,
                "status": m.status.value,
                "completed_at": m.completed_at.isoformat() if m.completed_at else None,
                "user_edited": m.user_edited,
            }
            for m in rm.milestones
        ],
    }
