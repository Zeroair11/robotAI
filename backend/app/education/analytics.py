from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis
from app.models.orm import LearningProgress, Message, ParentAlert
from app.repositories.learning_repo import LearningProgressRepository
from app.services.telegram_service import TelegramService


class EducationAnalytics:
    """Persists voice turns, awards stars, records vocabulary, tracks daily quota, and logs parent alerts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.progress_repo = LearningProgressRepository(session)

    @staticmethod
    def _quota_key(child_id: UUID) -> str:
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        return f"quota:child:{child_id}:{today}"

    async def get_daily_used_seconds(self, child_id: UUID) -> int:
        val = await get_redis().get(self._quota_key(child_id))
        return int(val) if val and str(val).isdigit() else 0

    async def get_daily_used_minutes(self, child_id: UUID) -> int:
        secs = await self.get_daily_used_seconds(child_id)
        return secs // 60

    async def add_daily_usage_seconds(self, child_id: UUID, seconds: int) -> int:
        if seconds <= 0:
            return await self.get_daily_used_seconds(child_id)
        redis = get_redis()
        key = self._quota_key(child_id)
        total = await redis.incrby(key, seconds)
        await redis.expire(key, 60 * 60 * 30)
        return total

    async def record_message(
        self,
        *,
        user_id: UUID,
        conversation_id: UUID,
        role: str,
        content_masked: str,
        safety_flag: bool = False,
        safety_reason: str | None = None,
        mood_tag: str | None = None,
        latency_ms: int | None = None,
    ) -> Message:
        msg = Message(
            user_id=user_id,
            conversation_id=conversation_id,
            role=role,
            content_masked=content_masked,
            safety_flag=safety_flag,
            safety_reason=safety_reason,
            mood_tag=mood_tag,
            latency_ms=latency_ms,
        )
        self.session.add(msg)
        await self.session.flush()
        await self.session.refresh(msg)
        return msg

    async def create_parent_alert(
        self,
        *,
        user_id: UUID,
        child_id: UUID | None,
        device_id: UUID | None,
        alert_type: str,
        severity: str,
        message: str,
    ) -> ParentAlert:
        alert = ParentAlert(
            user_id=user_id,
            child_id=child_id,
            device_id=device_id,
            alert_type=alert_type,
            severity=severity,
            message=message,
        )
        self.session.add(alert)
        await self.session.flush()
        await self.session.refresh(alert)
        # Non-blocking background Telegram push (5s timeout, never delays voice responses)
        TelegramService.schedule_parent_alert_push(
            user_id=user_id,
            alert_type=alert_type,
            severity=severity,
            message=message,
        )
        return alert

    async def _get_or_create_progress(
        self, user_id: UUID, child_id: UUID, mode: str
    ) -> LearningProgress:
        row = await self.progress_repo.get_by_child_and_mode(user_id, child_id, mode)
        if row is not None:
            return row
        row = LearningProgress(
            user_id=user_id,
            child_id=child_id,
            mode=mode,
            stars_earned=0,
            vocabulary_words=[],
            sessions_count=0,
            total_minutes=0,
        )
        await self.progress_repo.add(row)
        return row

    async def award_stars(
        self, user_id: UUID, child_id: UUID, mode: str, stars: int = 1
    ) -> LearningProgress:
        clamped = max(1, min(int(stars), 3))
        row = await self._get_or_create_progress(user_id, child_id, mode)
        row.stars_earned += clamped
        await self.session.flush()
        return row

    async def record_vocabulary(
        self,
        user_id: UUID,
        child_id: UUID,
        mode: str,
        *,
        word: str,
        meaning_vi: str = "",
        language: str = "vi",
    ) -> LearningProgress:
        row = await self._get_or_create_progress(user_id, child_id, mode)
        existing = list(row.vocabulary_words or [])
        cleaned_word = word.strip()
        if cleaned_word and not any(
            isinstance(item, dict) and str(item.get("word", "")).lower() == cleaned_word.lower()
            for item in existing
        ):
            existing.append(
                {
                    "word": cleaned_word,
                    "meaning_vi": meaning_vi.strip(),
                    "language": language,
                    "learned_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            row.vocabulary_words = existing[-100:]
            await self.session.flush()
        return row

    async def record_turn_activity(
        self, user_id: UUID, child_id: UUID, mode: str, *, duration_seconds: int = 30
    ) -> LearningProgress:
        row = await self._get_or_create_progress(user_id, child_id, mode)
        row.sessions_count += 1
        row.total_minutes += max(1, duration_seconds // 60) if duration_seconds >= 60 else 0
        await self.add_daily_usage_seconds(child_id, duration_seconds)
        await self.session.flush()
        return row
