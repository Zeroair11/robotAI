from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.orm import Child, Conversation, ParentAlert
from app.models.schemas import SafetySettingsUpdate
from app.repositories.child_repo import ChildRepository
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.learning_repo import ParentAlertRepository


class SafetyService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.child_repo = ChildRepository(session)
        self.conv_repo = ConversationRepository(session)
        self.alert_repo = ParentAlertRepository(session)

    async def update_child_safety(
        self, user_id: UUID, child_id: UUID, payload: SafetySettingsUpdate
    ) -> Child:
        child = await self.child_repo.get_by_id(user_id, child_id)
        if child is None:
            raise NotFoundError("Không tìm thấy hồ sơ bé.")

        data = payload.model_dump(exclude_unset=True)
        if "daily_limit_minutes" in data and data["daily_limit_minutes"] is not None:
            child.daily_limit_minutes = data["daily_limit_minutes"]
        if "quiet_hours" in data and data["quiet_hours"] is not None:
            child.quiet_hours = data["quiet_hours"]
        if "blocked_keywords" in data and data["blocked_keywords"] is not None:
            child.blocked_keywords = [kw.strip().lower() for kw in data["blocked_keywords"] if kw.strip()]

        await self.session.commit()
        await self.session.refresh(child)
        return child

    async def list_conversations(
        self,
        user_id: UUID,
        *,
        child_id: UUID | None = None,
        safety_only: bool = False,
        limit: int = 30,
        offset: int = 0,
    ) -> list[Conversation]:
        return await self.conv_repo.list_with_messages(
            user_id, child_id=child_id, safety_only=safety_only, limit=limit, offset=offset
        )

    async def list_alerts(
        self, user_id: UUID, *, unread_only: bool = False, limit: int = 50
    ) -> list[ParentAlert]:
        return await self.alert_repo.list_for_user(user_id, unread_only=unread_only, limit=limit)

    async def mark_alert_read(self, user_id: UUID, alert_id: UUID) -> ParentAlert:
        alert = await self.alert_repo.get_by_id(user_id, alert_id)
        if alert is None:
            raise NotFoundError("Không tìm thấy cảnh báo.")
        alert.is_read = True
        await self.session.commit()
        await self.session.refresh(alert)
        return alert
