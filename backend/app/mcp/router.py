from __future__ import annotations

import itertools
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.education.analytics import EducationAnalytics
from app.models.schemas import VALID_MODES
from app.providers.base import ToolCallRequest

logger = logging.getLogger(__name__)
_rpc_counter = itertools.count(1)


# Tool schemas passed to Gemini / OpenAI Function Calling
EDUCATION_LLM_TOOLS: list[dict[str, Any]] = [
    {
        "name": "edu_award_star",
        "description": "Thưởng sao cho bé khi bé trả lời đúng câu đố hoặc kể đã làm thói quen tốt, đồng thời kích hoạt robot vỗ tay.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "stars": {"type": "INTEGER", "description": "Số sao thưởng từ 1 đến 3"},
                "reason": {"type": "STRING", "description": "Lý do khen thưởng bé"},
            },
            "required": ["stars", "reason"],
        },
    },
    {
        "name": "edu_record_vocabulary",
        "description": "Ghi nhận một từ vựng mới (tiếng Việt hoặc tiếng Anh) mà bé vừa học được.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "word": {"type": "STRING", "description": "Từ vựng mới"},
                "meaning_vi": {"type": "STRING", "description": "Nghĩa tiếng Việt dễ hiểu"},
                "language": {"type": "STRING", "description": "vi hoặc en"},
            },
            "required": ["word", "meaning_vi"],
        },
    },
    {
        "name": "edu_switch_mode",
        "description": "Chuyển chế độ chơi-mà-học khi bé yêu cầu (storyteller, wordplay, curiosity, miniquiz, goodhabits).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "mode": {"type": "STRING", "description": "storyteller|wordplay|curiosity|miniquiz|goodhabits"},
            },
            "required": ["mode"],
        },
    },
]


class MCPRouter:
    """Builds JSON-RPC 2.0 MCP frames for ESP32 devices and executes server-side educational tools."""

    @staticmethod
    def build_device_tool_call(
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        session_id: str = "",
    ) -> dict[str, Any]:
        args = dict(arguments or {})
        if tool_name == "self.set_volume" and "volume" in args:
            max_vol = get_settings().system.education_defaults.max_volume_percent
            args["volume"] = max(0, min(int(args["volume"]), max_vol))

        return {
            "type": "mcp",
            "session_id": session_id,
            "payload": {
                "jsonrpc": "2.0",
                "id": next(_rpc_counter),
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": args,
                },
            },
        }

    @classmethod
    def cmd_set_emotion(cls, emotion: str, *, session_id: str = "") -> dict[str, Any]:
        return cls.build_device_tool_call("self.set_emotion", {"emotion": emotion}, session_id=session_id)

    @classmethod
    def cmd_set_led(
        cls, r: int, g: int, b: int, *, pattern: str = "solid", session_id: str = ""
    ) -> dict[str, Any]:
        return cls.build_device_tool_call(
            "self.set_led",
            {"r": max(0, min(r, 255)), "g": max(0, min(g, 255)), "b": max(0, min(b, 255)), "pattern": pattern},
            session_id=session_id,
        )

    @classmethod
    def cmd_set_volume(cls, volume: int, *, session_id: str = "") -> dict[str, Any]:
        return cls.build_device_tool_call("self.set_volume", {"volume": volume}, session_id=session_id)

    @classmethod
    def cmd_play_sfx(cls, name: str, *, session_id: str = "") -> dict[str, Any]:
        return cls.build_device_tool_call("self.play_sfx", {"name": name}, session_id=session_id)

    @classmethod
    def cmd_sleep(cls, reason: str = "parent_command", *, session_id: str = "") -> dict[str, Any]:
        return cls.build_device_tool_call("self.sleep", {"reason": reason}, session_id=session_id)

    @classmethod
    async def execute_edu_tool_calls(
        cls,
        *,
        tool_calls: list[ToolCallRequest],
        session: AsyncSession,
        user_id: UUID,
        child_id: UUID | None,
        current_mode: str,
        session_id: str = "",
    ) -> tuple[list[dict[str, Any]], str | None]:
        """
        Executes LLM educational tool calls, persisting stars/vocabulary and returning
        corresponding device MCP messages (e.g., applause SFX + happy emotion) and optional new mode.
        """
        device_commands: list[dict[str, Any]] = []
        new_mode: str | None = None
        if not tool_calls:
            return device_commands, new_mode

        analytics = EducationAnalytics(session)
        for tc in tool_calls:
            name = tc.name.strip().lower().replace(".", "_")
            args = tc.arguments or {}
            if name == "edu_award_star" and child_id is not None:
                stars = int(args.get("stars", 1))
                await analytics.award_stars(user_id, child_id, current_mode, stars=stars)
                device_commands.append(cls.cmd_play_sfx("applause", session_id=session_id))
                device_commands.append(cls.cmd_set_emotion("happy", session_id=session_id))
                device_commands.append(cls.cmd_set_led(255, 215, 0, pattern="rainbow", session_id=session_id))
            elif name == "edu_record_vocabulary" and child_id is not None:
                word = str(args.get("word", "")).strip()
                if word:
                    await analytics.record_vocabulary(
                        user_id,
                        child_id,
                        current_mode,
                        word=word,
                        meaning_vi=str(args.get("meaning_vi", "")),
                        language=str(args.get("language", "vi")),
                    )
                    device_commands.append(cls.cmd_play_sfx("star", session_id=session_id))
            elif name == "edu_switch_mode":
                candidate = str(args.get("mode", "")).strip().lower()
                if candidate in VALID_MODES:
                    new_mode = candidate
            else:
                logger.debug("Ignored unknown MCP tool call: %s", tc.name)

        return device_commands, new_mode
