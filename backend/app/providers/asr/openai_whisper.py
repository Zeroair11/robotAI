from __future__ import annotations

import logging

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import ASRProvider, ASRResult

logger = logging.getLogger(__name__)


class OpenAIWhisperASRProvider(ASRProvider):
    """OpenAI Whisper REST ASR plugin."""

    name = "openai_whisper"

    def __init__(self, api_key: str, model: str = "whisper-1", timeout: float = 25.0) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình OPENAI_API_KEY cho OpenAI Whisper.",
                code="API_KEY_MISSING",
            )
        headers = {"Authorization": f"Bearer {self.api_key}"}
        files = {"file": ("utterance.wav", wav_bytes, "audio/wav")}
        data = {"model": self.model, "language": language}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
            if resp.status_code >= 400:
                logger.error("OpenAI Whisper error %s: %s", resp.status_code, resp.text[:200])
                raise ServiceUnavailableError("Lỗi kết nối OpenAI Whisper.", code="AI_PROVIDER_ERROR")
            payload = resp.json()
        return ASRResult(text=str(payload.get("text", "")).strip(), language=language)
