from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import ChildReportResponse, TelegramSendResponse
from app.services.report_service import ReportService
from app.services.telegram_service import TelegramService

router = APIRouter(prefix="/reports", tags=["Learning Reports"])


@router.get("/children/{child_id}", response_model=ChildReportResponse)
async def get_child_report(
    child_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChildReportResponse:
    return await ReportService(db).get_child_report(current_user.id, child_id)


@router.post("/children/{child_id}/send-telegram", response_model=TelegramSendResponse)
async def send_child_report_telegram(
    child_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TelegramSendResponse:
    report = await ReportService(db).get_child_report(current_user.id, child_id)
    text = TelegramService.format_child_report(report)
    return await TelegramService.send_message(current_user.telegram_chat_id, text)
