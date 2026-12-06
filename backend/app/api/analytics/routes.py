"""Career analytics and AI usage, from your own records."""

from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.core.errors import ForbiddenError
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("")
async def overview(db: DB, user: CurrentUser, weeks: int = Query(default=12, ge=4, le=52)) -> dict:
    return await analytics.overview(db, user.id, weeks)


@router.get("/ai-usage")
async def ai_usage(db: DB, user: CurrentUser, days: int = Query(default=30, ge=1, le=365)) -> dict:
    """Your AI calls by feature: count, failures by type, latency, tokens, estimated cost if configured."""
    return await analytics.ai_usage(db, user.id, days)


@router.get("/ai-usage/all")
async def ai_usage_all(db: DB, user: CurrentUser, days: int = Query(default=7, ge=1, le=365)) -> dict:
    """Every user's AI usage combined. Operators only (ADMIN_EMAILS). Metadata only."""
    if user.email.lower() not in {e.lower() for e in get_settings().ADMIN_EMAILS}:
        raise ForbiddenError("Only operators listed in ADMIN_EMAILS can see usage across users.")
    return await analytics.ai_usage(db, None, days)
