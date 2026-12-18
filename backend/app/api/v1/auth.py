from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import (
    AuthTokensResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    UserResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", response_model=AuthTokensResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> AuthTokensResponse:
    return await AuthService(db).register(payload)


@router.post("/login", response_model=AuthTokensResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> AuthTokensResponse:
    return await AuthService(db).login(payload)


@router.post("/refresh", response_model=AuthTokensResponse)
async def refresh_token(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> AuthTokensResponse:
    return await AuthService(db).refresh(payload.refresh_token)


@router.post("/logout")
async def logout(payload: LogoutRequest, db: AsyncSession = Depends(get_db)) -> dict:
    await AuthService(db).logout(payload.refresh_token)
    return {"success": True, "message": "Đã đăng xuất thành công."}


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
