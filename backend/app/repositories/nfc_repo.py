from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import NfcCard


class NfcCardRepository:
    """Strictly user-scoped repository for interactive NFC/RFID learning cards."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_user(self, user_id: UUID) -> list[NfcCard]:
        stmt = (
            select(NfcCard)
            .where(NfcCard.user_id == user_id)
            .order_by(NfcCard.created_at.asc())
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def get_by_id(self, user_id: UUID, card_id: UUID) -> NfcCard | None:
        stmt = select(NfcCard).where(NfcCard.id == card_id, NfcCard.user_id == user_id)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_by_uid(self, user_id: UUID, uid: str) -> NfcCard | None:
        normalized = uid.strip().upper().replace(" ", "")
        stmt = select(NfcCard).where(NfcCard.user_id == user_id, NfcCard.uid == normalized)
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def add(self, card: NfcCard) -> NfcCard:
        self.session.add(card)
        await self.session.flush()
        await self.session.refresh(card)
        return card

    async def delete(self, card: NfcCard) -> None:
        await self.session.delete(card)
        await self.session.flush()
