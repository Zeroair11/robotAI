from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import ChildCreate, ChildResponse, ChildUpdate
from app.services.child_service import ChildService

router = APIRouter(prefix="/children", tags=["Children"])


@router.get("", response_model=list[ChildResponse])
async def list_children(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ChildResponse]:
    items = await ChildService(db).list_children(current_user.id)
    return [ChildResponse.model_validate(c) for c in items]


@router.post("", response_model=ChildResponse, status_code=status.HTTP_201_CREATED)
async def create_child(
    payload: ChildCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChildResponse:
    child = await ChildService(db).create_child(current_user.id, payload)
    return ChildResponse.model_validate(child)


@router.get("/{child_id}", response_model=ChildResponse)
async def get_child(
    child_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChildResponse:
    child = await ChildService(db).get_child(current_user.id, child_id)
    return ChildResponse.model_validate(child)


@router.patch("/{child_id}", response_model=ChildResponse)
async def update_child(
    child_id: UUID,
    payload: ChildUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChildResponse:
    child = await ChildService(db).update_child(current_user.id, child_id, payload)
    return ChildResponse.model_validate(child)


@router.delete("/{child_id}", status_code=status.HTTP_200_OK)
async def delete_child(
    child_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await ChildService(db).delete_child(current_user.id, child_id)
    return {"success": True, "message": "Đã xóa hồ sơ bé."}
