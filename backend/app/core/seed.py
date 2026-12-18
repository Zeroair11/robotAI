from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.models.orm import User, UserRole

logger = logging.getLogger(__name__)


async def seed_initial_admin(
    session: AsyncSession,
    settings: Settings | None = None,
) -> User | None:
    """
    Idempotently seed the initial ADMIN account from INITIAL_ADMIN_EMAIL / INITIAL_ADMIN_PASSWORD.
    Safe to execute on every application startup or concurrently across multiple workers.
    """
    cfg = settings or get_settings()
    email = cfg.initial_admin_email.strip().lower()
    password = cfg.initial_admin_password.strip()

    if not email or not password:
        logger.warning("INITIAL_ADMIN_EMAIL or INITIAL_ADMIN_PASSWORD is empty; skipping admin seed.")
        return None

    stmt = select(User).where(User.email == email)
    result = await session.execute(stmt)
    existing = result.scalar_one_or_none()
    if existing is not None:
        if existing.role != UserRole.ADMIN.value:
            existing.role = UserRole.ADMIN.value
            await session.commit()
            await session.refresh(existing)
        logger.info("Initial ADMIN account already present: %s", email)
        return existing

    admin = User(
        email=email,
        password_hash=hash_password(password),
        full_name="EduBot Administrator",
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    session.add(admin)
    try:
        await session.commit()
        await session.refresh(admin)
        logger.info("Seeded initial ADMIN account: %s", email)
        return admin
    except IntegrityError:
        await session.rollback()
        result = await session.execute(stmt)
        existing = result.scalar_one_or_none()
        logger.info("Initial ADMIN account created concurrently by another worker: %s", email)
        return existing
