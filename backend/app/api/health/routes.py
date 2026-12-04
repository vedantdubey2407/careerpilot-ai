from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import get_settings
from app.core.redis import get_redis
from app.database.session import get_sessionmaker
from app.services.resume.files import ocr_available

router = APIRouter(tags=["health"])
system_router = APIRouter(prefix="/system", tags=["system"])


def integration_status() -> dict:
    """Which integrations are configured. Booleans and public identifiers only, never secrets."""
    s = get_settings()
    return {
        "llm": {"configured": s.llm_configured, "provider": s.LLM_PROVIDER},
        "embeddings": {"provider": s.EMBEDDING_PROVIDER, "model": s.EMBEDDING_MODEL, "dim": s.EMBEDDING_DIM},
        "job_providers": {
            "adzuna": bool(s.ADZUNA_APP_ID and s.ADZUNA_APP_KEY),
            "remotive": s.REMOTIVE_ENABLED,
            "arbeitnow": s.ARBEITNOW_ENABLED,
            "greenhouse": bool(s.GREENHOUSE_BOARDS),
            "lever": bool(s.LEVER_COMPANIES),
            "demo_dataset": s.DEMO_JOBS_ENABLED,
        },
        "storage": s.STORAGE_PROVIDER,
        "ocr": ocr_available(),
        "task_mode": s.TASK_MODE,
    }


@system_router.get("/status")
async def system_status() -> dict:
    """Public configuration status the UI uses to label unavailable features honestly."""
    s = get_settings()
    return {
        "integrations": integration_status(),
        "scoring_weights": {
            "skills": s.WEIGHT_SKILLS,
            "experience": s.WEIGHT_EXPERIENCE,
            "semantic": s.WEIGHT_SEMANTIC,
            "location": s.WEIGHT_LOCATION,
            "preference": s.WEIGHT_PREFERENCE,
        },
    }


@router.get("/health")
async def health() -> dict:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/ready")
async def ready() -> JSONResponse:
    """Readiness: dependencies reachable, pgvector installed. Also reports integration config honestly."""
    checks: dict[str, dict] = {}
    ok = True
    try:
        async with get_sessionmaker()() as db:
            await db.execute(text("SELECT 1"))
            ext = (await db.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'"))).scalar()
        checks["database"] = {"ok": True}
        checks["pgvector"] = {"ok": ext is not None, "version": ext}
        ok &= ext is not None
    except Exception as exc:  # noqa: BLE001
        checks["database"] = {"ok": False, "error": type(exc).__name__}
        ok = False
    try:
        await get_redis().ping()
        checks["redis"] = {"ok": True}
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = {"ok": False, "error": type(exc).__name__}
        ok = False

    integrations = integration_status()
    return JSONResponse(
        {"status": "ready" if ok else "not_ready", "checks": checks, "integrations": integrations},
        status_code=200 if ok else 503,
    )
