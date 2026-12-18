from __future__ import annotations

from dataclasses import dataclass

from app.core.config import get_settings
from app.models.schemas import ProviderConfigResponse
from app.providers.asr.deepgram import DeepgramASRProvider
from app.providers.asr.gemini_direct import GeminiDirectAudioProvider
from app.providers.asr.openai_whisper import OpenAIWhisperASRProvider
from app.providers.base import ASRProvider, LLMProvider, TTSProvider
from app.providers.llm.gemini_llm import GeminiLLMProvider
from app.providers.llm.openai_llm import OpenAILLMProvider
from app.providers.tts.edge_tts_provider import EdgeTTSProvider
from app.providers.tts.elevenlabs import ElevenLabsTTSProvider
from app.providers.tts.openai_tts import OpenAITTSProvider


@dataclass
class ProviderBundle:
    asr: ASRProvider
    llm: LLMProvider
    tts: TTSProvider
    direct_audio: bool
    tts_voice: str
    speech_rate: str
    ai_ready: bool


class ProviderFactory:
    """Strategy Factory resolving ASR, LLM, and TTS providers from user configuration."""

    @staticmethod
    def build(config: ProviderConfigResponse, keys: dict[str, str]) -> ProviderBundle:
        timeout = float(get_settings().system.ai_defaults.request_timeout_seconds)

        # Resolve LLM
        if config.llm_provider == "openai":
            llm: LLMProvider = OpenAILLMProvider(
                api_key=keys.get("openai", ""),
                model=config.llm_model,
                timeout=timeout,
            )
        else:
            llm = GeminiLLMProvider(
                api_key=keys.get("gemini", ""),
                model=config.llm_model,
                timeout=timeout,
            )

        # Resolve ASR (Direct Audio mode reuses GeminiDirectAudioProvider)
        direct_audio = (
            config.asr_provider == "gemini_direct_audio" and config.llm_provider == "gemini"
        )
        if config.asr_provider == "deepgram":
            asr: ASRProvider = DeepgramASRProvider(api_key=keys.get("deepgram", ""), timeout=timeout)
        elif config.asr_provider == "openai_whisper":
            asr = OpenAIWhisperASRProvider(api_key=keys.get("openai", ""), timeout=timeout)
        else:
            asr = GeminiDirectAudioProvider(
                api_key=keys.get("gemini", ""),
                model=config.llm_model,
                timeout=timeout,
            )

        # Resolve TTS
        if config.tts_provider == "elevenlabs":
            tts: TTSProvider = ElevenLabsTTSProvider(api_key=keys.get("elevenlabs", ""), timeout=timeout)
        elif config.tts_provider == "openai_tts":
            tts = OpenAITTSProvider(api_key=keys.get("openai", ""), timeout=timeout)
        else:
            tts = EdgeTTSProvider()

        return ProviderBundle(
            asr=asr,
            llm=llm,
            tts=tts,
            direct_audio=direct_audio,
            tts_voice=config.tts_voice,
            speech_rate=config.speech_rate,
            ai_ready=config.ai_ready,
        )
