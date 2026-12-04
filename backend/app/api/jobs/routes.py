from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError
from app.integrations.jobs import ATTRIBUTION, all_providers, enabled_providers
from app.middleware.rate_limit import rate_limiter
from app.models import IngestionRun, Job
from app.models.enums import EmploymentType, ExperienceLevel, WorkMode
from app.schemas.common import Page
from app.schemas.jobs import (
    IngestionRunOut,
    IngestRequest,
    JobCard,
    JobDetail,
    SearchExplanation,
    SearchHit,
    SearchRequest,
    SearchResponse,
    SourceStatus,
)
from app.services.jobs.ingestion import IngestionService
from app.services.jobs.presenter import TERMS, to_card, to_detail, user_skill_names
from app.services.jobs.query_parser import SearchCriteria, parse_query
from app.services.jobs.search import hybrid_search, similar_jobs
from app.services.matching.service import RecommendationService

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _decorate(card: JobCard, scores: dict, fbs: dict) -> JobCard:
    card.match_score, card.feedback = scores.get(card.id), fbs.get(card.id)
    return card


async def _search(body: SearchRequest, db, user) -> SearchResponse:
    s = get_settings()
    if body.criteria is not None:
        criteria, interpretation = body.criteria, []
    else:
        parsed = parse_query(body.query)
        criteria, interpretation = parsed.criteria, parsed.interpretation
    res = await hybrid_search(
        db, criteria, mode=body.mode, limit=body.page_size, offset=(body.page - 1) * body.page_size
    )
    mine = await user_skill_names(db, user.id)
    scores, fbs = await RecommendationService(db).for_jobs(user.id, [j.id for j, _ in res.jobs])
    hits = [
        SearchHit(
            job=_decorate(to_card(job, mine), scores, fbs),
            explanation=SearchExplanation(
                score=round(e.score, 6),
                keyword_rank=e.keyword_rank,
                semantic_rank=e.semantic_rank,
                similarity=round(e.similarity, 4) if e.similarity is not None else None,
                matched_terms=e.matched_terms,
                keyword_contribution=round(e.keyword_contribution, 6),
                semantic_contribution=round(e.semantic_contribution, 6),
            ),
        )
        for job, e in res.jobs
    ]
    notes = list(res.notes)
    if not enabled_providers():
        notes.append("No job sources are configured on this server, so there are no postings to search.")
    return SearchResponse(
        query=body.query,
        criteria=criteria,
        interpretation=interpretation,
        mode_used=res.mode_used,
        semantic_available=res.semantic_available,
        embedding_model=res.embedding_model,
        weights={"semantic": s.SEARCH_SEMANTIC_WEIGHT, "keyword": s.SEARCH_KEYWORD_WEIGHT, "rrf_k": s.SEARCH_RRF_K},
        notes=notes,
        total=res.total,
        page=body.page,
        page_size=body.page_size,
        hits=hits,
    )


@router.post("/search", response_model=SearchResponse)
async def search(body: SearchRequest, db: DB, user: CurrentUser) -> SearchResponse:
    """Natural-language or structured search. Hybrid keyword + semantic by default."""
    return await _search(body, db, user)


@router.post("/semantic-search", response_model=SearchResponse)
async def semantic_search(body: SearchRequest, db: DB, user: CurrentUser) -> SearchResponse:
    return await _search(body.model_copy(update={"mode": "semantic"}), db, user)


@router.get("", response_model=Page[JobCard])
async def list_jobs(
    db: DB,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    work_mode: Annotated[list[WorkMode] | None, Query()] = None,
    employment_type: Annotated[list[EmploymentType] | None, Query()] = None,
    experience_level: Annotated[list[ExperienceLevel] | None, Query()] = None,
    location: Annotated[list[str] | None, Query()] = None,
    skill: Annotated[list[str] | None, Query()] = None,
    company: Annotated[list[str] | None, Query()] = None,
    posted_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
    salary_min: Annotated[float | None, Query(ge=0)] = None,
) -> Page[JobCard]:
    """Browse with filters, newest first."""
    c = SearchCriteria(
        work_modes=work_mode or [],
        employment_types=employment_type or [],
        experience_levels=experience_level or [],
        locations=location or [],
        skills=[x.lower() for x in skill or []],
        companies=company or [],
        posted_within_days=posted_within_days,
        salary_min=salary_min,
    )
    res = await hybrid_search(db, c, limit=page_size, offset=(page - 1) * page_size)
    mine = await user_skill_names(db, user.id)
    scores, fbs = await RecommendationService(db).for_jobs(user.id, [j.id for j, _ in res.jobs])
    items = [_decorate(to_card(j, mine), scores, fbs) for j, _ in res.jobs]
    return Page(items=items, total=res.total, page=page, page_size=page_size)


@router.get("/sources", response_model=list[SourceStatus])
async def sources(db: DB, user: CurrentUser) -> list[SourceStatus]:  # noqa: ARG001
    enabled = {p.name for p in enabled_providers()}
    out: list[SourceStatus] = []
    for p in all_providers():
        if p.name == "demo" and p.name not in enabled:
            continue
        last = (
            await db.execute(
                select(IngestionRun)
                .where(IngestionRun.source == p.name)
                .order_by(IngestionRun.started_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        active = (
            await db.execute(
                select(func.count())
                .select_from(Job)
                .where(Job.source == p.name, Job.is_active.is_(True), Job.duplicate_of_id.is_(None))
            )
        ).scalar_one()
        out.append(
            SourceStatus(
                source=p.name,
                attribution=ATTRIBUTION.get(p.name, p.name),
                enabled=p.name in enabled,
                scopes=p.scopes() if p.name in enabled else [],
                active_jobs=active,
                last_run=IngestionRunOut.model_validate(last) if last else None,
                terms=TERMS.get(p.name, ""),
            )
        )
    return out


@router.post(
    "/ingest",
    response_model=list[IngestionRunOut],
    dependencies=[Depends(rate_limiter("ingest", "AUTH_RATE_LIMIT_PER_MINUTE"))],
)
async def ingest(body: IngestRequest, db: DB, user: CurrentUser) -> list[IngestionRunOut]:
    """Run ingestion now. Admins only (ADMIN_EMAILS); the worker also runs it on a schedule."""
    if user.email.lower() not in {e.lower() for e in get_settings().ADMIN_EMAILS}:
        raise ForbiddenError("Only administrators can trigger job ingestion.", code="admin_only")
    providers = enabled_providers()
    if body.providers:
        providers = [p for p in providers if p.name in body.providers]
    runs = await IngestionService(db).run(providers, force=body.force)
    return [IngestionRunOut.model_validate(r) for r in runs]


@router.get("/{job_id}", response_model=JobDetail)
async def get_job(job_id: uuid.UUID, db: DB, user: CurrentUser) -> JobDetail:
    job = await db.get(Job, job_id)
    if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED):
        raise NotFoundError("Job not found")
    mine = await user_skill_names(db, user.id)
    detail = to_detail(job, mine, await similar_jobs(db, job))
    scores, fbs = await RecommendationService(db).for_jobs(user.id, [job.id])
    detail.match_score, detail.feedback = scores.get(job.id), fbs.get(job.id)
    return detail
