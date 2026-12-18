from __future__ import annotations

import base64
import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.exceptions import ServiceUnavailableError
from app.providers.base import (
    ASRProvider,
    ASRResult,
    LLMProvider,
    LLMResponse,
    LLMStreamChunk,
    ToolCallRequest,
)

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
EMOTION_TAG_RE = re.compile(r"^\s*\[emotion:([a-z_]+)\]\s*", re.IGNORECASE)
TRANSCRIPT_TAG_RE = re.compile(r"^\s*\[transcript:(.*?)\]\s*", re.IGNORECASE | re.DOTALL)
TRANSCRIPT_ANY_RE = re.compile(r"\[transcript:(.*?)\]", re.IGNORECASE | re.DOTALL)

_gemini_http_client: httpx.AsyncClient | None = None


def _get_gemini_http_client(timeout: float = 25.0) -> httpx.AsyncClient:
    global _gemini_http_client
    if _gemini_http_client is None or _gemini_http_client.is_closed:
        _gemini_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=6.0, read=timeout, write=10.0, pool=6.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _gemini_http_client


def _convert_tools_to_gemini(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    declarations = []
    for tool in tools:
        declarations.append(
            {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get("parameters", {"type": "OBJECT", "properties": {}}),
            }
        )
    return [{"functionDeclarations": declarations}]


def _build_generation_config(
    *,
    model: str,
    max_output_tokens: int,
    temperature: float,
) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "maxOutputTokens": max_output_tokens,
        "temperature": temperature,
    }
    # Gemini 2.5 Flash supports thinkingBudget=0 for ultra-low TTFT in real-time voice chat
    if "2.5-flash" in model.lower():
        cfg["thinkingConfig"] = {"thinkingBudget": 0}
    return cfg


def _extract_parts_from_payload(data: dict[str, Any]) -> tuple[str, list[ToolCallRequest]]:
    candidates = data.get("candidates") or []
    if not candidates:
        return "", []
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text_chunks: list[str] = []
    tool_calls: list[ToolCallRequest] = []
    for part in parts:
        # Skip internal thought parts if a thinking model emits them
        if part.get("thought") is True:
            continue
        if "text" in part and part["text"]:
            text_chunks.append(str(part["text"]))
        if "functionCall" in part and isinstance(part["functionCall"], dict):
            fc = part["functionCall"]
            name = str(fc.get("name", "")).strip()
            if name:
                tool_calls.append(
                    ToolCallRequest(
                        name=name,
                        arguments=dict(fc.get("args") or {}),
                    )
                )
    return "".join(text_chunks), tool_calls


def _parse_gemini_response(data: dict[str, Any], model: str) -> LLMResponse:
    candidates = data.get("candidates") or []
    if not candidates:
        return LLMResponse(
            text="Ôi, bạn robot chưa nghe rõ lắm, bé nói lại cho bạn nghe với nhé!",
            emotion="curious",
            provider="gemini",
            model=model,
        )

    raw_text, tool_calls = _extract_parts_from_payload(data)
    raw_text = raw_text.strip()
    transcript: str | None = None
    emotion = "happy"

    tr_match = TRANSCRIPT_ANY_RE.search(raw_text)
    if tr_match:
        transcript = tr_match.group(1).strip()
        raw_text = TRANSCRIPT_ANY_RE.sub("", raw_text).strip()

    emo_match = EMOTION_TAG_RE.match(raw_text)
    if emo_match:
        emotion = emo_match.group(1).lower()
        raw_text = EMOTION_TAG_RE.sub("", raw_text).strip()

    if not raw_text and tool_calls:
        raw_text = "Giỏi quá đi! Bạn robot tặng bé ngôi sao sáng lấp lánh nè!"

    return LLMResponse(
        text=raw_text or "Bạn robot đang lắng nghe bé nè!",
        transcript=transcript,
        emotion=emotion,
        tool_calls=tool_calls,
        provider="gemini",
        model=model,
    )


