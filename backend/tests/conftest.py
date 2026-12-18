from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import Base, close_db_engine, get_engine, get_session_factory, init_db_engine
from app.core.redis import InMemoryRedis, set_redis_client
from app.core.seed import seed_initial_admin
from app.gateway.hub import realtime_hub
from app.main import create_app


@pytest_asyncio.fixture
async def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[dict, None]:
    db_path = tmp_path / "test_edubot.db"
    ota_dir = tmp_path / "ota_bins"
    ota_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("OTA_STORAGE_DIR", str(ota_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@edubot.local")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Admin@EduBot2026!")

    get_settings.cache_clear()
    settings = get_settings()

    init_db_engine(settings.database_url)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    redis = InMemoryRedis()
    set_redis_client(redis)
    realtime_hub.reset()

    async with get_session_factory()() as session:
        await seed_initial_admin(session, settings)

    app = create_app(use_lifespan=False)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {
            "app": app,
            "client": client,
            "redis": redis,
            "ota_dir": ota_dir,
            "settings": settings,
        }

    await close_db_engine()
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def db_session(test_env: dict) -> AsyncGenerator[AsyncSession, None]:
    async with get_session_factory()() as session:
        yield session
