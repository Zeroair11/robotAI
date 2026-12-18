from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Base, close_db_engine, get_engine, get_session_factory, init_db_engine
from app.core.redis import InMemoryRedis, set_redis_client
from app.gateway import device_gateway
from app.gateway.hub import realtime_hub
from app.main import create_app
from app.providers.base import ASRProvider, ASRResult, LLMProvider, LLMResponse, ToolCallRequest, TTSProvider, TTSResult
from app.providers.factory import ProviderBundle


class _FakeASR(ASRProvider):
    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        return ASRResult(text="Hai cộng một bằng ba", language=language)


class _FakeLLM(LLMProvider):
    def __init__(self, *, slow_delay: float = 0.0) -> None:
        self.slow_delay = slow_delay
        self.calls: list[str] = []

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
        self.calls.append(user_text)
        if self.slow_delay > 0:
            await asyncio.sleep(self.slow_delay)
        return LLMResponse(
            text="Giỏi quá Bé Bống ơi! Hai cộng một bằng ba nè, bạn robot tặng bé một ngôi sao nhé!",
            transcript=user_text,
            emotion="happy",
            tool_calls=[
                ToolCallRequest(name="edu_award_star", arguments={"stars": 2, "reason": "Trả lời đúng phép cộng"}),
                ToolCallRequest(name="edu_record_vocabulary", arguments={"word": "Three", "meaning_vi": "Số ba", "language": "en"}),
            ],
        )


class _FakeTTS(TTSProvider):
    def __init__(self, *, chunk_count: int = 2) -> None:
        self.chunk_count = chunk_count

    async def synthesize(self, text: str, *, voice: str, rate: str = "-10%") -> TTSResult:
        # 1920 bytes per 60ms PCM16 frame
        return TTSResult(
            audio_bytes=(b"\x10\x00" * 960) * self.chunk_count,
            audio_format="pcm16",
            provider="fake_tts",
        )


def _recv_json_until(ws, predicate, *, max_messages: int = 20) -> list[dict]:
    collected: list[dict] = []
    for _ in range(max_messages):
        msg = ws.receive()
        if "text" in msg and msg["text"]:
            import json

            parsed = json.loads(msg["text"])
            collected.append(parsed)
            if predicate(parsed):
                return collected
    return collected


