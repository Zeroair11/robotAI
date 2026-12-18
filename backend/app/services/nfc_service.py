from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.orm import NfcCard
from app.models.schemas import NfcCardCreate
from app.repositories.nfc_repo import NfcCardRepository

SAMPLE_NFC_CARDS: list[dict[str, str]] = [
    {
        "uid": "04:A1:2B:01",
        "title": "Con Voi (Elephant)",
        "category": "ANIMAL",
        "prompt_hint": (
            "Bé vừa quẹt thẻ Con Voi! Hãy khen bé, mô tả ngắn gọn bạn Voi có cái vòi dài rất đáng yêu "
            "và dạy bé từ tiếng Anh 'Elephant' thật vui nhé."
        ),
        "sfx_id": "star",
    },
    {
        "uid": "04:A1:2B:02",
        "title": "Chữ A (Apple)",
        "category": "LETTER",
        "prompt_hint": (
            "Bé vừa quẹt thẻ Chữ A! Hãy giới thiệu chữ A và từ tiếng Anh 'Apple' (Quả táo), "
            "rồi mời bé đọc theo thật vui và khen ngợi bé."
        ),
        "sfx_id": "applause",
    },
    {
        "uid": "04:A1:2B:03",
        "title": "Quả Táo Đỏ",
        "category": "STORY",
        "prompt_hint": (
            "Bé vừa quẹt thẻ truyện Quả Táo Đỏ! Hãy kể một mẩu chuyện cổ tích ngắn 3 câu ấm áp "
            "về bạn Thỏ chia sẻ quả táo đỏ giòn ngọt với bạn Sóc."
        ),
        "sfx_id": "giggle",
    },
    {
        "uid": "04:A1:2B:04",
        "title": "Đi Ngủ Ngoan",
        "category": "HABIT",
        "prompt_hint": (
            "Bé vừa quẹt thẻ Giờ Đi Ngủ! Hãy nhắc bé đánh răng sạch sẽ, ôm gấu bông "
            "và chúc bé ngủ thật ngon với giọng dịu dàng êm ái."
        ),
        "sfx_id": "lullaby",
    },
]

CATEGORY_TO_MODE: dict[str, str] = {
    "ANIMAL": "wordplay",
    "LETTER": "wordplay",
    "STORY": "storyteller",
    "HABIT": "goodhabits",
}


class NfcCardService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = NfcCardRepository(session)

    async def list_cards(self, user_id: UUID) -> list[NfcCard]:
        return await self.repo.list_by_user(user_id)

    async def create_card(self, user_id: UUID, payload: NfcCardCreate) -> NfcCard:
        existing = await self.repo.get_by_uid(user_id, payload.uid)
        if existing is not None:
            raise ConflictError(f"Thẻ NFC có mã UID '{payload.uid}' đã tồn tại trong tài khoản của bạn.")
        card = NfcCard(
            user_id=user_id,
            uid=payload.uid,
            title=payload.title.strip(),
            category=payload.category,
            prompt_hint=payload.prompt_hint.strip(),
            sfx_id=payload.sfx_id.strip() if payload.sfx_id else None,
        )
        await self.repo.add(card)
        await self.session.commit()
        return card

    async def seed_sample_cards(self, user_id: UUID) -> list[NfcCard]:
        """Idempotently creates the 4 default child learning cards for the authenticated family."""
        for item in SAMPLE_NFC_CARDS:
            existing = await self.repo.get_by_uid(user_id, item["uid"])
            if existing is None:
                await self.repo.add(
                    NfcCard(
                        user_id=user_id,
                        uid=item["uid"],
                        title=item["title"],
                        category=item["category"],
                        prompt_hint=item["prompt_hint"],
                        sfx_id=item["sfx_id"],
                    )
                )
        await self.session.commit()
        return await self.repo.list_by_user(user_id)

    async def delete_card(self, user_id: UUID, card_id: UUID) -> None:
        card = await self.repo.get_by_id(user_id, card_id)
        if card is None:
            raise NotFoundError("Không tìm thấy thẻ học NFC.")
        await self.repo.delete(card)
        await self.session.commit()

    async def lookup_by_uid(self, user_id: UUID, uid: str) -> NfcCard | None:
        return await self.repo.get_by_uid(user_id, uid)
