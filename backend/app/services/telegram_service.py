from __future__ import annotations

import asyncio
import html
import logging
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.models.orm import User
from app.models.schemas import ChildReportResponse, TelegramSendResponse

logger = logging.getLogger("edubot.telegram")

TELEGRAM_API_BASE = "https://api.telegram.org"

_background_tasks: set[asyncio.Task[None]] = set()


class TelegramService:
    """
    Non-blocking Telegram Bot integration for parent safety alerts & learning summaries.
    - Uses short HTTP timeouts (~5s from system.config.yaml) so voice pipeline is NEVER delayed.
    - Gracefully returns guided instructions instead of HTTP 500 when TELEGRAM_BOT_TOKEN is unset.
    """

    @staticmethod
    def is_bot_configured() -> bool:
        return bool(get_settings().telegram_bot_token.strip())

    @classmethod
    async def send_message(cls, chat_id: str | None, text: str) -> TelegramSendResponse:
        settings = get_settings()
        token = settings.telegram_bot_token.strip()
        if not token:
            return TelegramSendResponse(
                sent=False,
                configured=False,
                message=(
                    "Chưa cấu hình TELEGRAM_BOT_TOKEN trong file .env. "
                    "Hãy tạo bot miễn phí qua @BotFather, dán TELEGRAM_BOT_TOKEN vào .env rồi khởi động lại Backend."
                ),
            )

        cleaned_chat_id = (chat_id or "").strip()
        if not cleaned_chat_id:
            return TelegramSendResponse(
                sent=False,
                configured=True,
                message="Chưa có Telegram Chat ID. Vui lòng nhập Chat ID (lấy từ @userinfobot) và lưu lại.",
            )

        timeout_s = float(settings.system.notifications.telegram_timeout_seconds or 5)
        url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=timeout_s) as client:
                resp = await client.post(
                    url,
                    json={
                        "chat_id": cleaned_chat_id,
                        "text": text,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
            if resp.status_code == 200:
                return TelegramSendResponse(
                    sent=True,
                    configured=True,
                    message="Đã gửi tin nhắn Telegram thành công!",
                )
            logger.warning("Telegram sendMessage returned HTTP %s: %s", resp.status_code, resp.text[:200])
            return TelegramSendResponse(
                sent=False,
                configured=True,
                message=f"Telegram API từ chối (HTTP {resp.status_code}). Hãy kiểm tra lại Chat ID và bấm /start với Bot trước.",
            )
        except Exception as exc:
            logger.warning("Telegram sendMessage error: %s", exc)
            return TelegramSendResponse(
                sent=False,
                configured=True,
                message=f"Không thể kết nối Telegram API ({exc.__class__.__name__}).",
            )

    @classmethod
    def format_alert_message(cls, *, alert_type: str, severity: str, message: str) -> str:
        icon = "🚨" if severity in ("warning", "critical") or alert_type == "safety_flag" else "🌙"
        label_map = {
            "safety_flag": "Cảnh báo An toàn nội dung",
            "negative_mood": "Theo dõi Cảm xúc của bé",
            "quota_reached": "Hết hạn mức giờ chơi hôm nay",
            "quiet_hours": "Đến giờ đi ngủ (Quiet Hours)",
        }
        title = label_map.get(alert_type, "Thông báo từ EduBot AI")
        return (
            f"{icon} <b>EduBot AI — {html.escape(title)}</b>\n"
            f"{html.escape(message)}\n"
            f"<i>Mở Trung tâm Phụ huynh (/monitor hoặc /safety) để xem chi tiết.</i>"
        )

    @classmethod
    def format_child_report(cls, report: ChildReportResponse) -> str:
        vocab_preview = ", ".join(v.word for v in report.recent_vocabulary[:8]) or "Chưa có từ mới"
        mode_lines = "\n".join(
            f"  • {html.escape(s.mode)}: ⭐ {s.stars_earned} sao ({s.sessions_count} lượt)"
            for s in report.skills_by_mode
        )
        return (
            f"📊 <b>Báo cáo Học tập EduBot AI — Bé {html.escape(report.child_name)} ({report.age} tuổi)</b>\n\n"
            f"⭐ Tổng sao thưởng: <b>{report.total_stars}</b>\n"
            f"🗣️ Số lượt tương tác: <b>{report.total_sessions}</b>\n"
            f"🛡️ Cảnh báo an toàn đã chặn: <b>{report.safety_incidents_count}</b>\n"
            f"📚 Từ vựng mới: {html.escape(vocab_preview)}\n\n"
            f"<b>Kỹ năng theo 5 chế độ:</b>\n{mode_lines}\n\n"
            f"💬 <i>{html.escape(report.weekly_summary)}</i>"
        )

    @classmethod
    def schedule_parent_alert_push(
        cls,
        *,
        user_id: UUID,
        alert_type: str,
        severity: str,
        message: str,
    ) -> None:
        """
        Schedules asynchronous Telegram alert push in a detached background task.
        NEVER blocks or slows down the real-time voice turn pipeline.
        """
        settings = get_settings()
        if not settings.telegram_bot_token.strip():
            return
        if alert_type not in settings.system.notifications.alert_types:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        async def _dispatch() -> None:
            try:
                async with get_session_factory()() as db:
                    res = await db.execute(select(User).where(User.id == user_id))
                    user = res.scalar_one_or_none()
                    if user is None or not user.telegram_alerts_enabled or not user.telegram_chat_id:
                        return
                    chat_id = user.telegram_chat_id
                text = cls.format_alert_message(
                    alert_type=alert_type, severity=severity, message=message
                )
                await cls.send_message(chat_id, text)
            except Exception as exc:
                logger.debug("Background Telegram alert dispatch skipped/failed: %s", exc)

        task = loop.create_task(_dispatch())
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
