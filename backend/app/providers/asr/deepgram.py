from __future__ import annotations

import logging

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import ASRProvider, ASRResult

logger = logging.getLogger(__name__)


class DeepgramASRProvider(ASRProvider):
    """Deepgram Nova-2 REST ASR plugin."""

    name = "deepgram"

    def __init__(self, api_key: str, model: str = "nova-2", timeout: float = 20.0) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình DEEPGRAM_API_KEY cho Deepgram ASR.",
                code="API_KEY_MISSING",
            )
        url = "https://api.deepgram.com/v1/listen"
        params = {"model": self.model, "language": language, "smart_format": "true"}
        headers = {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "audio/wav",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, params=params, headers=headers, content=wav_bytes)
            if resp.status_code >= 400:
                logger.error("Deepgram API error %s: %s", resp.status_code, resp.text[:200])
                raise ServiceUnavailableError("Lỗi kết nối Deepgram ASR.", code="AI_PROVIDER_ERROR")
            data = resp.json()

        alts = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])
        )
        best = alts[0] if alts else {}
        return ASRResult(
            text=str(best.get("transcript", "")).strip(),
            language=language,
            confidence=float(best.get("confidence", 1.0)),
        )
