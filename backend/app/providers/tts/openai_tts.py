from __future__ import annotations

import logging

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import TTSProvider, TTSResult

logger = logging.getLogger(__name__)


class OpenAITTSProvider(TTSProvider):
    """OpenAI TTS REST plugin."""

    name = "openai_tts"

    def __init__(self, api_key: str, model: str = "tts-1", timeout: float = 25.0) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "nova",
        rate: str = "-10%",
    ) -> TTSResult:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình OPENAI_API_KEY cho OpenAI TTS.",
                code="API_KEY_MISSING",
            )
        speed = 0.9 if rate.startswith("-") else 1.0
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "voice": voice if voice in {"alloy", "echo", "fable", "onyx", "nova", "shimmer"} else "nova",
            "input": text.strip(),
            "response_format": "mp3",
            "speed": speed,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/speech",
                headers=headers,
                json=payload,
            )
            if resp.status_code >= 400:
                logger.error("OpenAI TTS error %s: %s", resp.status_code, resp.text[:200])
                raise ServiceUnavailableError("Lỗi kết nối OpenAI TTS.", code="AI_PROVIDER_ERROR")
            return TTSResult(audio_bytes=resp.content, audio_format="mp3", provider=self.name)
