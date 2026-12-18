from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCallRequest:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ASRResult:
    text: str
    language: str = "vi"
    confidence: float = 1.0


@dataclass
class LLMResponse:
    text: str
    transcript: str | None = None
    emotion: str = "happy"
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    provider: str = "gemini"
    model: str = "gemini-2.5-flash"


@dataclass
class LLMStreamChunk:
    """Incremental chunk emitted by streaming LLM providers (e.g. Gemini SSE)."""

    text_delta: str = ""
    transcript: str | None = None
    emotion: str | None = None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    done: bool = False


@dataclass
class TTSResult:
    audio_bytes: bytes
    audio_format: str = "mp3"  # "mp3" | "pcm16"
    provider: str = "edge_tts"


class ASRProvider(ABC):
    name: str = "base_asr"

    @abstractmethod
    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        """Transcribe WAV audio bytes into text."""


class LLMProvider(ABC):
    name: str = "base_llm"

    @abstractmethod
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
        """Generate a child-friendly text response and optional MCP tool calls."""

    async def generate_from_audio(
        self,
        *,
        system_prompt: str,
        wav_bytes: bytes,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int = 180,
        temperature: float = 0.7,
    ) -> LLMResponse:
        raise NotImplementedError("Direct audio generation is not supported by this LLM provider.")

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        user_text: str,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int = 180,
        temperature: float = 0.7,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Default streaming adapter wrapping non-streaming `generate()`."""
        resp = await self.generate(
            system_prompt=system_prompt,
            user_text=user_text,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        yield LLMStreamChunk(
            text_delta=resp.text,
            transcript=resp.transcript,
            emotion=resp.emotion,
            tool_calls=list(resp.tool_calls),
            done=True,
        )

    async def generate_from_audio_stream(
        self,
        *,
        system_prompt: str,
        wav_bytes: bytes,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int = 180,
        temperature: float = 0.7,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Default streaming adapter wrapping non-streaming `generate_from_audio()`."""
        resp = await self.generate_from_audio(
            system_prompt=system_prompt,
            wav_bytes=wav_bytes,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        yield LLMStreamChunk(
            text_delta=resp.text,
            transcript=resp.transcript,
            emotion=resp.emotion,
            tool_calls=list(resp.tool_calls),
            done=True,
        )


class TTSProvider(ABC):
    name: str = "base_tts"

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        voice: str,
        rate: str = "-10%",
    ) -> TTSResult:
        """Synthesize child-friendly speech audio bytes."""
