from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.models.orm import ProviderConfig
from app.repositories.base import UserScopedRepository


class ProviderConfigRepository(UserScopedRepository[ProviderConfig]):
    model = ProviderConfig

    async def get_for_user(self, user_id: UUID) -> ProviderConfig | None:
        stmt = select(ProviderConfig).where(ProviderConfig.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
