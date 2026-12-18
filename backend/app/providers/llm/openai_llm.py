from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import LLMProvider, LLMResponse, ToolCallRequest

logger = logging.getLogger(__name__)
EMOTION_TAG_RE = re.compile(r"^\s*\[emotion:([a-z_]+)\]\s*", re.IGNORECASE)


class OpenAILLMProvider(LLMProvider):
    """OpenAI Chat Completions LLM provider with function calling."""

    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", timeout: float = 25.0) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    async def generate(
        self,
        *,
        system_prompt: str,
        user_text: str,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int = 180,
        temperature: float = 0.7,
    ) -> LLMResponse:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình OPENAI_API_KEY cho OpenAI LLM.",
                code="API_KEY_MISSING",
            )

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for item in history[-10:]:
            role = "assistant" if item.get("role") == "assistant" else "user"
            content = item.get("content", "").strip()
            if content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_text})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_output_tokens,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                    },
                }
                for t in tools
            ]

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers=headers,
                json=payload,
            )
            if resp.status_code >= 400:
                logger.error("OpenAI LLM error %s: %s", resp.status_code, resp.text[:200])
                raise ServiceUnavailableError("Lỗi kết nối OpenAI API.", code="AI_PROVIDER_ERROR")
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        raw_text = str(msg.get("content") or "").strip()
        tool_calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(ToolCallRequest(name=str(fn.get("name", "")), arguments=args))

        emotion = "happy"
        emo_match = EMOTION_TAG_RE.match(raw_text)
        if emo_match:
            emotion = emo_match.group(1).lower()
            raw_text = EMOTION_TAG_RE.sub("", raw_text).strip()

        return LLMResponse(
            text=raw_text or "Bạn robot đang lắng nghe bé nè!",
            transcript=user_text,
            emotion=emotion,
            tool_calls=tool_calls,
            provider="openai",
            model=self.model,
        )
