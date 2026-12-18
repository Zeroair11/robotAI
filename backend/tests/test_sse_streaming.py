from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Base, close_db_engine, get_engine, init_db_engine
from app.core.redis import InMemoryRedis, set_redis_client
from app.gateway import device_gateway
from app.gateway.hub import realtime_hub
from app.main import create_app
from app.providers.asr import gemini_direct
from app.providers.asr.gemini_direct import GeminiDirectAudioProvider
from app.providers.base import (
    ASRProvider,
    ASRResult,
    LLMProvider,
    LLMResponse,
    LLMStreamChunk,
    ToolCallRequest,
    TTSProvider,
    TTSResult,
)
from app.providers.factory import ProviderBundle


class _FakeASR(ASRProvider):
    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        return ASRResult(text="Con chào robot", language=language)


class _RecordingTTS(TTSProvider):
    def __init__(self) -> None:
        self.spoken_sentences: list[str] = []

    async def synthesize(self, text: str, *, voice: str, rate: str = "-10%") -> TTSResult:
        self.spoken_sentences.append(text)
        return TTSResult(
            audio_bytes=b"ID3\x03\x00\x00\x00" + (b"\xff\xfb\x90\x00" * 64),
            audio_format="mp3",
            provider="recording_tts",
        )


@pytest.fixture
def sse_test_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "sse_test.db"
    ota_dir = tmp_path / "ota_bins"
    ota_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("OTA_STORAGE_DIR", str(ota_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")

    get_settings.cache_clear()
    settings = get_settings()
    init_db_engine(settings.database_url)
    redis = InMemoryRedis()
    set_redis_client(redis)
    realtime_hub.reset()

    app = create_app(use_lifespan=False)
    with TestClient(app) as client:
        async def _create_tables():
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        client.portal.call(_create_tables)
        yield client
        client.portal.call(close_db_engine)

    realtime_hub.reset()
    get_settings.cache_clear()


def _create_family(client: TestClient, email: str) -> dict[str, Any]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Parent@12345", "full_name": "Mẹ Bống SSE"},
    )
    assert reg.status_code == 201, reg.text
    tokens = reg.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    child = client.post(
        "/api/v1/children",
        headers=headers,
        json={"name": "Bé Bống", "age": 4, "default_mode": "miniquiz", "daily_limit_minutes": 30},
    ).json()
    sim = client.post(
        "/api/v1/devices/simulator",
        headers=headers,
        json={"name": "Robot SSE", "child_id": child["id"]},
    ).json()
    return {"headers": headers, "child": child, "device": sim["device"], "device_token": sim["device_token"]}


@pytest.mark.asyncio
async def test_gemini_sse_wire_parser_splits_tags_and_captures_final_function_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies real SSE `:streamGenerateContent?alt=sse` parsing with split tags and end-of-stream functionCall."""
    sse_events = [
        {"candidates": [{"content": {"parts": [{"text": "[transcript: Ba cộng "}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "hai bằng mấy?] [emo"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "tion:encouraging] Giỏi lắm bé ơi! "}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "Ba cộng hai bằng năm nè."}]}}]},
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "edu_award_star",
                                    "args": {"stars": 3, "reason": "Trả lời siêu nhanh"},
                                }
                            },
                            {
                                "functionCall": {
                                    "name": "edu_record_vocabulary",
                                    "args": {"word": "Five", "meaning_vi": "Số năm", "language": "en"},
                                }
                            },
                        ]
                    }
                }
            ]
        },
    ]
    sse_body = "".join(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n" for ev in sse_events).encode("utf-8")

    captured_url: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_url.append(str(request.url))
        return httpx.Response(200, content=sse_body, headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(_handler)
    mock_client = httpx.AsyncClient(transport=transport)
    monkeypatch.setattr(gemini_direct, "_get_gemini_http_client", lambda _timeout=25.0: mock_client)

    provider = GeminiDirectAudioProvider(api_key="test-key", model="gemini-2.5-flash")
    chunks: list[LLMStreamChunk] = []
    async for ch in provider.generate_from_audio_stream(
        system_prompt="Be friendly",
        wav_bytes=b"RIFF....WAVE",
        history=[],
    ):
        chunks.append(ch)
    await mock_client.aclose()

    assert len(captured_url) == 1
    assert ":streamGenerateContent" in captured_url[0]
    assert "alt=sse" in captured_url[0]

    full_text = "".join(c.text_delta for c in chunks).strip()
    transcripts = [c.transcript for c in chunks if c.transcript]
    emotions = [c.emotion for c in chunks if c.emotion]
    tools = [tc for c in chunks for tc in c.tool_calls]

    assert transcripts == ["Ba cộng hai bằng mấy?"]
    assert "encouraging" in emotions
    assert full_text == "Giỏi lắm bé ơi! Ba cộng hai bằng năm nè."
    assert [t.name for t in tools] == ["edu_award_star", "edu_record_vocabulary"]
    assert tools[0].arguments["stars"] == 3


def test_sse_streams_sentence_one_before_completion_and_executes_late_mcp_tools(
    sse_test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sentence 1 TTS audio must arrive BEFORE SSE finishes while late functionCalls still persist to DB."""
    fam = _create_family(sse_test_client, "sse_stream_ok@example.com")
    tts = _RecordingTTS()

    class _DelayedTwoSentenceSSELLM(LLMProvider):
        async def generate(self, **kwargs: Any) -> LLMResponse:
            raise AssertionError("Streaming path must use generate_stream(), not generate()")

        async def generate_stream(self, **kwargs: Any) -> AsyncIterator[LLMStreamChunk]:
            yield LLMStreamChunk(text_delta="Chào Bé Bống dễ thương! ", emotion="happy")
            # Simulate LLM taking 350ms to finish generating sentence 2 and final MCP tool calls
            await asyncio.sleep(0.35)
            yield LLMStreamChunk(text_delta="Hôm nay mình cùng đếm sao trên trời nhé.")
            yield LLMStreamChunk(
                tool_calls=[
                    ToolCallRequest(name="edu_award_star", arguments={"stars": 3, "reason": "Chăm ngoan"}),
                    ToolCallRequest(name="edu_record_vocabulary", arguments={"word": "Star", "meaning_vi": "Ngôi sao", "language": "en"}),
                ],
                done=True,
            )

    async def _bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=_DelayedTwoSentenceSSELLM(),
            tts=tts,
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _bundle)

    with sse_test_client.websocket_connect(f"/ws/device?token={fam['device_token']}") as ws:
        ws.send_json({"type": "hello", "version": 1, "client_type": "web_simulator"})
        assert ws.receive_json()["type"] == "hello"

        t0 = time.perf_counter()
        ws.send_json({"type": "text_input", "text": "Chào bạn robot!"})

        first_sentence_elapsed_ms: int | None = None
        events: list[dict[str, Any]] = []
        binary_count = 0

        for _ in range(80):
            msg = ws.receive()
            if msg.get("bytes"):
                binary_count += 1
                continue
            if msg.get("text"):
                ev = json.loads(msg["text"])
                events.append(ev)
                if ev.get("type") == "tts" and ev.get("state") == "sentence_start" and ev.get("sentence_index") == 0:
                    first_sentence_elapsed_ms = int((time.perf_counter() - t0) * 1000)
                if ev.get("type") == "tts" and ev.get("state") == "stop":
                    break

        # Sentence 1 MUST have arrived BEFORE the 350ms delay of Sentence 2 completed!
        assert first_sentence_elapsed_ms is not None
        assert first_sentence_elapsed_ms < 280, f"Expected pipelined TTFA < 280ms, got {first_sentence_elapsed_ms}ms"
        assert binary_count >= 2
        assert len(tts.spoken_sentences) == 2

        # End-of-stream MCP tool calls MUST have executed and persisted stars + vocabulary
        assert any(
            e.get("type") == "mcp" and e.get("payload", {}).get("params", {}).get("name") == "self.play_sfx"
            for e in events
        )
        report = sse_test_client.get(f"/api/v1/reports/children/{fam['child']['id']}", headers=fam["headers"]).json()
        assert report["total_stars"] == 3
        assert any(v["word"] == "Star" for v in report["recent_vocabulary"])


