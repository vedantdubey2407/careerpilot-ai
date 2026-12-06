"""Skill gap analysis for a target role or a single job posting.

Requirements come from two places, both shown to the user:
  - the curated baseline for known roles (core / common skills), and
  - demand measured across the matching postings collected here (when there are enough of them).
For one posting, requirements are the posting's own required / preferred / mentioned skills.

Each requirement is compared with the user's evidence and given a status:
  strong, intermediate, needs_improvement  - the user's own assessment
  not_assessed                             - on the profile (resume or added by the user), level unknown
  missing                                  - the user said they don't have it
  not_mentioned                            - not on the resume or profile; we can't tell whether they have it
Gaps are missing / not_mentioned / needs_improvement, ranked by importance. No readiness percentage is given.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import CandidateProfile, CandidateSkill, Job, UserProfile
from app.models.enums import SkillImportance, SkillLevel
from app.services.career import catalog, market
from app.services.matching.features import demonstrated_skills
from app.services.skills.taxonomy import get_taxonomy

VERSION = "skillgap-v1"
BASELINE_WEIGHT = {"core": 1.0, "common": 0.6}
JOB_WEIGHT = {SkillImportance.required: 1.0, SkillImportance.preferred: 0.6, SkillImportance.mentioned: 0.3}
GAP_FACTOR = {"missing": 1.0, "not_mentioned": 1.0, "needs_improvement": 0.6}
MARKET_MIN_SHARE = 0.10  # market-only skills enter the requirement list above this share
MARKET_MAX_EXTRA = 12
HAVE_STATUSES = ("strong", "intermediate", "not_assessed")
GAP_STATUSES = tuple(GAP_FACTOR)

STATUS_LABEL = {
    "strong": "Strong",
    "intermediate": "Intermediate",
    "needs_improvement": "Needs improvement",
    "not_assessed": "On your profile, level not assessed",
    "missing": "You said you don't have this yet",
    "not_mentioned": "Not mentioned on your resume",
}


@dataclass
class Evidence:
    status: str
    basis: str


def importance_label(v: float) -> str:
    return "high" if v >= 0.7 else "medium" if v >= 0.4 else "low"


def priority_label(v: float) -> str:
    return "high" if v >= 0.65 else "medium" if v >= 0.35 else "low"


async def candidate_evidence(
    db: AsyncSession, user_id: uuid.UUID
) -> tuple[dict[str, Evidence], bool, UserProfile | None]:
    """Per canonical skill: status and why. Returns (evidence, has_profile_data, preferences)."""
    prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalar_one_or_none()
    profile = (
        await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
    ).scalar_one_or_none()
    skills = (await db.execute(select(CandidateSkill).where(CandidateSkill.user_id == user_id))).scalars().unique()
    shown = demonstrated_skills(profile)
    out: dict[str, Evidence] = {}
    for cs in skills:
        name = cs.skill.name
        if cs.level in (SkillLevel.strong, SkillLevel.intermediate, SkillLevel.needs_improvement):
            out[name] = Evidence(cs.level.value, "Your own assessment")
        elif cs.level == SkillLevel.missing:
            out[name] = Evidence("missing", "You said you don't have this yet")
        elif name in shown or any((e or {}).get("section") in ("projects", "experience") for e in cs.evidence or []):
            out[name] = Evidence("not_assessed", "Used in a project or role on your resume")
        elif cs.source == "user":
            out[name] = Evidence("not_assessed", "Added by you")
        else:
            out[name] = Evidence("not_assessed", "Listed in your resume's skills")
    for name in (prefs.lacking_skills if prefs else []) or []:
        if name not in out or out[name].status == "not_assessed" and out[name].basis != "Added by you":
            out[name] = Evidence("missing", "You said you don't have this yet")
    has_data = profile is not None or bool(out)
    return out, has_data, prefs


def _requirement(name: str, importance: float, reasons: list[str], **extra) -> dict:
    return {
        "skill": name,
        "display": catalog.display(name),
        "category": catalog.category(name),
        "importance": round(importance, 3),
        "importance_label": importance_label(importance),
        "reasons": reasons,
        **extra,
    }


async def role_requirements(db: AsyncSession, role: str, location: str | None) -> tuple[list[dict], dict]:
    mk = await market.insights(db, role, location)
    rf = market.role_filter(role)
    prof = rf.profile
    reqs: dict[str, dict] = {}
    # market.insights caps at TOP_SKILLS; baseline skills outside that list still need their counts.
    if mk["sample_size"]:
        postings = [
            p
            for p in await market.load_postings(db)
            if p.active and rf.match(p.title) and market.location_filter(location)(p)
        ]
        any_c, req_c, _ = market.skill_counts(postings)
    else:
        any_c, req_c = Counter(), Counter()
    n = mk["sample_size"]
    use_market = mk["sufficient"]
    max_share = max((s["share"] for s in mk["skills"]), default=0.0) or 1.0

    def demand(name: str) -> tuple[float, list[str], dict]:
        cnt = any_c.get(name, 0)
        share = cnt / n if n else 0.0
        info = {"postings": cnt, "share": round(share, 3), "required_postings": req_c.get(name, 0)}
        reasons = []
        if n and (cnt or use_market):  # with too few postings, a zero count says nothing
            r = f"In {cnt} of {n} matching postings ({round(100 * share)}%)"
            if req_c.get(name):
                r += f"; {req_c[name]} list it as required"
            reasons.append(r + ".")
        return (share / max_share if use_market else 0.0), reasons, info

    baseline: dict[str, str] = {}
    role_name = prof.name if prof else rf.label
    if prof:
        baseline.update({s: "core" for s in prof.core})
        baseline.update({s: "common" for s in prof.common if s not in baseline})
    for name, tier in baseline.items():
        d, reasons, info = demand(name)
        base = BASELINE_WEIGHT[tier]
        imp = 0.5 * base + 0.5 * d if use_market else base
        why = [f"{'Core' if tier == 'core' else 'Common'} skill for {role_name} in our curated baseline."] + reasons
        reqs[name] = _requirement(name, imp, why, baseline=tier, **info)
    if use_market:
        extra = [s for s in mk["skills"] if s["skill"] not in reqs and s["share"] >= MARKET_MIN_SHARE][
            :MARKET_MAX_EXTRA
        ]
        for s in extra:
            d, reasons, info = demand(s["skill"])
            # Demand alone sets importance for skills outside the baseline, so a skill most postings ask for
            # isn't held below a rarely requested baseline one.
            reqs[s["skill"]] = _requirement(s["skill"], d, reasons, baseline=None, **info)
    elif not prof:
        # Unknown role and too few postings: report what little there is, at low importance.
        for s in mk["skills"][:10]:
            d, reasons, info = demand(s["skill"])
            reqs[s["skill"]] = _requirement(s["skill"], 0.3 * s["share"] / max_share, reasons, baseline=None, **info)
    basis = {
        "mode": "role",
        "role": rf.label,
        "role_known": prof is not None,
        "location": mk["location"],
        "market": {
            "sample_size": n,
            "sufficient": use_market,
            "min_sample": market.MIN_SAMPLE,
            "window": mk["window"],
            "sources": mk["sources"],
            "caveat": mk["caveat"],
        },
        "method": (
            "Importance blends our curated baseline for the role with how often matching postings ask for each skill."
            if prof and use_market
            else "Importance comes from our curated baseline for the role; there are too few matching postings to "
            "weigh market demand."
            if prof
            else "Importance comes from how often matching postings ask for each skill."
        ),
    }
    return sorted(reqs.values(), key=lambda r: -r["importance"]), basis


async def job_requirements(db: AsyncSession, job_id: uuid.UUID) -> tuple[list[dict], dict, Job]:
    job = await db.get(Job, job_id)
    s_vis = market._visible_all()
    if job is None or not (await db.execute(select(Job.id).where(Job.id == job_id, s_vis))).first():
        raise NotFoundError("Job not found.")
    reqs = []
    for js in job.skills:
        imp = JOB_WEIGHT[js.importance]
        why = {
            SkillImportance.required: "Listed as required in this posting.",
            SkillImportance.preferred: "Listed as preferred or nice to have in this posting.",
            SkillImportance.mentioned: "Mentioned in this posting.",
        }[js.importance]
        reqs.append(_requirement(js.skill.name, imp, [why], job_importance=js.importance.value))
    basis = {
        "mode": "job",
        "job": {"id": str(job.id), "title": job.title, "company": job.company, "url": job.url},
        "method": "Requirements are the skills this posting names, weighted required > preferred > mentioned.",
    }
    if not reqs:
        basis["note"] = "This posting doesn't name any of the skills we track, so there's nothing to compare."
    return sorted(reqs, key=lambda r: -r["importance"]), basis, job


async def analyze(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    role: str | None = None,
    job_id: uuid.UUID | None = None,
    location: str | None = None,
) -> dict:
    evidence, has_data, prefs = await candidate_evidence(db, user_id)
    if job_id is not None:
        reqs, basis, _ = await job_requirements(db, job_id)
    else:
        role = (role or "").strip() or (prefs.target_roles[0] if prefs and prefs.target_roles else "")
        if not role:
            raise AppError(
                "Choose a target role (or add one in Settings) to analyse skill gaps.", code="no_target_role"
            )
        reqs, basis = await role_requirements(db, role, location)
    strengths, gaps, items = [], [], []
    for r in reqs:
        ev = evidence.get(r["skill"])
        if not has_data:
            status, why = "not_assessed", "Upload a resume so we can compare your skills."
        elif ev is None:
            status, why = "not_mentioned", "Not on your resume or profile. That doesn't mean you lack it."
        else:
            status, why = ev.status, ev.basis
        item = {**r, "status": status, "status_label": STATUS_LABEL[status], "evidence": why}
        if has_data and status in GAP_STATUSES:
            p = r["importance"] * GAP_FACTOR[status]
            item.update(
                priority=round(p, 3),
                priority_label=priority_label(p),
                exercise=catalog.exercise(r["skill"]),
                estimated_hours=catalog.hours(r["skill"], status),
            )
            gaps.append(item)
        elif status in HAVE_STATUSES or status == "needs_improvement":
            strengths.append(item)
        items.append(item)
    gaps.sort(key=lambda g: (-g["priority"], catalog.learning_order(g["skill"])))
    for i, g in enumerate(gaps, 1):
        g["rank"] = i
    high = [r for r in items if r["importance_label"] == "high"]
    summary = {
        "requirements": len(items),
        "on_profile": sum(1 for r in items if r["status"] in HAVE_STATUSES or r["status"] == "needs_improvement"),
        "high_importance": len(high),
        "high_importance_on_profile": sum(1 for r in high if r["status"] in HAVE_STATUSES),
        "gaps": len(gaps),
        "not_mentioned": sum(1 for r in items if r["status"] == "not_mentioned"),
        "missing": sum(1 for r in items if r["status"] == "missing"),
    }
    return {
        "version": VERSION,
        "profile_available": has_data,
        "basis": basis,
        "summary": summary,
        "gaps": gaps,
        "strengths": strengths,
        "requirements": items,
        "note": (
            '"Not mentioned" means the skill isn\'t on your resume or profile; you may still have it. Mark it '
            "as one you have, or one you don't, to make this analysis more accurate."
        ),
    }


async def set_skill_status(db: AsyncSession, user_id: uuid.UUID, raw: str, status: str) -> dict:
    """User self-assessment for one skill: have (optionally with a level), lack, or clear."""
    from app.repositories.resume_repository import CandidateRepository

    tax = get_taxonomy()
    canon = tax.normalize(raw) or raw.strip().lower()[:120]
    if not canon:
        raise AppError("Name a skill.")
    prefs = (await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))).scalar_one_or_none()
    if prefs is None:
        prefs = UserProfile(user_id=user_id)
        db.add(prefs)
        await db.flush()
    lacking = [s for s in (prefs.lacking_skills or []) if s != canon]
    repo = CandidateRepository(db)
    existing = {cs.skill.name: cs for cs in await repo.list_skills(user_id)}
    cs = existing.get(canon)

    marker = "self_assessment"

    def undo_self_assessment() -> None:
        """Undo only what this menu did: a skill it added is removed; a skill that already existed gets its
        previous source back and loses the level. Skills from the resume or the profile editor stay."""
        if cs is None:
            return
        mine = [e for e in cs.evidence or [] if (e or {}).get("section") == marker]
        if not mine:
            return
        rest = [e for e in cs.evidence or [] if (e or {}).get("section") != marker]
        if not rest:
            pending.append(cs)
            return
        cs.evidence = rest
        cs.source = mine[0].get("previous_source") or cs.source
        cs.level = SkillLevel.not_assessed

    pending: list[CandidateSkill] = []
    if status == "lack":
        lacking.append(canon)
        undo_self_assessment()
    elif status == "clear":
        undo_self_assessment()
    else:
        level = {
            "have": SkillLevel.not_assessed,
            "strong": SkillLevel.strong,
            "intermediate": SkillLevel.intermediate,
            "needs_improvement": SkillLevel.needs_improvement,
        }.get(status)
        if level is None:
            raise AppError("Unknown status.")
        if cs is None:
            ids = await repo.ensure_skills([(canon, tax.display(canon), tax.category(canon) or "other")])
            db.add(
                CandidateSkill(
                    user_id=user_id,
                    skill_id=ids[canon],
                    level=level,
                    evidence=[{"section": marker}],
                    source="user",
                    confidence=1.0,
                )
            )
        else:
            # The user's own level makes the skill theirs, so a resume re-parse won't drop it; clearing
            # restores the previous source.
            if not any((e or {}).get("section") == marker for e in cs.evidence or []):
                cs.evidence = [*(cs.evidence or []), {"section": marker, "previous_source": cs.source}]
            cs.level = level
            cs.source = "user"
    for x in pending:
        await db.delete(x)
    prefs.lacking_skills = lacking
    await db.commit()
    return {"skill": canon, "display": tax.display(canon), "status": status}
