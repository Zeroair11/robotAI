from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import OTARelease


class OTAReleaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_releases(
        self,
        *,
        board_profile: str | None = None,
        release_type: str | None = None,
        active_only: bool = False,
    ) -> list[OTARelease]:
        stmt = select(OTARelease).order_by(OTARelease.created_at.desc())
        if board_profile:
            stmt = stmt.where(OTARelease.board_profile == board_profile)
        if release_type:
            stmt = stmt.where(OTARelease.release_type == release_type)
        if active_only:
            stmt = stmt.where(OTARelease.is_active.is_(True))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, release_id: UUID) -> OTARelease | None:
        result = await self.session.execute(select(OTARelease).where(OTARelease.id == release_id))
        return result.scalar_one_or_none()

    async def get_by_filename(self, filename: str) -> OTARelease | None:
        result = await self.session.execute(select(OTARelease).where(OTARelease.filename == filename))
        return result.scalar_one_or_none()

    async def get_existing(self, version: str, board_profile: str, release_type: str) -> OTARelease | None:
        stmt = select(OTARelease).where(
            OTARelease.version == version,
            OTARelease.board_profile == board_profile,
            OTARelease.release_type == release_type,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(self, release: OTARelease) -> OTARelease:
        self.session.add(release)
        await self.session.flush()
        await self.session.refresh(release)
        return release

    async def delete(self, release: OTARelease) -> None:
        await self.session.delete(release)
        await self.session.flush()
