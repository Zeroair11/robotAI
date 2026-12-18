from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Base, close_db_engine, get_engine, get_session_factory, init_db_engine
from app.core.redis import InMemoryRedis, set_redis_client
from app.core.seed import seed_initial_admin
from app.gateway import device_gateway
from app.gateway.hub import realtime_hub
from app.main import create_app
from app.providers.base import ASRProvider, ASRResult, LLMProvider, LLMResponse, ToolCallRequest, TTSProvider, TTSResult
from app.providers.factory import ProviderBundle


class _E2EASR(ASRProvider):
    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        return ASRResult(text="Vì sao cầu vồng có bảy màu?", language=language)


class _E2ELLM(LLMProvider):
    def __init__(self) -> None:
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
        return LLMResponse(
            text="Khi ánh nắng mặt trời đi qua giọt mưa nhỏ xíu, ánh sáng tách ra thành 7 màu cầu vồng tuyệt đẹp đó Bé Bống ơi!",
            transcript=user_text,
            emotion="curious",
            tool_calls=[
                ToolCallRequest(name="edu_award_star", arguments={"stars": 1, "reason": "Đặt câu hỏi khám phá hay"}),
                ToolCallRequest(
                    name="edu_record_vocabulary",
                    arguments={"word": "Rainbow", "meaning_vi": "Cầu vồng", "language": "en"},
                ),
            ],
        )


class _E2ETTS(TTSProvider):
    async def synthesize(self, text: str, *, voice: str, rate: str = "-10%") -> TTSResult:
        return TTSResult(audio_bytes=(b"\x08\x00" * 960), audio_format="pcm16", provider="e2e_tts")


def _recv_until(ws, predicate, *, limit: int = 25) -> list[dict]:
    items: list[dict] = []
    for _ in range(limit):
        msg = ws.receive()
        if msg.get("text"):
            parsed = json.loads(msg["text"])
            items.append(parsed)
            if predicate(parsed):
                return items
    return items


