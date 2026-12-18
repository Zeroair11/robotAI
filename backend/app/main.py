from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.db import close_db_engine, get_session_factory, init_db_engine
from app.core.logging import configure_logging
from app.core.redis import close_redis, init_redis
from app.core.seed import seed_initial_admin
from app.gateway.device_gateway import router as device_ws_router
from app.gateway.parent_gateway import router as parent_ws_router
from app.middleware import (
    AuditAndLatencyMiddleware,
    AuthContextMiddleware,
    GlobalExceptionMiddleware,
    RateLimitMiddleware,
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
    register_exception_handlers,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Starting %s v%s (env=%s)", settings.system.app.name, settings.system.app.version, settings.app_env)

    init_db_engine(settings.database_url)
    await init_redis(settings.redis_url)

    # Idempotent Admin seeding on startup
    try:
        async with get_session_factory()() as session:
            await seed_initial_admin(session, settings)
    except Exception as exc:
        logger.warning("Skipping startup admin seed (DB tables may not be migrated yet): %s", exc)

    if not settings.has_system_ai_key:
        logger.info(
            "No global GEMINI_API_KEY/OPENAI_API_KEY configured in .env; "
            "backend booted normally. Users can configure API keys in UI."
        )

    yield

    await close_redis()
    await close_db_engine()
    logger.info("EduBot AI Backend shutdown complete.")


def create_app(*, use_lifespan: bool = True) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.system.app.name,
        version=settings.system.app.version,
        description="EduBot AI — Educational AI Robot Platform for Children (2-7 years)",
        lifespan=lifespan if use_lifespan else None,
    )

    register_exception_handlers(app)

    # ==========================================================================
    # HTTP Middleware Stack (Starlette wraps LIFO: LAST added runs FIRST!)
    # Exact incoming request execution order:
    #   1. RequestIDMiddleware
    #   2. CORSMiddleware
    #   3. SecurityHeadersMiddleware
    #   4. RateLimitMiddleware
    #   5. AuthContextMiddleware
    #   6. AuditAndLatencyMiddleware
    #   7. GlobalExceptionMiddleware
    # ==========================================================================
    app.add_middleware(GlobalExceptionMiddleware)  # Layer 7
    app.add_middleware(AuditAndLatencyMiddleware)  # Layer 6
    app.add_middleware(AuthContextMiddleware)  # Layer 5
    app.add_middleware(RateLimitMiddleware)  # Layer 4
    app.add_middleware(SecurityHeadersMiddleware)  # Layer 3
    app.add_middleware(
        CORSMiddleware,  # Layer 2
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.system.security.cors_allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Process-Time-Ms", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
    )
    app.add_middleware(RequestIDMiddleware)  # Layer 1

    app.include_router(api_v1_router)
    app.include_router(device_ws_router)
    app.include_router(parent_ws_router)
    return app


app = create_app()
