from __future__ import annotations

from uuid import UUID

from sqlalchemy import select

from app.models.orm import Child
from app.repositories.base import UserScopedRepository


class ChildRepository(UserScopedRepository[Child]):
    model = Child

    async def list_for_user(self, user_id: UUID, *, limit: int = 50, offset: int = 0) -> list[Child]:
        stmt = (
            select(Child)
            .where(Child.user_id == user_id)
            .order_by(Child.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