class _StreamPrefixTagParser:
    """
    Incrementally parses optional leading `[transcript: ...]` and `[emotion: ...]`
    control tags from a token stream without delaying subsequent sentence text.
    """

    def __init__(self, *, expect_transcript: bool = False) -> None:
        self._expect_transcript = expect_transcript
        self._buf = ""
        self._passthrough = False
        self.transcript: str | None = None
        self.emotion: str | None = None

    def feed(self, delta: str) -> tuple[str, str | None, str | None]:
        """Returns (clean_text_delta, newly_parsed_transcript, newly_parsed_emotion)."""
        if not delta:
            return "", None, None
        if self._passthrough:
            return delta, None, None

        self._buf += delta
        new_transcript: str | None = None
        new_emotion: str | None = None

        while True:
            stripped = self._buf.lstrip()
            if not stripped:
                return "", new_transcript, new_emotion

            # Complete [transcript: ...] tag
            tr_match = TRANSCRIPT_TAG_RE.match(self._buf)
            if tr_match:
                self.transcript = tr_match.group(1).strip()
                new_transcript = self.transcript
                self._buf = self._buf[tr_match.end() :]
                continue

            # Complete [emotion: ...] tag
            emo_match = EMOTION_TAG_RE.match(self._buf)
            if emo_match:
                self.emotion = emo_match.group(1).lower()
                new_emotion = self.emotion
                self._buf = self._buf[emo_match.end() :]
                continue

            # Might be an incomplete leading tag (starts with '[' and no closing ']' yet)
            if stripped.startswith("["):
                close_idx = stripped.find("]")
                max_tag_len = 240 if self._expect_transcript else 48
                if close_idx == -1 and len(stripped) < max_tag_len:
                    # Wait for more characters to finish the bracket tag
                    return "", new_transcript, new_emotion

            # No leading tag remains -> enter zero-buffer pass-through mode
            out = self._buf
            self._buf = ""
            self._passthrough = True
            return out, new_transcript, new_emotion

    def flush(self) -> str:
        if not self._buf:
            return ""
        rem = self._buf
        self._buf = ""
        self._passthrough = True
        return rem


