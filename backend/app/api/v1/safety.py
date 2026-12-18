from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import (
    ChildResponse,
    ConversationResponse,
    ParentAlertResponse,
    SafetySettingsUpdate,
)
from app.services.safety_service import SafetyService

router = APIRouter(prefix="/safety", tags=["Safety & Logs"])


@router.patch("/children/{child_id}", response_model=ChildResponse)
async def update_child_safety(
    child_id: UUID,
    payload: SafetySettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChildResponse:
    child = await SafetyService(db).update_child_safety(current_user.id, child_id, payload)
    return ChildResponse.model_validate(child)


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    child_id: UUID | None = Query(default=None),
    safety_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationResponse]:
    items = await SafetyService(db).list_conversations(
        current_user.id,
        child_id=child_id,
        safety_only=safety_only,
        limit=limit,
        offset=offset,
    )
    return [ConversationResponse.model_validate(c) for c in items]


@router.get("/alerts", response_model=list[ParentAlertResponse])
async def list_alerts(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ParentAlertResponse]:
    alerts = await SafetyService(db).list_alerts(current_user.id, unread_only=unread_only, limit=limit)
    return [ParentAlertResponse.model_validate(a) for a in alerts]


@router.post("/alerts/{alert_id}/read", response_model=ParentAlertResponse)
async def mark_alert_read(
    alert_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ParentAlertResponse:
    alert = await SafetyService(db).mark_alert_read(current_user.id, alert_id)
    return ParentAlertResponse.model_validate(alert)
