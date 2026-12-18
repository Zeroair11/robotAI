from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.orm import User, UserRole
from app.services.auth_service import AuthService


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    raw_user_id = getattr(request.state, "user_id", None)
    token_type = getattr(request.state, "token_type", None)
    if not raw_user_id or token_type != "access":
        raise UnauthorizedError("Vui lòng đăng nhập để tiếp tục.")

    try:
        user_uuid = UUID(str(raw_user_id))
    except ValueError as exc:
        raise UnauthorizedError("Token người dùng không hợp lệ.") from exc

    service = AuthService(db)
    return await service.get_user_by_id(user_uuid)


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN.value:
        raise ForbiddenError("Chức năng này chỉ dành cho Quản trị viên (ADMIN).")
    return current_user
