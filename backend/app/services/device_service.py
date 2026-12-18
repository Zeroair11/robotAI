from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.core.redis import get_redis
from app.core.security import create_device_token
from app.models.orm import Device
from app.models.schemas import (
    DeviceActivateRequest,
    DeviceResponse,
    DeviceSimulatorCreateRequest,
    DeviceUpdateRequest,
    SimulatorDeviceResponse,
)
from app.repositories.child_repo import ChildRepository
from app.repositories.device_repo import DeviceRepository


class DeviceService:
    def __init__(self, session: AsyncSession, *, request: Any | None = None) -> None:
        self.session = session
        self.request = request
        self.repo = DeviceRepository(session)
        self.child_repo = ChildRepository(session)
        self.settings = get_settings()

    async def list_devices(self, user_id: UUID) -> list[Device]:
        return await self.repo.list_for_user(user_id)

    async def get_device(self, user_id: UUID, device_id: UUID) -> Device:
        device = await self.repo.get_by_id(user_id, device_id)
        if device is None:
            raise NotFoundError("Không tìm thấy thiết bị robot.")
        return device

    async def activate_device(self, user_id: UUID, payload: DeviceActivateRequest) -> Device:
        """
        Xiaozhi-style 6-digit pairing:
        Binds an unactivated robot (which displayed the 6-digit code) to the authenticated parent.
        """
        redis = get_redis()
        code = payload.activation_code.strip()
        mac_from_redis = await redis.get(f"ota:pair:{code}")

        device: Device | None = None
        if mac_from_redis:
            candidate = await self.repo.get_by_mac(mac_from_redis)
            if candidate is not None and not candidate.is_activated and candidate.user_id is None:
                device = candidate

        if device is None:
            device = await self.repo.get_unactivated_by_code(code)

        if device is None:
            raise ValidationError(
                "Mã kích hoạt 6 chữ số không hợp lệ, đã hết hạn hoặc thiết bị đã được ghép nối.",
                code="INVALID_ACTIVATION_CODE",
            )

        selected_mode = self.settings.system.education_defaults.default_mode
        if payload.child_id is not None:
            child = await self.child_repo.get_by_id(user_id, payload.child_id)
            if child is None:
                raise NotFoundError("Hồ sơ bé được chọn không tồn tại.")
            device.child_id = child.id
            selected_mode = child.default_mode

        device.user_id = user_id
        device.name = payload.name.strip()
        device.is_activated = True
        device.activation_code = None
        device.current_mode = selected_mode
        device.status = "idle"
        device.last_seen_at = datetime.now(timezone.utc)

        await self.session.commit()
        await self.session.refresh(device)
        await redis.delete(f"ota:pair:{code}", f"ota:mac_code:{device.mac_address}")
        return device

    async def get_or_create_simulator_device(
        self, user_id: UUID, payload: DeviceSimulatorCreateRequest
    ) -> SimulatorDeviceResponse:
        """Provision or retrieve a virtual Web Voice Simulator device owned strictly by user_id."""
        if payload.child_id is not None:
            child = await self.child_repo.get_by_id(user_id, payload.child_id)
            if child is None:
                raise NotFoundError("Hồ sơ bé không tồn tại.")

        device = await self.repo.get_simulator_for_user(user_id)
        if device is None:
            rand_bytes = secrets.token_bytes(5)
            sim_mac = "02:" + ":".join(f"{b:02X}" for b in rand_bytes)
            device = Device(
                user_id=user_id,
                child_id=payload.child_id,
                mac_address=sim_mac,
                name=payload.name.strip(),
                chip_model="web-simulator",
                board_profile="browser-webrtc",
                firmware_version=self.settings.system.app.version,
                is_activated=True,
                is_simulator=True,
                volume_percent=self.settings.system.education_defaults.default_volume_percent,
                current_mode=self.settings.system.education_defaults.default_mode,
                status="idle",
                emotion="happy",
                battery_percent=100,
                last_seen_at=datetime.now(timezone.utc),
            )
            await self.repo.add(device)
        else:
            if payload.child_id is not None:
                device.child_id = payload.child_id
            if payload.name:
                device.name = payload.name.strip()

        await self.session.commit()
        await self.session.refresh(device)

        token = create_device_token(device.id, user_id, device.mac_address, self.settings)
        _, ws_base = self.settings.resolve_public_urls(self.request)
        ws_url = f"{ws_base}{self.settings.system.protocol.ws_device_path}"
        return SimulatorDeviceResponse(
            device=DeviceResponse.model_validate(device),
            device_token=token,
            ws_url=ws_url,
        )

    async def update_device(self, user_id: UUID, device_id: UUID, payload: DeviceUpdateRequest) -> Device:
        device = await self.get_device(user_id, device_id)
        data = payload.model_dump(exclude_unset=True)

        if "name" in data and data["name"] is not None:
            device.name = data["name"].strip()
        if "child_id" in data:
            if data["child_id"] is None:
                device.child_id = None
            else:
                child = await self.child_repo.get_by_id(user_id, data["child_id"])
                if child is None:
                    raise NotFoundError("Hồ sơ bé không tồn tại.")
                device.child_id = child.id
        if "volume_percent" in data and data["volume_percent"] is not None:
            max_vol = self.settings.system.education_defaults.max_volume_percent
            device.volume_percent = max(0, min(int(data["volume_percent"]), max_vol))
        if "current_mode" in data and data["current_mode"] is not None:
            device.current_mode = data["current_mode"]

        await self.session.commit()
        await self.session.refresh(device)
        return device

    async def delete_device(self, user_id: UUID, device_id: UUID) -> None:
        deleted = await self.repo.delete_by_id(user_id, device_id)
        if not deleted:
            raise NotFoundError("Không tìm thấy thiết bị robot.")
        await self.session.commit()
