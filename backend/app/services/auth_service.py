from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.orm import RefreshToken, User, UserRole
from app.models.schemas import AuthTokensResponse, LoginRequest, RegisterRequest, UserResponse
from app.repositories.user_repo import UserRepository


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = UserRepository(session)
        self.settings = get_settings()

    async def _issue_tokens(self, user: User) -> AuthTokensResponse:
        access_token = create_access_token(user.id, user.role, self.settings)
        refresh_token, expires_at = create_refresh_token(user.id, user.role, self.settings)
        rt = RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            expires_at=expires_at,
        )
        await self.repo.store_refresh_token(rt)
        await self.session.commit()
        return AuthTokensResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self.settings.system.security.access_token_expire_minutes * 60,
            user=UserResponse.model_validate(user),
        )

    async def register(self, payload: RegisterRequest) -> AuthTokensResponse:
        email = payload.email.strip().lower()
        existing = await self.repo.get_by_email(email)
        if existing is not None:
            raise ConflictError("Email này đã được đăng ký tài khoản.", code="EMAIL_ALREADY_EXISTS")

        user = User(
            email=email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            role=UserRole.PARENT.value,
            is_active=True,
        )
        await self.repo.create(user)
        return await self._issue_tokens(user)

    async def login(self, payload: LoginRequest) -> AuthTokensResponse:
        user = await self.repo.get_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.password_hash):
            raise UnauthorizedError("Email hoặc mật khẩu không chính xác.", code="INVALID_CREDENTIALS")
        if not user.is_active:
            raise UnauthorizedError("Tài khoản đã bị vô hiệu hóa.", code="ACCOUNT_DISABLED")
        return await self._issue_tokens(user)

    async def refresh(self, raw_refresh_token: str) -> AuthTokensResponse:
        decoded = decode_token(raw_refresh_token, expected_type="refresh", settings=self.settings)
        token_hash = hash_token(raw_refresh_token)
        stored = await self.repo.get_active_refresh_token(token_hash)
        if stored is None:
            raise UnauthorizedError("Refresh token không hợp lệ hoặc đã bị thu hồi.", code="REFRESH_REVOKED")

        now = datetime.now(timezone.utc)
        expires_at = stored.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            await self.repo.revoke_refresh_token(stored)
            await self.session.commit()
            raise UnauthorizedError("Refresh token đã hết hạn.", code="REFRESH_EXPIRED")

        user = await self.repo.get_by_id(UUID(decoded["sub"]))
        if user is None or not user.is_active:
            raise UnauthorizedError("Người dùng không tồn tại hoặc đã bị khóa.", code="UNAUTHORIZED")

        # Token rotation: revoke old refresh token and issue a fresh pair
        await self.repo.revoke_refresh_token(stored)
        return await self._issue_tokens(user)

    async def logout(self, raw_refresh_token: str) -> None:
        token_hash = hash_token(raw_refresh_token)
        stored = await self.repo.get_active_refresh_token(token_hash)
        if stored is not None:
            await self.repo.revoke_refresh_token(stored)
            await self.session.commit()

    async def get_user_by_id(self, user_id: UUID) -> User:
        user = await self.repo.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Tài khoản không tồn tại hoặc không hoạt động.")
        return user
