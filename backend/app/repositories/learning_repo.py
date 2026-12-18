from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.models.orm import LearningProgress, ParentAlert
from app.repositories.base import UserScopedRepository


class LearningProgressRepository(UserScopedRepository[LearningProgress]):
    model = LearningProgress

    async def list_for_child(self, user_id: UUID, child_id: UUID) -> list[LearningProgress]:
        stmt = select(LearningProgress).where(
            LearningProgress.user_id == user_id,
            LearningProgress.child_id == child_id,
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_child_and_mode(
        self, user_id: UUID, child_id: UUID, mode: str
    ) -> LearningProgress | None:
        stmt = select(LearningProgress).where(
            LearningProgress.user_id == user_id,
            LearningProgress.child_id == child_id,
            LearningProgress.mode == mode,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()


class ParentAlertRepository(UserScopedRepository[ParentAlert]):
    model = ParentAlert

    async def list_for_user(
        self,
        user_id: UUID,
        *,
        unread_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ParentAlert]:
        stmt = (
            select(ParentAlert)
            .where(ParentAlert.user_id == user_id)
            .order_by(ParentAlert.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if unread_only:
            stmt = stmt.where(ParentAlert.is_read.is_(False))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
