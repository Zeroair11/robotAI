from __future__ import annotations

import logging

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import TTSProvider, TTSResult

logger = logging.getLogger(__name__)


class ElevenLabsTTSProvider(TTSProvider):
    """ElevenLabs REST TTS plugin."""

    name = "elevenlabs"

    def __init__(self, api_key: str, timeout: float = 25.0) -> None:
        self.api_key = api_key.strip()
        self.timeout = timeout

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "EXAVITQu4vr4xnSDxMaL",
        rate: str = "-10%",
    ) -> TTSResult:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình ELEVENLABS_API_KEY cho ElevenLabs TTS.",
                code="API_KEY_MISSING",
            )
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice}"
        headers = {
            "xi-api-key": self.api_key,
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        }
        payload = {
            "text": text.strip(),
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.65, "similarity_boost": 0.75},
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                logger.error("ElevenLabs error %s: %s", resp.status_code, resp.text[:200])
                raise ServiceUnavailableError("Lỗi kết nối ElevenLabs TTS.", code="AI_PROVIDER_ERROR")
            return TTSResult(audio_bytes=resp.content, audio_format="mp3", provider=self.name)
