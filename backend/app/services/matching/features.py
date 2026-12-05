"""Build scorer inputs from database rows."""

from __future__ import annotations

from datetime import date

from app.models import CandidateProfile, CandidateSkill, Job, UserProfile
from app.models.enums import ExperienceLevel
from app.services.jobs.normalize import detect_country
from app.services.matching.experience import ExperienceSummary, summarize_experience
from app.services.matching.scorer import CandidateFeatures, CandidateSkillIn, JobFeatures, JobSkillIn
from app.services.skills.taxonomy import get_taxonomy


def demonstrated_skills(profile: CandidateProfile | None) -> set[str]:
    """Canonical skills that appear in the candidate's projects or roles (not just a skills list)."""
    if profile is None:
        return set()
    tax = get_taxonomy()
    out: set[str] = set()
    for p in profile.projects or []:
        for t in p.get("technologies") or []:
            if canon := tax.normalize(str(t)):
                out.add(canon)
        blob = " ".join([str(p.get("description") or ""), *map(str, p.get("bullets") or [])])
        out.update(m.name for m in tax.find(blob))
    for e in profile.experience or []:
        blob = " ".join([str(e.get("title") or ""), *map(str, e.get("bullets") or [])])
        out.update(m.name for m in tax.find(blob))
    return out


def candidate_features(
    prefs: UserProfile | None,
    profile: CandidateProfile | None,
    skills: list[CandidateSkill],
    today: date | None = None,
    remembered: dict[str, list[str]] | None = None,
) -> tuple[CandidateFeatures, ExperienceSummary | None]:
    """`remembered`: job preferences from long-term memory (consented); merged with profile preferences."""
    rem = remembered or {}

    def merged(base: list[str], key: str) -> list[str]:
        out = list(base)
        for v in rem.get(key, []):
            if v.lower() not in {o.lower() for o in out}:
                out.append(v)
        return out

    today = today or date.today()
    exp = summarize_experience(profile.experience, today) if profile else None
    years = exp.effective_years if exp and exp.dated_roles else (0.0 if profile and not profile.experience else None)
    grad_years = [int(g) for e in (profile.education if profile else []) if (g := e.get("graduation_year"))]
    is_student = bool(grad_years) and max(grad_years) >= today.year
    degrees = [str(e.get("degree") or "").lower() for e in (profile.education if profile else []) if e.get("degree")]
    shown = demonstrated_skills(profile)
    location = (prefs.location if prefs and prefs.location else None) or (profile.location if profile else None)
    feats = CandidateFeatures(
        skills={
            cs.skill.name: CandidateSkillIn(
                name=cs.skill.name,
                display=cs.skill.display_name,
                level=cs.level,
                demonstrated=cs.skill.name in shown
                or any((e or {}).get("section") in ("projects", "experience") for e in cs.evidence or []),
                source=cs.source,
            )
            for cs in skills
        },
        effective_years=years,
        internship_months=exp.internship_months if exp else 0,
        job_months=exp.job_months if exp else 0,
        project_count=len(profile.projects) if profile else 0,
        declared_level=prefs.experience_level if prefs else ExperienceLevel.unknown,
        is_student=is_student,
        degrees=degrees,
        location=location,
        country=detect_country(location) if location else None,
        preferred_locations=merged(list(prefs.preferred_locations) if prefs else [], "preferred_locations"),
        work_modes=merged(list(prefs.work_modes) if prefs else [], "work_modes"),
        employment_types=merged(list(prefs.employment_types) if prefs else [], "employment_types"),
        target_roles=merged(list(prefs.target_roles) if prefs else [], "target_roles"),
    )
    return feats, exp


def job_features(job: Job) -> JobFeatures:
    return JobFeatures(
        title=job.title,
        company=job.company,
        location=job.location,
        country=job.country,
        work_mode=job.work_mode,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        min_years=job.min_years,
        max_years=job.max_years,
        skills=[JobSkillIn(js.skill.name, js.skill.display_name, js.importance) for js in job.skills],
        description=job.description,
    )


def candidate_embedding_text(
    prefs: UserProfile | None, profile: CandidateProfile | None, skills: list[CandidateSkill]
) -> str:
    """What gets embedded for the candidate: goals first, then evidence. Contact details are excluded."""
    parts: list[str] = []
    if prefs and prefs.target_roles:
        parts.append("Target roles: " + ", ".join(prefs.target_roles) + ".")
    if prefs and prefs.headline:
        parts.append(prefs.headline + ".")
    if profile and profile.summary:
        parts.append(profile.summary[:600])
    if skills:
        parts.append("Skills: " + ", ".join(sorted(cs.skill.display_name for cs in skills)) + ".")
    for e in (profile.experience if profile else [])[:6]:
        t = " at ".join(x for x in (e.get("title"), e.get("company")) if x)
        if t:
            parts.append(t + ".")
    for p in (profile.projects if profile else [])[:6]:
        name = p.get("name") or "Project"
        tech = ", ".join(p.get("technologies") or [])
        parts.append(f"{name}" + (f" ({tech})" if tech else "") + ".")
    return " ".join(parts)[:2000]