class GeminiDirectAudioProvider(LLMProvider, ASRProvider):
    """
    Default '1 API Key Ready' engine using Gemini 2.5 Flash:
    - Accepts raw WAV audio directly (no separate ASR key needed) + MCP function calling.
    - Supports real-time SSE streaming (`:streamGenerateContent?alt=sse`) for sub-second TTFA.
    - Captures ALL `functionCall` parts emitted at any point in the SSE stream (including end-of-stream).
    """

    name = "gemini_direct_audio"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", timeout: float = 25.0) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.timeout = timeout

    def _ensure_key(self) -> None:
        if not self.api_key:
            raise ServiceUnavailableError(
                "Chưa cấu hình GEMINI_API_KEY. Ba mẹ vui lòng nhập API Key trong mục Thiết bị -> Cấu hình Cloud AI.",
                code="API_KEY_MISSING",
            )

    async def _post_generate_content(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._ensure_key()
        url = f"{GEMINI_API_BASE}/{self.model}:generateContent"
        client = _get_gemini_http_client(self.timeout)
        resp = await client.post(url, params={"key": self.api_key}, json=payload)
        if resp.status_code >= 400:
            logger.error("Gemini API error %s: %s", resp.status_code, resp.text[:300])
            raise ServiceUnavailableError(
                f"Lỗi kết nối Gemini API (HTTP {resp.status_code}). Vui lòng kiểm tra lại API Key.",
                code="AI_PROVIDER_ERROR",
            )
        return resp.json()

    async def _stream_generate_content_sse(
        self,
        payload: dict[str, Any],
        *,
        expect_transcript: bool = False,
        fixed_transcript: str | None = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        """
        Streams tokens & MCP functionCalls incrementally from Gemini SSE endpoint:
        POST /v1beta/models/{model}:streamGenerateContent?alt=sse
        """
        self._ensure_key()
        url = f"{GEMINI_API_BASE}/{self.model}:streamGenerateContent"
        client = _get_gemini_http_client(self.timeout)
        parser = _StreamPrefixTagParser(expect_transcript=expect_transcript)
        sent_fixed_transcript = False

        async with client.stream(
            "POST",
            url,
            params={"alt": "sse", "key": self.api_key},
            json=payload,
        ) as resp:
            if resp.status_code >= 400:
                err_body = (await resp.aread()).decode("utf-8", errors="ignore")[:300]
                logger.error("Gemini SSE API error %s: %s", resp.status_code, err_body)
                raise ServiceUnavailableError(
                    f"Lỗi kết nối Gemini API (HTTP {resp.status_code}). Vui lòng kiểm tra lại API Key.",
                    code="AI_PROVIDER_ERROR",
                )

            data_lines: list[str] = []
            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line:
                    if not data_lines:
                        continue
                    raw_json = "\n".join(data_lines)
                    data_lines.clear()
                    if raw_json == "[DONE]":
                        break
                    try:
                        event_data = json.loads(raw_json)
                    except json.JSONDecodeError:
                        logger.debug("Skipping malformed Gemini SSE JSON chunk: %s", raw_json[:120])
                        continue

                    raw_delta, chunk_tools = _extract_parts_from_payload(event_data)
                    clean_delta, parsed_tr, parsed_emo = parser.feed(raw_delta)

                    emit_tr = parsed_tr
                    if emit_tr is None and fixed_transcript is not None and not sent_fixed_transcript:
                        emit_tr = fixed_transcript
                        sent_fixed_transcript = True

                    if clean_delta or emit_tr is not None or parsed_emo is not None or chunk_tools:
                        yield LLMStreamChunk(
                            text_delta=clean_delta,
                            transcript=emit_tr,
                            emotion=parsed_emo,
                            tool_calls=chunk_tools,
                            done=False,
                        )
                elif line.startswith("data:"):
                    data_lines.append(line[5:].strip())

            # Process any trailing SSE event without terminating blank line
            if data_lines:
                raw_json = "\n".join(data_lines)
                data_lines.clear()
                if raw_json != "[DONE]":
                    try:
                        event_data = json.loads(raw_json)
                        raw_delta, chunk_tools = _extract_parts_from_payload(event_data)
                        clean_delta, parsed_tr, parsed_emo = parser.feed(raw_delta)
                        if clean_delta or parsed_tr is not None or parsed_emo is not None or chunk_tools:
                            yield LLMStreamChunk(
                                text_delta=clean_delta,
                                transcript=parsed_tr,
                                emotion=parsed_emo,
                                tool_calls=chunk_tools,
                                done=False,
                            )
                    except json.JSONDecodeError:
                        pass

        tail = parser.flush()
        yield LLMStreamChunk(
            text_delta=tail,
            transcript=fixed_transcript if (fixed_transcript and not sent_fixed_transcript) else None,
            emotion=parser.emotion,
            done=True,
        )

    def _build_history_contents(self, history: list[dict[str, str]]) -> list[dict[str, Any]]:
        contents: list[dict[str, Any]] = []
        for item in history[-10:]:
            role = "model" if item.get("role") == "assistant" else "user"
            text = item.get("content", "").strip()
            if text:
                contents.append({"role": role, "parts": [{"text": text}]})
        return contents

    def _build_text_payload(
        self,
        *,
        system_prompt: str,
        user_text: str,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None,
        max_output_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        contents = self._build_history_contents(history)
        contents.append({"role": "user", "parts": [{"text": user_text}]})
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": _build_generation_config(
                model=self.model,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
            ),
        }
        gemini_tools = _convert_tools_to_gemini(tools)
        if gemini_tools:
            payload["tools"] = gemini_tools
        return payload

    def _build_audio_payload(
        self,
        *,
        system_prompt: str,
        wav_bytes: bytes,
        history: list[dict[str, str]],
        tools: list[dict[str, Any]] | None,
        max_output_tokens: int,
        temperature: float,
    ) -> dict[str, Any]:
        audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
        direct_instruction = (
            f"{system_prompt}\n\n"
            "QUAN TRỌNG KHI NHẬN AUDIO TRỰC TIẾP: "
            "Hãy bắt đầu câu trả lời bằng thẻ `[transcript: <chính xác câu bé vừa nói>]` "
            "rồi tới thẻ cảm xúc `[emotion:happy|curious|loving|encouraging|sleepy]` "
            "và sau đó là câu trả lời ngắn gọn, dịu dàng dành cho bé."
        )
        contents = self._build_history_contents(history)
        contents.append(
            {
                "role": "user",
                "parts": [
                    {"text": "Hãy lắng nghe lời bé nói trong đoạn âm thanh này và trả lời bé:"},
                    {"inlineData": {"mimeType": "audio/wav", "data": audio_b64}},
                ],
            }
        )
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": direct_instruction}]},
            "contents": contents,
            "generationConfig": _build_generation_config(
                model=self.model,
                max_output_tokens=max_output_tokens + 60,
                temperature=temperature,
            ),
        }
        gemini_tools = _convert_tools_to_gemini(tools)
        if gemini_tools:
            payload["tools"] = gemini_tools
        return payload

    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": f"Chép lại chính xác lời nói của trẻ nhỏ trong đoạn âm thanh bằng ngôn ngữ '{language}'. Chỉ trả về đúng câu trẻ nói, không thêm giải thích."
                        },
                        {"inlineData": {"mimeType": "audio/wav", "data": audio_b64}},
                    ],
                }
            ],
            "generationConfig": _build_generation_config(
                model=self.model, max_output_tokens=120, temperature=0.1
            ),
        }
        data = await self._post_generate_content(payload)
        parsed = _parse_gemini_response(data, self.model)
        return ASRResult(text=parsed.text.strip(), language=language)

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
        payload = self._build_text_payload(
            system_prompt=system_prompt,
            user_text=user_text,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        data = await self._post_generate_content(payload)
        result = _parse_gemini_response(data, self.model)
        result.transcript = user_text
        return result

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
        payload = self._build_audio_payload(
            system_prompt=system_prompt,
            wav_bytes=wav_bytes,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        data = await self._post_generate_content(payload)
        return _parse_gemini_response(data, self.model)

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
        payload = self._build_text_payload(
            system_prompt=system_prompt,
            user_text=user_text,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        async for chunk in self._stream_generate_content_sse(
            payload, expect_transcript=False, fixed_transcript=user_text
        ):
            yield chunk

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
        payload = self._build_audio_payload(
            system_prompt=system_prompt,
            wav_bytes=wav_bytes,
            history=history,
            tools=tools,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        async for chunk in self._stream_generate_content_sse(
            payload, expect_transcript=True, fixed_transcript=None
        ):
            yield chunk
