from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.middleware.rate_limit import rate_limiter
from app.models import Job, Recommendation
from app.models.enums import FeedbackType
from app.schemas.common import Message
from app.schemas.recommendations import (
    ComponentScore,
    FeedbackOut,
    FeedbackRequest,
    GenerateResponse,
    MatchExplanation,
    RecommendationDetail,
    RecommendationList,
    RecommendationOut,
    ScoreCap,
    Status,
)
from app.services.jobs.presenter import to_card, user_skill_names
from app.services.matching.scorer import SCORING_VERSION
from app.services.matching.service import RecommendationService

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def _out(rec: Recommendation, job: Job, fb: FeedbackType | None, mine: set[str] | None) -> RecommendationOut:
    comps = {
        k: ComponentScore(
            score=v["score"],
            weight=v["weight"],
            effective_weight=v["effective_weight"],
            contribution=v["contribution"],
        )
        for k, v in rec.breakdown["components"].items()
    }
    card = to_card(job, mine)
    card.match_score, card.feedback = rec.score, fb
    caps = [
        ScoreCap(rule=c["rule"], cap=c["cap"], reason=c["reason"])
        for c in rec.breakdown.get("caps", [])
        if c.get("applied")
    ]
    return RecommendationOut(
        id=rec.id,
        score=rec.score,
        weighted_score=rec.breakdown.get("weighted_score", rec.score),
        caps_applied=caps,
        job=card,
        components=comps,
        explanation=MatchExplanation(**rec.explanation),
        feedback=fb,
        scoring_version=rec.scoring_version,
        updated_at=rec.updated_at,
    )


@router.post(
    "/generate",
    response_model=GenerateResponse,
    dependencies=[Depends(rate_limiter("recommend", "AI_RATE_LIMIT_PER_MINUTE"))],
)
async def generate(db: DB, user: CurrentUser) -> GenerateResponse:
    """Score active postings against your profile and store the top matches with their breakdowns."""
    r = await RecommendationService(db).generate(user.id)
    return GenerateResponse(**r.__dict__)


@router.get("", response_model=RecommendationList)
async def list_recommendations(
    db: DB,
    user: CurrentUser,
    status: Status = "active",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    min_score: Annotated[float | None, Query(ge=0, le=100)] = None,
) -> RecommendationList:
    """`active` hides dismissed / not relevant; `new` shows only matches you haven't acted on."""
    svc = RecommendationService(db)
    rows, total, last = await svc.list_recommendations(user.id, status, page_size, (page - 1) * page_size, min_score)
    mine = await user_skill_names(db, user.id)
    return RecommendationList(
        items=[_out(rec, job, fb, mine) for rec, job, fb in rows],
        total=total,
        page=page,
        page_size=page_size,
        generated_at=last,
        weights=get_settings().match_weights().as_dict(),
        scoring_version=SCORING_VERSION,
    )


@router.post("/feedback", response_model=FeedbackOut, status_code=201)
async def feedback(body: FeedbackRequest, db: DB, user: CurrentUser) -> FeedbackOut:
    """Record saved / interested / applied / dismissed / not relevant for a job. The latest entry counts."""
    row = await RecommendationService(db).add_feedback(user.id, body.job_id, body.feedback, body.rating)
    return FeedbackOut(job_id=row.job_id, feedback=row.feedback, rating=row.rating, created_at=row.created_at)


@router.delete("/feedback/{job_id}", response_model=Message)
async def clear_feedback(job_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    """Undo: remove your feedback for this job."""
    n = await RecommendationService(db).clear_feedback(user.id, job_id)
    # An undo also removes a tracker entry that only the match feedback created (nothing you edited).
    from app.services import applications

    app = await applications.for_job(db, user.id, job_id)
    if (
        app is not None
        and all(h.get("by") == "matches" for h in app.status_history or [])
        and not (app.notes or app.recruiter_name or app.recruiter_email or app.interview_at or app.followup_at)
    ):
        await db.delete(app)
        await db.commit()
    return Message(message=f"Removed {n} feedback entr{'y' if n == 1 else 'ies'}.")


@router.get("/{rec_id}", response_model=RecommendationDetail)
async def get_recommendation(rec_id: uuid.UUID, db: DB, user: CurrentUser) -> RecommendationDetail:
    """One match with the full score calculation (inputs, sub-scores, weights)."""
    rec, job, fb = await RecommendationService(db).get(user.id, rec_id)
    mine = await user_skill_names(db, user.id)
    base = _out(rec, job, fb, mine)
    return RecommendationDetail(**base.model_dump(), breakdown=rec.breakdown, weights=rec.weights)
