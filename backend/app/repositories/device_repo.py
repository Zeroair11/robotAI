from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.models.orm import Device
from app.repositories.base import UserScopedRepository


class DeviceRepository(UserScopedRepository[Device]):
    model = Device

    async def list_for_user(self, user_id: UUID, *, limit: int = 50, offset: int = 0) -> list[Device]:
        stmt = (
            select(Device)
            .where(Device.user_id == user_id)
            .order_by(Device.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_mac(self, mac_address: str) -> Device | None:
        normalized = mac_address.strip().upper().replace("-", ":")
        result = await self.session.execute(select(Device).where(Device.mac_address == normalized))
        return result.scalar_one_or_none()

    async def get_unactivated_by_code(self, code: str) -> Device | None:
        """Strictly matches ONLY unactivated devices with no owner yet."""
        stmt = select(Device).where(
            Device.activation_code == code,
            Device.is_activated.is_(False),
            Device.user_id.is_(None),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_simulator_for_user(self, user_id: UUID) -> Device | None:
        stmt = select(Device).where(
            Device.user_id == user_id,
            Device.is_simulator.is_(True),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
