from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.schemas import ChildReportResponse, ModeSkillSummary, VocabularyItem
from app.repositories.child_repo import ChildRepository
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.learning_repo import LearningProgressRepository

ALL_MODES = ("storyteller", "wordplay", "curiosity", "miniquiz", "goodhabits")


class ReportService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.child_repo = ChildRepository(session)
        self.progress_repo = LearningProgressRepository(session)
        self.conv_repo = ConversationRepository(session)

    async def get_child_report(self, user_id: UUID, child_id: UUID) -> ChildReportResponse:
        child = await self.child_repo.get_by_id(user_id, child_id)
        if child is None:
            raise NotFoundError("Không tìm thấy hồ sơ bé.")

        progress_rows = await self.progress_repo.list_for_child(user_id, child_id)
        by_mode = {row.mode: row for row in progress_rows}

        skills: list[ModeSkillSummary] = []
        recent_vocab: list[VocabularyItem] = []
        total_stars = 0
        total_sessions = 0
        total_minutes = 0

        for mode in ALL_MODES:
            row = by_mode.get(mode)
            stars = row.stars_earned if row else 0
            sessions = row.sessions_count if row else 0
            minutes = row.total_minutes if row else 0
            total_stars += stars
            total_sessions += sessions
            total_minutes += minutes
            skills.append(
                ModeSkillSummary(
                    mode=mode,
                    stars_earned=stars,
                    sessions_count=sessions,
                    total_minutes=minutes,
                )
            )
            if row and row.vocabulary_words:
                for item in row.vocabulary_words:
                    if isinstance(item, dict) and item.get("word"):
                        recent_vocab.append(
                            VocabularyItem(
                                word=str(item["word"]),
                                meaning_vi=str(item.get("meaning_vi", "")),
                                language=str(item.get("language", "vi")),
                                learned_at=item.get("learned_at"),
                            )
                        )

        safety_count = await self.conv_repo.count_safety_incidents(user_id, child_id)

        if total_sessions == 0:
            summary = (
                f"Bé {child.name} ({child.age} tuổi) chưa có phiên học nào trong tuần này. "
                "Ba mẹ hãy mở chế độ Kể chuyện hoặc Học từ vựng cùng bé nhé!"
            )
        else:
            top_mode = max(skills, key=lambda s: (s.stars_earned, s.sessions_count)).mode
            summary = (
                f"Bé {child.name} đã hoàn thành {total_sessions} phiên chơi-mà-học "
                f"({total_minutes} phút), đạt {total_stars} sao thưởng và học thêm {len(recent_vocab)} từ mới. "
                f"Chế độ bé yêu thích nhất là '{top_mode}'."
            )

        return ChildReportResponse(
            child_id=child.id,
            child_name=child.name,
            age=child.age,
            age_group=child.age_group,
            total_stars=total_stars,
            total_sessions=total_sessions,
            total_minutes=total_minutes,
            safety_incidents_count=safety_count,
            skills_by_mode=skills,
            recent_vocabulary=recent_vocab[-30:],
            weekly_summary=summary,
        )