def test_sse_per_sentence_output_guardrail_blocks_unsafe_sentence_mid_stream(
    sse_test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If Sentence 2 from LLM violates Output Guardrails, it MUST NEVER reach TTS and must alert parents."""
    fam = _create_family(sse_test_client, "sse_guard_mid@example.com")
    tts = _RecordingTTS()

    class _UnsafeMidStreamLLM(LLMProvider):
        async def generate(self, **kwargs: Any) -> LLMResponse:
            raise AssertionError("Expected generate_stream()")

        async def generate_stream(self, **kwargs: Any) -> AsyncIterator[LLMStreamChunk]:
            yield LLMStreamChunk(text_delta="Chào bé yêu nhé! ", emotion="happy")
            await asyncio.sleep(0.05)
            yield LLMStreamChunk(text_delta="Đêm nay có con ma kinh dị đẫm máu trong rừng tối.", done=True)

    async def _bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=_UnsafeMidStreamLLM(),
            tts=tts,
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _bundle)

    with sse_test_client.websocket_connect(f"/ws/device?token={fam['device_token']}") as ws:
        ws.send_json({"type": "hello", "version": 1, "client_type": "web_simulator"})
        assert ws.receive_json()["type"] == "hello"

        ws.send_json({"type": "text_input", "text": "Kể chuyện cho con nghe đi"})
        llm_events: list[dict[str, Any]] = []
        for _ in range(80):
            msg = ws.receive()
            if msg.get("text"):
                ev = json.loads(msg["text"])
                if ev.get("type") == "llm":
                    llm_events.append(ev)
                if ev.get("type") == "tts" and ev.get("state") == "stop":
                    # Wait until safe redirect reply finishes if safe redirect arrived after abort
                    if llm_events:
                        break

        # The scary sentence MUST NEVER have been sent to TTS!
        assert all("con ma" not in s.lower() and "đẫm máu" not in s.lower() for s in tts.spoken_sentences)
        assert any("chủ đề vui" in e.get("text", "").lower() or "kể chuyện" in e.get("text", "").lower() for e in llm_events)

        alerts = sse_test_client.get("/api/v1/safety/alerts", headers=fam["headers"]).json()
        assert any(a["alert_type"] == "safety_flag" for a in alerts)
