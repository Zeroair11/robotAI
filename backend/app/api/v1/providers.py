from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import ProviderConfigResponse, ProviderConfigUpdate
from app.services.provider_service import ProviderService

router = APIRouter(prefix="/providers", tags=["Cloud AI Providers"])


@router.get("/config", response_model=ProviderConfigResponse)
async def get_provider_config(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProviderConfigResponse:
    return await ProviderService(db).get_config(current_user.id)


@router.put("/config", response_model=ProviderConfigResponse)
async def update_provider_config(
    payload: ProviderConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProviderConfigResponse:
    return await ProviderService(db).update_config(current_user.id, payload)
