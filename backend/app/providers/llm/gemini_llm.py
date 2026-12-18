from __future__ import annotations

from app.providers.asr.gemini_direct import GeminiDirectAudioProvider


class GeminiLLMProvider(GeminiDirectAudioProvider):
    """Google Gemini text/multimodal LLM provider."""

    name = "gemini"
