"""Turn Job rows into API cards, including the user's skill overlap."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.jobs import ATTRIBUTION
from app.models import CandidateSkill, Job, Skill
from app.models.enums import SkillImportance
from app.schemas.jobs import JobCard, JobDetail, Salary, SkillOverlap

TERMS = {
    "remotive": "Jobs from Remotive (remote roles, shown 24h after posting). Each links to its Remotive page.",
    "arbeitnow": "Jobs from Arbeitnow's free API (Europe and remote, from employers' applicant tracking systems).",
    "greenhouse": "Public Greenhouse job boards of the companies you configure.",
    "lever": "Public Lever job boards of the companies you configure.",
    "adzuna": "Adzuna job search (needs an API key). Results include a description snippet, not the full posting.",
    "demo": "Invented sample postings for demos and tests. Not real jobs.",
}


async def user_skill_names(db: AsyncSession, user_id: uuid.UUID | None) -> set[str] | None:
    if user_id is None:
        return None
    rows = await db.execute(
        select(Skill.name)
        .join(CandidateSkill, CandidateSkill.skill_id == Skill.id)
        .where(CandidateSkill.user_id == user_id)
    )
    names = set(rows.scalars().all())
    return names or None


def to_card(job: Job, mine: set[str] | None) -> JobCard:
    by: dict[SkillImportance, list[tuple[str, str]]] = {i: [] for i in SkillImportance}
    for js in job.skills:
        by[js.importance].append((js.skill.name, js.skill.display_name))
    for v in by.values():
        v.sort(key=lambda x: x[1].lower())
    overlap = None
    if mine is not None:
        req, pref = by[SkillImportance.required], by[SkillImportance.preferred]
        overlap = SkillOverlap(
            required_matched=[d for n, d in req if n in mine],
            required_not_in_profile=[d for n, d in req if n not in mine],
            preferred_matched=[d for n, d in pref if n in mine],
            preferred_not_in_profile=[d for n, d in pref if n not in mine],
        )
    salary = (
        Salary(
            min=job.salary_min,
            max=job.salary_max,
            currency=job.salary_currency,
            period=job.salary_period,
            is_estimated=job.salary_is_estimated,
        )
        if job.salary_min is not None or job.salary_max is not None
        else None
    )
    return JobCard(
        id=job.id,
        title=job.title,
        company=job.company,
        location=job.location,
        country=job.country,
        work_mode=job.work_mode,
        employment_type=job.employment_type,
        experience_level=job.experience_level,
        min_years=job.min_years,
        max_years=job.max_years,
        salary=salary,
        posted_at=job.posted_at,
        retrieved_at=job.retrieved_at,
        source=job.source,
        attribution=ATTRIBUTION.get(job.source, job.source),
        url=job.url,
        is_demo=job.is_demo,
        description_is_snippet=bool((job.raw or {}).get("description_is_snippet")),
        required_skills=[d for _, d in by[SkillImportance.required]],
        preferred_skills=[d for _, d in by[SkillImportance.preferred]],
        mentioned_skills=[d for _, d in by[SkillImportance.mentioned]],
        overlap=overlap,
    )


def to_detail(job: Job, mine: set[str] | None, similar: list[tuple[Job, float]]) -> JobDetail:
    card = to_card(job, mine)
    return JobDetail(
        **card.model_dump(),
        description=job.description,
        category=job.category,
        expires_at=job.expires_at,
        is_active=job.is_active,
        similar=[(to_card(j, None), round(sim, 4)) for j, sim in similar],
    )
