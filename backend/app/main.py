from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.runtime import close_graph, get_graph
from app.api.analytics.routes import router as analytics_router
from app.api.applications.routes import router as applications_router
from app.api.auth.routes import router as auth_router
from app.api.career.intel import router as career_intel_router
from app.api.career.routes import router as career_router
from app.api.documents.routes import router as documents_router
from app.api.health.routes import router as health_router
from app.api.health.routes import system_router
from app.api.interviews.routes import router as interviews_router
from app.api.jobs.routes import router as jobs_router
from app.api.memory.routes import router as memory_router
from app.api.profile.routes import router as profile_router
from app.api.recommendations.routes import router as recommendations_router
from app.api.resume.routes import router as resume_router
from app.config import get_settings
from app.core.errors import register_error_handlers
from app.core.redis import close_redis
from app.core.tasks import close_task_pool
from app.database.session import dispose_engine
from app.middleware.rate_limit import rate_limiter
from app.middleware.request_context import RequestContextMiddleware
from app.utils.logging import configure_logging, get_logger


async def _warm_embedder() -> None:
    try:
        from app.services.embedding_service import get_embedder

        await get_embedder().embed(["warm up"])
    except Exception as exc:  # noqa: BLE001 - warming is an optimisation, never a startup failure
        get_logger("startup").warning("embedder_warmup_failed", error=type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    s.assert_production_safe()
    get_logger("startup").info("starting", environment=s.ENVIRONMENT, llm_configured=s.llm_configured)
    for w in s.production_warnings():
        get_logger("startup").warning("production_config", warning=w)
    if s.llm_configured:
        # Create the checkpointer tables before serving: its migrations use CREATE INDEX CONCURRENTLY,
        # which must not run while request transactions are open.
        await get_graph()
    # Load the embedding model in the background, so the first match refresh or search after a restart
    # doesn't pay for it (about 1.5 s on a laptop). Serving starts immediately; a failure is only logged.
    warm = asyncio.create_task(_warm_embedder())
    yield
    warm.cancel()
    await close_graph()
    await dispose_engine()
    await close_redis()
    await close_task_pool()


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.LOG_LEVEL, json=s.ENVIRONMENT != "development")
    app = FastAPI(
        title=s.APP_NAME,
        version="0.1.0",
        description="Agentic career intelligence platform API.",
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    register_error_handlers(app)

    app.include_router(health_router)
    api_limit = [Depends(rate_limiter("api"))]
    app.include_router(auth_router, prefix=s.API_V1_PREFIX)
    app.include_router(profile_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(resume_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(jobs_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(career_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(career_intel_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(memory_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(recommendations_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(applications_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(interviews_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(documents_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(analytics_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    app.include_router(system_router, prefix=s.API_V1_PREFIX, dependencies=api_limit)
    return app


app = create_app()
