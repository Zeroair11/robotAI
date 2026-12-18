from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.exceptions import UnauthorizedError
from app.core.security import decode_token
from app.education.analytics import EducationAnalytics
from app.gateway.device_gateway import _persist_device_state, trigger_parent_broadcast
from app.gateway.hub import realtime_hub
from app.mcp.router import MCPRouter
from app.models.schemas import VALID_MODES
from app.repositories.child_repo import ChildRepository
from app.repositories.device_repo import DeviceRepository
from app.repositories.learning_repo import ParentAlertRepository

logger = logging.getLogger("edubot.parent_gateway")
router = APIRouter()


async def build_parent_monitor_snapshot(db: AsyncSession, user_id: UUID) -> dict[str, Any]:
    """Builds user-scoped snapshot of all family robots, daily play quota, and unread alerts."""
    settings = get_settings()
    devices = await DeviceRepository(db).list_for_user(user_id)
    children = await ChildRepository(db).list_for_user(user_id)
    children_map = {c.id: c for c in children}
    analytics = EducationAnalytics(db)

    device_cards: list[dict[str, Any]] = []
    for dev in devices:
        child = children_map.get(dev.child_id) if dev.child_id else None
        online_session = realtime_hub.get_user_device(user_id, dev.id)
        used_min = await analytics.get_daily_used_minutes(child.id) if child else 0
        limit_min = (
            child.daily_limit_minutes
            if child
            else settings.system.education_defaults.daily_limit_minutes
        )
        device_cards.append(
            {
                "device_id": str(dev.id),
                "device_name": dev.name,
                "is_online": online_session is not None,
                "is_simulator": dev.is_simulator,
                "child_id": str(child.id) if child else None,
                "child_name": child.name if child else None,
                "child_age": child.age if child else None,
                "status": online_session.status if online_session else dev.status,
                "emotion": online_session.emotion if online_session else dev.emotion,
                "mode": online_session.mode if online_session else dev.current_mode,
                "volume": online_session.volume_percent if online_session else dev.volume_percent,
                "battery_percent": online_session.battery_percent if online_session else dev.battery_percent,
                "daily_used_minutes": used_min,
                "daily_limit_minutes": limit_min,
                "last_seen_at": dev.last_seen_at.isoformat() if dev.last_seen_at else None,
            }
        )

    unread_alerts = await ParentAlertRepository(db).list_for_user(user_id, unread_only=True, limit=25)
    return {
        "type": "snapshot",
        "devices": device_cards,
        "unread_alerts": [
            {
                "id": str(a.id),
                "child_id": str(a.child_id) if a.child_id else None,
                "device_id": str(a.device_id) if a.device_id else None,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": a.message,
                "is_read": a.is_read,
                "created_at": a.created_at.isoformat(),
            }
            for a in unread_alerts
        ],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


async def execute_parent_remote_command(
    *,
    user_id: UUID,
    command: str,
    device_id: UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """
    Executes a user-scoped parent remote command against a family robot:
    - parent_broadcast
    - switch_mode
    - set_volume (hard-clamped <= 75%)
    - instant_sleep (cancels active LLM/TTS immediately + sends MCP self.sleep)
    - wake_device
    """
    settings = get_settings()
    async with get_session_factory()() as db:
        device = await DeviceRepository(db).get_by_id(user_id, device_id)
        if device is None:
            return {"command": command, "device_id": str(device_id), "status": "not_found"}

        active = realtime_hub.get_user_device(user_id, device_id)

        if command == "parent_broadcast":
            msg_text = str(payload.get("message", "")).strip()
            if not msg_text:
                return {"command": command, "device_id": str(device_id), "status": "empty_message"}
            if active is None:
                return {"command": command, "device_id": str(device_id), "status": "device_offline"}
            await trigger_parent_broadcast(active, msg_text)
            return {"command": command, "device_id": str(device_id), "status": "delivered"}

        if command == "switch_mode":
            new_mode = str(payload.get("mode", "")).strip().lower()
            if new_mode not in VALID_MODES:
                return {"command": command, "device_id": str(device_id), "status": "invalid_mode"}
            device.current_mode = new_mode
            await db.commit()
            if active is not None:
                await _persist_device_state(active, mode=new_mode)
                await active.send_json(
                    {"type": "mode_changed", "mode": new_mode, "session_id": active.session_id}
                )
            return {"command": command, "device_id": str(device_id), "status": "delivered", "mode": new_mode}

        if command == "set_volume":
            max_vol = settings.system.education_defaults.max_volume_percent
            clamped = max(0, min(int(payload.get("volume", 60)), max_vol))
            device.volume_percent = clamped
            await db.commit()
            if active is not None:
                await _persist_device_state(active, volume=clamped)
                await active.send_json(MCPRouter.cmd_set_volume(clamped, session_id=active.session_id))
            return {"command": command, "device_id": str(device_id), "status": "delivered", "volume": clamped}

        if command == "instant_sleep":
            reason = str(payload.get("reason") or "parent_command")
            device.status = "sleeping"
            device.emotion = "sleepy"
            await db.commit()
            if active is not None:
                active.is_sleeping = True
                await active.cancel_active_turn("instant_sleep", send_tts_stop=True)
                await active.send_json(MCPRouter.cmd_set_emotion("sleepy", session_id=active.session_id))
                await active.send_json(MCPRouter.cmd_sleep(reason=reason, session_id=active.session_id))
                await _persist_device_state(active, status="sleeping", emotion="sleepy")
            return {"command": command, "device_id": str(device_id), "status": "delivered"}

        if command == "wake_device":
            device.status = "idle"
            device.emotion = "happy"
            await db.commit()
            if active is not None:
                active.is_sleeping = False
                await active.send_json(MCPRouter.cmd_set_emotion("happy", session_id=active.session_id))
                await _persist_device_state(active, status="idle", emotion="happy")
            return {"command": command, "device_id": str(device_id), "status": "delivered"}

        return {"command": command, "device_id": str(device_id), "status": "unknown_command"}


@router.websocket("/ws/parent")
async def parent_monitor_websocket_endpoint(websocket: WebSocket) -> None:
    """Real-time Parent Live Monitor WebSocket strictly isolated per authenticated user_id."""
    token = websocket.query_params.get("token", "").strip()
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

    try:
        if not token:
            raise UnauthorizedError("Thiếu token xác thực phụ huynh.")
        payload = decode_token(token, expected_type="access")
        user_id = UUID(str(payload["sub"]))
    except Exception:
        await websocket.close(code=4001, reason="Unauthorized parent monitor token")
        return

    await websocket.accept()
    realtime_hub.register_parent(user_id, websocket)

    try:
        async with get_session_factory()() as db:
            snapshot = await build_parent_monitor_snapshot(db, user_id)
        await realtime_hub.send_to_parent(websocket, snapshot)

        while True:
            raw_text = await websocket.receive_text()
            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                continue

            cmd = str(data.get("type", "")).lower()
            if cmd == "ping":
                await realtime_hub.send_to_parent(websocket, {"type": "pong"})
                continue
            if cmd == "refresh":
                async with get_session_factory()() as db:
                    await realtime_hub.send_to_parent(
                        websocket, await build_parent_monitor_snapshot(db, user_id)
                    )
                continue

            raw_dev_id = data.get("device_id")
            if not raw_dev_id:
                continue
            try:
                dev_uuid = UUID(str(raw_dev_id))
            except ValueError:
                continue

            result = await execute_parent_remote_command(
                user_id=user_id,
                command=cmd,
                device_id=dev_uuid,
                payload=data,
            )
            await realtime_hub.send_to_parent(websocket, {"type": "command_ack", **result})

    except WebSocketDisconnect:
        pass
    finally:
        realtime_hub.unregister_parent(user_id, websocket)
