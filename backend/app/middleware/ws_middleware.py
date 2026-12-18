from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from fastapi import WebSocket
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.core.redis import get_redis
from app.core.security import decode_token
from app.education.analytics import EducationAnalytics
from app.education.guardrails import (
    EducationGuardrails,
    GuardrailResult,
    QuotaStatus,
    check_quota_and_quiet_hours,
)
from app.models.orm import Child, Device
from app.repositories.child_repo import ChildRepository
from app.repositories.device_repo import DeviceRepository

logger = logging.getLogger("edubot.ws_middleware")


@dataclass
class WSDeviceAuthContext:
    device: Device
    user_id: UUID
    child: Child | None


class WSAuthMiddleware:
    """WS Stage 1: Authenticates ESP32 or Web Simulator device JWT token and loads Device + Child."""

    @staticmethod
    async def authenticate(websocket: WebSocket, session: AsyncSession) -> WSDeviceAuthContext:
        auth_header = websocket.headers.get("authorization", "")
        raw_token = ""
        if auth_header.startswith("Bearer "):
            raw_token = auth_header[7:].strip()
        if not raw_token:
            raw_token = websocket.query_params.get("token", "").strip()
        if not raw_token:
            raise UnauthorizedError("Thiếu device token xác thực WebSocket.")

        payload = decode_token(raw_token, expected_type="device")
        device_id = UUID(str(payload["sub"]))
        user_id = UUID(str(payload["user_id"]))

        device = await DeviceRepository(session).get_by_id(user_id, device_id)
        if device is None or not device.is_activated:
            raise UnauthorizedError("Thiết bị chưa được kích hoạt hoặc không tồn tại.")

        child: Child | None = None
        if device.child_id is not None:
            child = await ChildRepository(session).get_by_id(user_id, device.child_id)

        return WSDeviceAuthContext(device=device, user_id=user_id, child=child)


class WSRateLimitMiddleware:
    """WS Stage 2: Redis Sliding Window rate limiting for voice turns & binary frames."""

    WINDOW_SECONDS = 60

    @classmethod
    async def check_turn_allowed(cls, device_id: UUID) -> bool:
        limit = get_settings().system.rate_limits.voice_turns_per_min
        return await cls._check(f"ws_rl:turn:{device_id}", limit)

    @classmethod
    async def check_frame_allowed(cls, device_id: UUID) -> bool:
        limit = get_settings().system.rate_limits.ws_frames_per_min
        return await cls._check(f"ws_rl:frame:{device_id}", limit)

    @classmethod
    async def _check(cls, redis_key: str, max_events: int) -> bool:
        now = time.time()
        redis = get_redis()
        await redis.zremrangebyscore(redis_key, 0, now - cls.WINDOW_SECONDS)
        count = await redis.zcard(redis_key)
        if count >= max_events:
            return False
        await redis.zadd(redis_key, {f"{now:.6f}:{uuid.uuid4().hex[:6]}": now})
        await redis.expire(redis_key, cls.WINDOW_SECONDS + 5)
        return True


class DailyQuotaMiddleware:
    """WS Stage 3: Enforces child daily play limit and quiet hours before calling LLM."""

    @staticmethod
    async def check(
        session: AsyncSession,
        child: Child | None,
        *,
        now: datetime | None = None,
    ) -> QuotaStatus:
        settings = get_settings()
        if child is None:
            return QuotaStatus(
                allowed=True,
                used_minutes=0,
                limit_minutes=settings.system.education_defaults.daily_limit_minutes,
            )

        analytics = EducationAnalytics(session)
        used_minutes = await analytics.get_daily_used_minutes(child.id)
        return check_quota_and_quiet_hours(
            used_minutes=used_minutes,
            daily_limit_minutes=child.daily_limit_minutes,
            quiet_hours=child.quiet_hours,
            child_name=child.name,
            now=now,
        )


class GuardrailMiddleware:
    """WS Stage 4: Two-way child safety guardrails (input check + PII masking + output sanitization)."""

    @staticmethod
    def check_input(text: str, child: Child | None) -> GuardrailResult:
        blocked = child.blocked_keywords if child else []
        return EducationGuardrails.check_input(text, custom_blocked_keywords=blocked)

    @staticmethod
    def check_output(text: str, child: Child | None) -> GuardrailResult:
        blocked = child.blocked_keywords if child else []
        max_tokens = get_settings().system.education_defaults.max_output_tokens
        return EducationGuardrails.sanitize_output(
            text,
            custom_blocked_keywords=blocked,
            max_words=max(40, int(max_tokens * 0.75)),
        )


class TelemetryMiddleware:
    """WS Stage 5: Tracks latency, updates device telemetry, and emits parent monitor payloads."""

    @staticmethod
    def build_device_state_event(
        *,
        device: Device,
        child: Child | None,
        daily_used_minutes: int,
    ) -> dict:
        limit = (
            child.daily_limit_minutes
            if child is not None
            else get_settings().system.education_defaults.daily_limit_minutes
        )
        return {
            "type": "device_state",
            "device_id": str(device.id),
            "device_name": device.name,
            "child_id": str(child.id) if child else None,
            "child_name": child.name if child else None,
            "status": device.status,
            "emotion": device.emotion,
            "mode": device.current_mode,
            "volume": device.volume_percent,
            "battery_percent": device.battery_percent,
            "daily_used_minutes": daily_used_minutes,
            "daily_limit_minutes": limit,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def build_transcript_event(
        *,
        device_id: UUID,
        conversation_id: UUID | None,
        role: str,
        text: str,
        mood_tag: str | None = None,
        safety_flag: bool = False,
        latency_ms: int | None = None,
    ) -> dict:
        return {
            "type": "transcript_turn",
            "device_id": str(device_id),
            "conversation_id": str(conversation_id) if conversation_id else None,
            "role": role,
            "text": text,
            "mood_tag": mood_tag,
            "safety_flag": safety_flag,
            "latency_ms": latency_ms,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def build_alert_event(
        *,
        alert_id: UUID,
        device_id: UUID | None,
        child_id: UUID | None,
        alert_type: str,
        severity: str,
        message: str,
    ) -> dict:
        return {
            "type": "safety_alert",
            "alert_id": str(alert_id),
            "device_id": str(device_id) if device_id else None,
            "child_id": str(child_id) if child_id else None,
            "alert_type": alert_type,
            "severity": severity,
            "message": message,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
