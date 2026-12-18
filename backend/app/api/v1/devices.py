from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import (
    DeviceActivateRequest,
    DeviceResponse,
    DeviceSimulatorCreateRequest,
    DeviceUpdateRequest,
    SimulatorDeviceResponse,
)
from app.services.device_service import DeviceService

router = APIRouter(prefix="/devices", tags=["Devices"])


@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceResponse]:
    devices = await DeviceService(db).list_devices(current_user.id)
    return [DeviceResponse.model_validate(d) for d in devices]


@router.post("/activate", response_model=DeviceResponse, status_code=status.HTTP_200_OK)
async def activate_device(
    payload: DeviceActivateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceResponse:
    device = await DeviceService(db).activate_device(current_user.id, payload)
    return DeviceResponse.model_validate(device)


@router.post("/simulator", response_model=SimulatorDeviceResponse, status_code=status.HTTP_200_OK)
async def get_or_create_simulator(
    payload: DeviceSimulatorCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SimulatorDeviceResponse:
    return await DeviceService(db, request=request).get_or_create_simulator_device(current_user.id, payload)


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceResponse:
    device = await DeviceService(db).get_device(current_user.id, device_id)
    return DeviceResponse.model_validate(device)


@router.patch("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: UUID,
    payload: DeviceUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceResponse:
    device = await DeviceService(db).update_device(current_user.id, device_id, payload)
    return DeviceResponse.model_validate(device)


@router.delete("/{device_id}")
async def delete_device(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await DeviceService(db).delete_device(current_user.id, device_id)
    return {"success": True, "message": "Đã hủy ghép nối và xóa thiết bị."}