@pytest.fixture
def ws_test_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "ws_test.db"
    ota_dir = tmp_path / "ota_bins"
    ota_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("OTA_STORAGE_DIR", str(ota_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key-for-test")

    get_settings.cache_clear()
    settings = get_settings()
    init_db_engine(settings.database_url)
    redis = InMemoryRedis()
    set_redis_client(redis)
    realtime_hub.reset()

    app = create_app(use_lifespan=False)

    with TestClient(app) as client:
        # Initialize schema inside TestClient's active portal event loop
        async def _create_tables():
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        client.portal.call(_create_tables)
        yield {"client": client, "redis": redis, "app": app}
        client.portal.call(close_db_engine)

    realtime_hub.reset()
    get_settings.cache_clear()


def _setup_family(client: TestClient, email: str, name: str, child_name: str, age: int = 4) -> dict:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Parent@12345", "full_name": name},
    )
    assert reg.status_code == 201, reg.text
    tokens = reg.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    child = client.post(
        "/api/v1/children",
        headers=headers,
        json={
            "name": child_name,
            "age": age,
            "default_mode": "miniquiz",
            "daily_limit_minutes": 30,
            "quiet_hours": {"enabled": False, "start": "21:00", "end": "07:00", "timezone": "UTC"},
            "blocked_keywords": ["quái vật"],
        },
    ).json()

    sim = client.post(
        "/api/v1/devices/simulator",
        headers=headers,
        json={"name": f"Robot của {child_name}", "child_id": child["id"]},
    ).json()

    return {
        "user": tokens["user"],
        "access_token": tokens["access_token"],
        "headers": headers,
        "child": child,
        "device": sim["device"],
        "device_token": sim["device_token"],
    }


def test_ws_device_turn_mcp_guardrails_quota_and_barge_in(ws_test_client: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    client: TestClient = ws_test_client["client"]
    redis: InMemoryRedis = ws_test_client["redis"]
    fam = _setup_family(client, "ws_fam_a@example.com", "Mẹ Bống", "Bé Bống", age=4)

    fake_llm = _FakeLLM()
    fake_tts = _FakeTTS(chunk_count=2)

    async def _fake_bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=fake_llm,
            tts=fake_tts,
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _fake_bundle)

    with client.websocket_connect(f"/ws/device?token={fam['device_token']}") as dev_ws:
        # 1. Handshake (hello)
        dev_ws.send_json(
            {
                "type": "hello",
                "version": 1,
                "client_type": "web_simulator",
                "audio_params": {"format": "pcm", "sample_rate": 16000, "channels": 1, "frame_duration": 60},
            }
        )
        hello = dev_ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["child_profile"]["name"] == "Bé Bống"
        assert hello["child_profile"]["vad_silence_timeout_ms"] == 1400
        assert hello["child_profile"]["max_volume_percent"] == 75

        # 2. listen: start triggers chime SFX
        dev_ws.send_json({"type": "listen", "state": "start", "mode": "auto"})
        chime_msgs = _recv_json_until(dev_ws, lambda m: m.get("type") == "chime")
        assert any(m.get("sound") == "listen_start" for m in chime_msgs)

        # 3. Normal educational turn -> triggers LLM, MCP award_star/vocab, and TTS audio
        dev_ws.send_json({"type": "text_input", "text": "Hai cộng một bằng mấy vậy robot?"})
        turn_msgs = _recv_json_until(dev_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop")
        types = [m.get("type") for m in turn_msgs]
        assert "stt" in types
        assert "llm" in types
        assert "mcp" in types
        assert any(
            m.get("type") == "mcp" and m["payload"]["params"]["name"] == "self.play_sfx"
            for m in turn_msgs
        )

        # Verify stars & vocabulary persisted in Learning Report API
        report = client.get(f"/api/v1/reports/children/{fam['child']['id']}", headers=fam["headers"]).json()
        assert report["total_stars"] == 2
        assert any(v["word"] == "Three" for v in report["recent_vocabulary"])

        # 4. Guardrail blocks scary content + masks PII without calling LLM
        llm_calls_before = len(fake_llm.calls)
        dev_ws.send_json(
            {"type": "text_input", "text": "Kể chuyện con ma kinh dị đi, số mẹ là 0912345678"}
        )
        guard_msgs = _recv_json_until(dev_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop")
        assert len(fake_llm.calls) == llm_calls_before  # LLM was NOT invoked!
        stt_msg = next(m for m in guard_msgs if m.get("type") == "stt")
        assert "0912345678" not in stt_msg["text"]
        assert "[ĐÃ ẨN SĐT]" in stt_msg["text"]

        alerts = client.get("/api/v1/safety/alerts", headers=fam["headers"]).json()
        assert any(a["alert_type"] == "safety_flag" for a in alerts)

        # 5. Barge-in (`abort`) immediately cancels a slow in-flight LLM task and sends tts: stop
        fake_llm.slow_delay = 2.0
        dev_ws.send_json({"type": "text_input", "text": "Kể cho con nghe một câu chuyện dài nhé"})
        # Receive stt first, then immediately abort before slow LLM completes
        _recv_json_until(dev_ws, lambda m: m.get("type") == "stt")
        dev_ws.send_json({"type": "abort", "reason": "ptt_pressed"})
        abort_msgs = _recv_json_until(
            dev_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop"
        )
        assert any(m.get("reason") == "ptt_pressed" for m in abort_msgs)
        fake_llm.slow_delay = 0.0

        # 6. Daily Quota Exceeded -> forces robot into sleepy mode + MCP self.sleep without LLM
        from app.education.analytics import EducationAnalytics

        quota_key = EducationAnalytics._quota_key(fam["child"]["id"])
        client.portal.call(redis.set, quota_key, str(35 * 60))

        llm_calls_before_quota = len(fake_llm.calls)
        dev_ws.send_json({"type": "text_input", "text": "Chơi tiếp đi bạn robot!"})
        quota_msgs = _recv_json_until(
            dev_ws,
            lambda m: m.get("type") == "mcp" and m.get("payload", {}).get("params", {}).get("name") == "self.sleep",
        )
        assert len(fake_llm.calls) == llm_calls_before_quota
        assert any(m.get("type") == "system_notice" and m.get("code") == "QUOTA_EXCEEDED" for m in quota_msgs)
        assert any(m.get("type") == "llm" and m.get("emotion") == "sleepy" for m in quota_msgs)


def test_ws_parent_live_transcript_broadcast_instant_sleep_and_isolation(
    ws_test_client: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    client: TestClient = ws_test_client["client"]
    fam_a = _setup_family(client, "parent_a_ws@example.com", "Ba Bống A", "Bé Bống", age=4)
    fam_b = _setup_family(client, "parent_b_ws@example.com", "Mẹ Tít B", "Bé Tít", age=5)

    async def _fake_bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=_FakeLLM(),
            tts=_FakeTTS(chunk_count=1),
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _fake_bundle)

    with (
        client.websocket_connect(f"/ws/parent?token={fam_a['access_token']}") as parent_a_ws,
        client.websocket_connect(f"/ws/parent?token={fam_b['access_token']}") as parent_b_ws,
        client.websocket_connect(f"/ws/device?token={fam_a['device_token']}") as dev_a_ws,
    ):
        # Initial snapshots strictly scoped per user_id
        snap_a = parent_a_ws.receive_json()
        snap_b = parent_b_ws.receive_json()
        assert snap_a["type"] == "snapshot"
        assert len(snap_a["devices"]) == 1
        assert snap_a["devices"][0]["device_id"] == fam_a["device"]["id"]

        assert snap_b["type"] == "snapshot"
        assert all(d["device_id"] != fam_a["device"]["id"] for d in snap_b["devices"])

        # Child speaks on Device A -> Parent A receives live transcript_turn
        dev_a_ws.send_json({"type": "text_input", "text": "Vì sao bầu trời màu xanh?"})
        _recv_json_until(dev_a_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop")

        parent_a_events = _recv_json_until(
            parent_a_ws,
            lambda m: m.get("type") == "transcript_turn" and m.get("role") == "assistant",
        )
        assert any(
            m.get("type") == "transcript_turn" and m.get("role") == "child" and "bầu trời" in m.get("text", "")
            for m in parent_a_events
        )
        assert any(
            m.get("type") == "transcript_turn" and m.get("role") == "assistant"
            for m in parent_a_events
        )

        # Parent B tries to hijack Device A via broadcast -> rejected (`not_found`), ZERO cross-user events
        parent_b_ws.send_json(
            {
                "type": "parent_broadcast",
                "device_id": fam_a["device"]["id"],
                "message": "Tin nhắn trái phép",
            }
        )
        ack_b = parent_b_ws.receive_json()
        assert ack_b["type"] == "command_ack"
        assert ack_b["status"] == "not_found"

        # Parent A sends Parent Broadcast -> delivered to Device A + logged on Parent A transcript
        parent_a_ws.send_json(
            {
                "type": "parent_broadcast",
                "device_id": fam_a["device"]["id"],
                "message": "Bống ơi, 5 phút nữa đi tắm nhé, mẹ yêu con!",
            }
        )
        ack_a_msgs = _recv_json_until(
            parent_a_ws,
            lambda m: m.get("type") == "transcript_turn" and m.get("role") == "parent_broadcast",
        )
        assert any(
            m.get("type") == "transcript_turn" and "đi tắm" in m.get("text", "")
            for m in ack_a_msgs
        )

        dev_broadcast_msgs = _recv_json_until(
            dev_a_ws,
            lambda m: m.get("type") == "tts" and m.get("state") == "stop" and m.get("is_broadcast") is True,
        )
        assert any(
            m.get("type") == "tts" and m.get("state") == "start" and m.get("is_broadcast") is True
            for m in dev_broadcast_msgs
        )

        # Parent A triggers Instant Sleep -> cancels any active speech & sends MCP self.sleep
        parent_a_ws.send_json(
            {"type": "instant_sleep", "device_id": fam_a["device"]["id"]}
        )
        sleep_dev_msgs = _recv_json_until(
            dev_a_ws,
            lambda m: m.get("type") == "mcp" and m.get("payload", {}).get("params", {}).get("name") == "self.sleep",
        )
        assert any(m.get("type") == "tts" and m.get("state") == "stop" for m in sleep_dev_msgs)

        sleep_parent_msgs = _recv_json_until(
            parent_a_ws,
            lambda m: m.get("type") == "device_state" and m.get("status") == "sleeping",
        )
        assert any(m.get("emotion") == "sleepy" for m in sleep_parent_msgs if m.get("type") == "device_state")


def test_simulator_streams_non_empty_mp3_audio_even_without_ffmpeg(
    ws_test_client: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Web Simulator must receive non-empty MP3 binary audio frames even when host lacks ffmpeg."""
    import json
    import shutil

    client: TestClient = ws_test_client["client"]
    fam = _setup_family(client, "sim_audio@example.com", "Mẹ Test Loa", "Bé Bống", age=4)

    fake_mp3_payload = b"ID3\x03\x00\x00\x00\x00\x00\x00" + (b"\xff\xfb\x90\x00" * 1200)

    class _Mp3TTS(TTSProvider):
        async def synthesize(self, text: str, *, voice: str, rate: str = "-10%") -> TTSResult:
            return TTSResult(audio_bytes=fake_mp3_payload, audio_format="mp3", provider="edge_tts")

    async def _bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=_FakeLLM(),
            tts=_Mp3TTS(),
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _bundle)
    monkeypatch.setattr(shutil, "which", lambda _cmd: None)  # Simulate Windows host with NO ffmpeg

    with client.websocket_connect(f"/ws/device?token={fam['device_token']}") as dev_ws:
        dev_ws.send_json(
            {
                "type": "hello",
                "version": 1,
                "client_type": "web_simulator",
                "audio_params": {"format": "pcm", "sample_rate": 16000, "channels": 1, "frame_duration": 60},
            }
        )
        assert dev_ws.receive_json()["type"] == "hello"

        dev_ws.send_json({"type": "text_input", "text": "Chào bạn robot nhé!"})
        tts_start_msg = None
        sentence_starts: list[dict] = []
        sentence_ends: list[dict] = []
        received_binary = bytearray()

        for _ in range(60):
            msg = dev_ws.receive()
            if msg.get("bytes"):
                received_binary.extend(msg["bytes"])
            elif msg.get("text"):
                parsed = json.loads(msg["text"])
                if parsed.get("type") == "tts" and parsed.get("state") == "start":
                    tts_start_msg = parsed
                elif parsed.get("type") == "tts" and parsed.get("state") == "sentence_start":
                    sentence_starts.append(parsed)
                elif parsed.get("type") == "tts" and parsed.get("state") == "sentence_end":
                    sentence_ends.append(parsed)
                elif parsed.get("type") == "tts" and parsed.get("state") == "stop":
                    break

        assert tts_start_msg is not None
        assert tts_start_msg["audio_format"] == "mp3"
        assert tts_start_msg["audio_bytes"] == len(fake_mp3_payload)
        assert isinstance(tts_start_msg.get("ttfa_ms"), int)
        # _FakeLLM returns a 2-sentence reply -> pipelined as 2 sentence_start / sentence_end pairs!
        assert len(sentence_starts) == 2
        assert len(sentence_ends) == 2
        assert bytes(received_binary) == fake_mp3_payload * 2

