from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.models.orm import Conversation, Message
from app.repositories.base import UserScopedRepository


class ConversationRepository(UserScopedRepository[Conversation]):
    model = Conversation

    async def list_with_messages(
        self,
        user_id: UUID,
        *,
        child_id: UUID | None = None,
        safety_only: bool = False,
        limit: int = 30,
        offset: int = 0,
    ) -> list[Conversation]:
        stmt = (
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.started_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if child_id is not None:
            stmt = stmt.where(Conversation.child_id == child_id)
        if safety_only:
            stmt = stmt.where(
                Conversation.id.in_(
                    select(Message.conversation_id).where(
                        Message.user_id == user_id,
                        Message.safety_flag.is_(True),
                    )
                )
            )
        result = await self.session.execute(stmt)
        return list(result.scalars().unique().all())

    async def count_safety_incidents(self, user_id: UUID, child_id: UUID) -> int:
        stmt = (
            select(func.count(Message.id))
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(
                Message.user_id == user_id,
                Conversation.user_id == user_id,
                Conversation.child_id == child_id,
                Message.safety_flag.is_(True),
            )
        )
        result = await self.session.execute(stmt)
        return int(result.scalar() or 0)
