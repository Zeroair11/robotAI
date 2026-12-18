from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import get_settings

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/health")
async def health_check() -> dict:
    settings = get_settings()
    return {
        "success": True,
        "status": "ok",
        "app": settings.system.app.name,
        "version": settings.system.app.version,
        "ai_key_configured_in_env": settings.has_system_ai_key,
    }


@router.get("/public-config")
async def get_public_config(request: Request) -> dict:
    settings = get_settings()
    return {
        "success": True,
        "data": settings.get_public_config(request),
    }
