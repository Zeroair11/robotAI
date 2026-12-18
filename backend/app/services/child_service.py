from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.orm import AgeGroup, Child
from app.models.schemas import ChildCreate, ChildUpdate
from app.repositories.child_repo import ChildRepository


class ChildService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ChildRepository(session)

    async def list_children(self, user_id: UUID) -> list[Child]:
        return await self.repo.list_for_user(user_id)

    async def get_child(self, user_id: UUID, child_id: UUID) -> Child:
        child = await self.repo.get_by_id(user_id, child_id)
        if child is None:
            raise NotFoundError("Không tìm thấy hồ sơ bé.")
        return child

    async def create_child(self, user_id: UUID, payload: ChildCreate) -> Child:
        child = Child(
            user_id=user_id,
            name=payload.name.strip(),
            age=payload.age,
            age_group=AgeGroup.from_age(payload.age),
            avatar_color=payload.avatar_color,
            interests=[tag.strip() for tag in payload.interests if tag.strip()],
            default_mode=payload.default_mode,
            daily_limit_minutes=payload.daily_limit_minutes,
            quiet_hours=payload.quiet_hours.model_dump(),
            blocked_keywords=[kw.strip().lower() for kw in payload.blocked_keywords if kw.strip()],
        )
        await self.repo.add(child)
        await self.session.commit()
        await self.session.refresh(child)
        return child

    async def update_child(self, user_id: UUID, child_id: UUID, payload: ChildUpdate) -> Child:
        child = await self.get_child(user_id, child_id)
        data = payload.model_dump(exclude_unset=True)

        if "name" in data and data["name"] is not None:
            child.name = data["name"].strip()
        if "age" in data and data["age"] is not None:
            child.age = data["age"]
            child.age_group = AgeGroup.from_age(data["age"])
        if "avatar_color" in data and data["avatar_color"] is not None:
            child.avatar_color = data["avatar_color"]
        if "interests" in data and data["interests"] is not None:
            child.interests = [tag.strip() for tag in data["interests"] if tag.strip()]
        if "default_mode" in data and data["default_mode"] is not None:
            child.default_mode = data["default_mode"]
        if "daily_limit_minutes" in data and data["daily_limit_minutes"] is not None:
            child.daily_limit_minutes = data["daily_limit_minutes"]
        if "quiet_hours" in data and data["quiet_hours"] is not None:
            child.quiet_hours = data["quiet_hours"]
        if "blocked_keywords" in data and data["blocked_keywords"] is not None:
            child.blocked_keywords = [kw.strip().lower() for kw in data["blocked_keywords"] if kw.strip()]

        await self.session.commit()
        await self.session.refresh(child)
        return child

    async def delete_child(self, user_id: UUID, child_id: UUID) -> None:
        deleted = await self.repo.delete_by_id(user_id, child_id)
        if not deleted:
            raise NotFoundError("Không tìm thấy hồ sơ bé.")
        await self.session.commit()
