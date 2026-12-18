from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.core.exceptions import NotFoundError
from app.gateway.parent_gateway import build_parent_monitor_snapshot, execute_parent_remote_command
from app.models.orm import User
from app.models.schemas import TelegramConfigResponse, TelegramConfigUpdate, TelegramSendResponse
from app.services.telegram_service import TelegramService

router = APIRouter(prefix="/monitor", tags=["Parent Live Monitor"])


class BroadcastRequest(BaseModel):
    message: str = Field(min_length=1, max_length=300)


class SwitchModeRequest(BaseModel):
    mode: str = Field(min_length=3, max_length=32)


class RemoteVolumeRequest(BaseModel):
    volume: int = Field(ge=0, le=75)


@router.get("/snapshot")
async def get_monitor_snapshot(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await build_parent_monitor_snapshot(db, current_user.id)


@router.post("/devices/{device_id}/broadcast")
async def parent_broadcast(
    device_id: UUID,
    payload: BroadcastRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    res = await execute_parent_remote_command(
        user_id=current_user.id,
        command="parent_broadcast",
        device_id=device_id,
        payload={"message": payload.message},
    )
    if res.get("status") == "not_found":
        raise NotFoundError("Không tìm thấy thiết bị robot.")
    return {"success": True, **res}


@router.post("/devices/{device_id}/mode")
async def remote_switch_mode(
    device_id: UUID,
    payload: SwitchModeRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    res = await execute_parent_remote_command(
        user_id=current_user.id,
        command="switch_mode",
        device_id=device_id,
        payload={"mode": payload.mode},
    )
    if res.get("status") == "not_found":
        raise NotFoundError("Không tìm thấy thiết bị robot.")
    return {"success": True, **res}


@router.post("/devices/{device_id}/volume")
async def remote_set_volume(
    device_id: UUID,
    payload: RemoteVolumeRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    res = await execute_parent_remote_command(
        user_id=current_user.id,
        command="set_volume",
        device_id=device_id,
        payload={"volume": payload.volume},
    )
    if res.get("status") == "not_found":
        raise NotFoundError("Không tìm thấy thiết bị robot.")
    return {"success": True, **res}


@router.post("/devices/{device_id}/sleep")
async def remote_instant_sleep(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
) -> dict:
    res = await execute_parent_remote_command(
        user_id=current_user.id,
        command="instant_sleep",
        device_id=device_id,
        payload={"reason": "parent_command"},
    )
    if res.get("status") == "not_found":
        raise NotFoundError("Không tìm thấy thiết bị robot.")
    return {"success": True, **res}


@router.post("/devices/{device_id}/wake")
async def remote_wake_device(
    device_id: UUID,
    current_user: User = Depends(get_current_user),
) -> dict:
    res = await execute_parent_remote_command(
        user_id=current_user.id,
        command="wake_device",
        device_id=device_id,
        payload={},
    )
    if res.get("status") == "not_found":
        raise NotFoundError("Không tìm thấy thiết bị robot.")
    return {"success": True, **res}


@router.get("/telegram/config", response_model=TelegramConfigResponse)
async def get_telegram_config(
    current_user: User = Depends(get_current_user),
) -> TelegramConfigResponse:
    return TelegramConfigResponse(
        telegram_chat_id=current_user.telegram_chat_id,
        telegram_alerts_enabled=bool(current_user.telegram_alerts_enabled),
        bot_token_configured=TelegramService.is_bot_configured(),
    )


@router.put("/telegram/config", response_model=TelegramConfigResponse)
async def update_telegram_config(
    payload: TelegramConfigUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TelegramConfigResponse:
    if payload.telegram_chat_id is not None or "telegram_chat_id" in payload.model_fields_set:
        current_user.telegram_chat_id = payload.telegram_chat_id
    if payload.telegram_alerts_enabled is not None:
        current_user.telegram_alerts_enabled = payload.telegram_alerts_enabled
    await db.commit()
    await db.refresh(current_user)
    return TelegramConfigResponse(
        telegram_chat_id=current_user.telegram_chat_id,
        telegram_alerts_enabled=bool(current_user.telegram_alerts_enabled),
        bot_token_configured=TelegramService.is_bot_configured(),
    )


@router.post("/telegram/test", response_model=TelegramSendResponse)
async def test_telegram_notification(
    current_user: User = Depends(get_current_user),
) -> TelegramSendResponse:
    return await TelegramService.send_message(
        current_user.telegram_chat_id,
        (
            "🤖 <b>EduBot AI — Kiểm tra kết nối Telegram thành công!</b>\n"
            f"Xin chào phụ huynh <b>{current_user.full_name}</b>! "
            "Từ giờ bạn sẽ nhận được cảnh báo an toàn, cảm xúc và báo cáo học tập của bé ngay tại đây."
        ),
    )
