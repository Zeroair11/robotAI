from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Conversation, LearningProgress, Message


class EducationMemory:
    """Loads recent conversational turns and learned vocabulary context for a child."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_recent_history(
        self,
        user_id: UUID,
        conversation_id: UUID,
        *,
        limit: int = 8,
    ) -> list[dict[str, str]]:
        stmt = (
            select(Message)
            .where(
                Message.user_id == user_id,
                Message.conversation_id == conversation_id,
            )
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        rows = list(reversed(result.scalars().all()))
        return [
            {
                "role": "assistant" if row.role == "assistant" else "user",
                "content": row.content_masked,
            }
            for row in rows
        ]

    async def get_recent_vocabulary_words(self, user_id: UUID, child_id: UUID) -> list[str]:
        stmt = select(LearningProgress).where(
            LearningProgress.user_id == user_id,
            LearningProgress.child_id == child_id,
        )
        result = await self.session.execute(stmt)
        words: list[str] = []
        for row in result.scalars().all():
            for item in row.vocabulary_words or []:
                if isinstance(item, dict) and item.get("word"):
                    words.append(str(item["word"]))
        return words[-15:]

    async def get_or_create_active_conversation(
        self,
        *,
        user_id: UUID,
        child_id: UUID,
        device_id: UUID | None,
        mode: str,
    ) -> Conversation:
        stmt = (
            select(Conversation)
            .where(
                Conversation.user_id == user_id,
                Conversation.child_id == child_id,
                Conversation.device_id == device_id,
                Conversation.ended_at.is_(None),
            )
            .order_by(Conversation.started_at.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        conv = result.scalar_one_or_none()
        if conv is not None:
            return conv

        conv = Conversation(
            user_id=user_id,
            child_id=child_id,
            device_id=device_id,
            mode=mode,
        )
        self.session.add(conv)
        await self.session.flush()
        await self.session.refresh(conv)
        return conv