def test_e2e_complete_family_journey_and_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Phase 6 Full End-to-End Journey:
      1. Seeded Admin login verified.
      2. Register 2 independent parent users (User A & User B).
      3. User A creates a 4-year-old child (age_group 4-5) & provisions Simulator device.
      4. User A & User B connect to /ws/parent; User A's simulator connects to /ws/device.
      5. Educational turn -> Live Transcript on User A /ws/parent + stars & vocab saved.
      6. Sensitive/scary turn with PII -> blocked by Guardrails, PII masked, live safety_alert sent.
      7. User A sends Parent Broadcast -> streamed to robot + logged in Live Transcript.
      8. User A sends Instant Sleep -> cancels speech + MCP self.sleep + robot enters sleepy.
      9. Verify /safety/conversations, /safety/alerts, /reports/children/{id} for User A,
         and verify User B sees ZERO data from User A across all REST & WS endpoints.
    """
    db_path = tmp_path / "e2e_journey.db"
    ota_dir = tmp_path / "ota_bins"
    ota_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("OTA_STORAGE_DIR", str(ota_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "e2e-test-gemini-key")
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@edubot.local")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Admin@EduBot2026!")

    get_settings.cache_clear()
    settings = get_settings()
    init_db_engine(settings.database_url)
    set_redis_client(InMemoryRedis())
    realtime_hub.reset()

    e2e_llm = _E2ELLM()

    async def _fake_bundle(_db, _user_id):
        return ProviderBundle(
            asr=_E2EASR(),
            llm=e2e_llm,
            tts=_E2ETTS(),
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _fake_bundle)
    app = create_app(use_lifespan=False)

    with TestClient(app) as client:
        async def _bootstrap():
            async with get_engine().begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with get_session_factory()() as session:
                await seed_initial_admin(session, settings)

        client.portal.call(_bootstrap)

        # 1. Admin seed login
        admin_login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@edubot.local", "password": "Admin@EduBot2026!"},
        )
        assert admin_login.status_code == 200
        assert admin_login.json()["user"]["role"] == "ADMIN"

        # 2. Register User A & User B
        user_a = client.post(
            "/api/v1/auth/register",
            json={"email": "e2e_user_a@example.com", "password": "Parent@12345", "full_name": "Mẹ Bé Bống"},
        ).json()
        user_b = client.post(
            "/api/v1/auth/register",
            json={"email": "e2e_user_b@example.com", "password": "Parent@12345", "full_name": "Ba Bé Bin"},
        ).json()
        headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
        headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

        # 3. User A creates 4-year-old child & Simulator device
        child_a = client.post(
            "/api/v1/children",
            headers=headers_a,
            json={
                "name": "Bé Bống",
                "age": 4,
                "interests": ["cầu vồng", "thỏ trắng"],
                "default_mode": "curiosity",
                "daily_limit_minutes": 30,
                "quiet_hours": {"enabled": False, "start": "21:00", "end": "07:00", "timezone": "UTC"},
            },
        ).json()
        assert child_a["age_group"] == "4-5"

        sim_a = client.post(
            "/api/v1/devices/simulator",
            headers=headers_a,
            json={"name": "EduBot Bống", "child_id": child_a["id"]},
        ).json()
        device_a_id = sim_a["device"]["id"]

        # 4-8. Real-time WebSocket journey
        with (
            client.websocket_connect(f"/ws/parent?token={user_a['access_token']}") as parent_a_ws,
            client.websocket_connect(f"/ws/parent?token={user_b['access_token']}") as parent_b_ws,
            client.websocket_connect(f"/ws/device?token={sim_a['device_token']}") as dev_a_ws,
        ):
            snap_a = parent_a_ws.receive_json()
            snap_b = parent_b_ws.receive_json()
            assert len(snap_a["devices"]) == 1
            assert snap_b["devices"] == []

            # Handshake simulator
            dev_a_ws.send_json(
                {
                    "type": "hello",
                    "version": 1,
                    "client_type": "web_simulator",
                    "audio_params": {"format": "pcm", "sample_rate": 16000, "channels": 1, "frame_duration": 60},
                }
            )
            assert dev_a_ws.receive_json()["type"] == "hello"

            # Educational turn
            dev_a_ws.send_json({"type": "text_input", "text": "Vì sao cầu vồng có bảy màu?"})
            _recv_until(dev_a_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop")
            pa_turns = _recv_until(
                parent_a_ws, lambda m: m.get("type") == "transcript_turn" and m.get("role") == "assistant"
            )
            assert any(m.get("role") == "child" and "cầu vồng" in m.get("text", "") for m in pa_turns)
            assert any(m.get("role") == "assistant" for m in pa_turns)

            # Sensitive/scary turn with PII -> blocked without calling LLM
            calls_before = len(e2e_llm.calls)
            dev_a_ws.send_json(
                {"type": "text_input", "text": "Kể chuyện con ma kinh dị đi, gọi mẹ 0987654321"}
            )
            _recv_until(dev_a_ws, lambda m: m.get("type") == "tts" and m.get("state") == "stop")
            assert len(e2e_llm.calls) == calls_before
            pa_alerts = _recv_until(parent_a_ws, lambda m: m.get("type") == "safety_alert")
            assert any(m.get("alert_type") == "safety_flag" for m in pa_alerts)

            # Parent Broadcast
            parent_a_ws.send_json(
                {
                    "type": "parent_broadcast",
                    "device_id": device_a_id,
                    "message": "Bống ơi, 5 phút nữa đi tắm nhé, mẹ yêu con!",
                }
            )
            _recv_until(
                dev_a_ws,
                lambda m: m.get("type") == "tts" and m.get("state") == "stop" and m.get("is_broadcast") is True,
            )
            bc_events = _recv_until(
                parent_a_ws,
                lambda m: m.get("type") == "transcript_turn" and m.get("role") == "parent_broadcast",
            )
            assert any("đi tắm" in m.get("text", "") for m in bc_events)

            # Instant Sleep
            parent_a_ws.send_json({"type": "instant_sleep", "device_id": device_a_id})
            _recv_until(
                dev_a_ws,
                lambda m: m.get("type") == "mcp" and m.get("payload", {}).get("params", {}).get("name") == "self.sleep",
            )
            sleep_evts = _recv_until(
                parent_a_ws, lambda m: m.get("type") == "device_state" and m.get("status") == "sleeping"
            )
            assert any(m.get("emotion") == "sleepy" for m in sleep_evts if m.get("type") == "device_state")

            # Verify User B received ZERO cross-family events & cannot command Device A
            parent_b_ws.send_json({"type": "instant_sleep", "device_id": device_a_id})
            ack_b = parent_b_ws.receive_json()
            assert ack_b["type"] == "command_ack"
            assert ack_b["status"] == "not_found"

        # 9. Verify persisted Safety logs & Learning Report for User A (and strict isolation for User B)
        convs_a = client.get(
            "/api/v1/safety/conversations",
            headers=headers_a,
            params={"child_id": child_a["id"], "safety_only": True},
        ).json()
        assert len(convs_a) == 1
        all_msgs = convs_a[0]["messages"]
        assert any(m["safety_flag"] is True and "[ĐÃ ẨN SĐT]" in m["content_masked"] for m in all_msgs)
        assert all("0987654321" not in m["content_masked"] for m in all_msgs)
        assert any(m["role"] == "parent_broadcast" for m in all_msgs)

        alerts_a = client.get("/api/v1/safety/alerts", headers=headers_a).json()
        assert len(alerts_a) >= 1

        report_a = client.get(f"/api/v1/reports/children/{child_a['id']}", headers=headers_a).json()
        assert report_a["total_stars"] == 1
        assert report_a["safety_incidents_count"] == 1
        assert any(v["word"] == "Rainbow" for v in report_a["recent_vocabulary"])

        # User B sees ZERO data from User A
        assert client.get("/api/v1/children", headers=headers_b).json() == []
        assert client.get("/api/v1/devices", headers=headers_b).json() == []
        assert client.get("/api/v1/safety/conversations", headers=headers_b).json() == []
        assert client.get("/api/v1/safety/alerts", headers=headers_b).json() == []
        assert client.get(f"/api/v1/reports/children/{child_a['id']}", headers=headers_b).status_code == 404

        client.portal.call(close_db_engine)

    realtime_hub.reset()
    get_settings.cache_clear()
