from __future__ import annotations

import asyncio
import json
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
from app.providers.base import ASRProvider, ASRResult, LLMProvider, LLMResponse, TTSProvider, TTSResult
from app.providers.factory import ProviderBundle
from app.services import telegram_service


class _FakeASR(ASRProvider):
    async def transcribe(self, wav_bytes: bytes, *, language: str = "vi") -> ASRResult:
        return ASRResult(text="Con quẹt thẻ", language=language)


class _FakeLLM(LLMProvider):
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
        return LLMResponse(
            text="Ồ, thẻ Con Voi kìa bé ơi! Tiếng Anh của con voi là Elephant nè!",
            transcript=user_text,
            emotion="happy",
        )


class _FakeTTS(TTSProvider):
    async def synthesize(self, text: str, *, voice: str, rate: str = "-10%") -> TTSResult:
        return TTSResult(
            audio_bytes=b"ID3\x03\x00\x00\x00" + (b"\xff\xfb\x90\x00" * 32),
            audio_format="mp3",
            provider="fake_tts",
        )


@pytest.fixture
def phase_c_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "phase_c.db"
    ota_dir = tmp_path / "ota_bins"
    ota_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("OTA_STORAGE_DIR", str(ota_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")

    get_settings.cache_clear()
    settings = get_settings()
    init_db_engine(settings.database_url)
    set_redis_client(InMemoryRedis())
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


def _register_family(client: TestClient, email: str, child_name: str) -> dict[str, Any]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Parent@12345", "full_name": f"Ba mẹ {child_name}"},
    )
    assert reg.status_code == 201, reg.text
    tokens = reg.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    child = client.post(
        "/api/v1/children",
        headers=headers,
        json={"name": child_name, "age": 4, "default_mode": "storyteller", "daily_limit_minutes": 30},
    ).json()
    sim = client.post(
        "/api/v1/devices/simulator",
        headers=headers,
        json={"name": f"Robot {child_name}", "child_id": child["id"]},
    ).json()
    return {
        "access_token": tokens["access_token"],
        "headers": headers,
        "child": child,
        "device": sim["device"],
        "device_token": sim["device_token"],
    }


def test_telegram_config_graceful_missing_token_and_mocked_push(
    phase_c_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fam_a = _register_family(phase_c_client, "tg_a@example.com", "Bé Bống")
    fam_b = _register_family(phase_c_client, "tg_b@example.com", "Bé Tít")

    # 1. Without TELEGRAM_BOT_TOKEN -> friendly guided message (HTTP 200, NOT 500)
    cfg = phase_c_client.get("/api/v1/monitor/telegram/config", headers=fam_a["headers"]).json()
    assert cfg["bot_token_configured"] is False
    assert cfg["telegram_alerts_enabled"] is False

    upd = phase_c_client.put(
        "/api/v1/monitor/telegram/config",
        headers=fam_a["headers"],
        json={"telegram_chat_id": "99887766", "telegram_alerts_enabled": True},
    )
    assert upd.status_code == 200
    assert upd.json()["telegram_chat_id"] == "99887766"
    assert upd.json()["telegram_alerts_enabled"] is True

    test_no_token = phase_c_client.post("/api/v1/monitor/telegram/test", headers=fam_a["headers"])
    assert test_no_token.status_code == 200
    assert test_no_token.json()["sent"] is False
    assert test_no_token.json()["configured"] is False
    assert "TELEGRAM_BOT_TOKEN" in test_no_token.json()["message"]

    # 2. With TELEGRAM_BOT_TOKEN configured + mocked Telegram API -> test & weekly report succeed
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:FAKE_TELEGRAM_TOKEN")
    get_settings.cache_clear()

    sent_payloads: list[dict[str, Any]] = []

    class _MockAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

        async def post(self, url: str, json: dict[str, Any]) -> httpx.Response:
            sent_payloads.append({"url": url, "json": json})
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(telegram_service.httpx, "AsyncClient", _MockAsyncClient)

    res_test = phase_c_client.post("/api/v1/monitor/telegram/test", headers=fam_a["headers"])
    assert res_test.status_code == 200
    assert res_test.json()["sent"] is True
    assert sent_payloads[-1]["json"]["chat_id"] == "99887766"
    assert "FAKE_TELEGRAM_TOKEN" in sent_payloads[-1]["url"]

    # Send child report to Telegram (User A allowed, User B blocked with 404)
    res_rep = phase_c_client.post(
        f"/api/v1/reports/children/{fam_a['child']['id']}/send-telegram",
        headers=fam_a["headers"],
    )
    assert res_rep.status_code == 200
    assert res_rep.json()["sent"] is True
    assert "Bé Bống" in sent_payloads[-1]["json"]["text"]

    res_cross = phase_c_client.post(
        f"/api/v1/reports/children/{fam_a['child']['id']}/send-telegram",
        headers=fam_b["headers"],
    )
    assert res_cross.status_code == 404


def test_nfc_crud_isolation_and_ws_swipe_end_to_end(
    phase_c_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fam_a = _register_family(phase_c_client, "nfc_a@example.com", "Bé Bống")
    fam_b = _register_family(phase_c_client, "nfc_b@example.com", "Bé Tít")

    # 1. Seed 4 sample NFC cards for User A (idempotent on 2nd call)
    seeded1 = phase_c_client.post("/api/v1/nfc-cards/seed-samples", headers=fam_a["headers"])
    assert seeded1.status_code == 201
    assert len(seeded1.json()) == 4
    seeded2 = phase_c_client.post("/api/v1/nfc-cards/seed-samples", headers=fam_a["headers"])
    assert len(seeded2.json()) == 4

    # 2. User B starts with 0 cards (strict isolation) and CAN register same UID independently
    list_b = phase_c_client.get("/api/v1/nfc-cards", headers=fam_b["headers"]).json()
    assert len(list_b) == 0

    card_a_id = seeded1.json()[0]["id"]
    del_cross = phase_c_client.delete(f"/api/v1/nfc-cards/{card_a_id}", headers=fam_b["headers"])
    assert del_cross.status_code == 404

    # User A duplicate UID -> 409 Conflict
    dup_a = phase_c_client.post(
        "/api/v1/nfc-cards",
        headers=fam_a["headers"],
        json={"uid": "04:A1:2B:01", "title": "Trùng UID", "category": "ANIMAL"},
    )
    assert dup_a.status_code == 409

    # User B can still add a custom card with different title
    custom_b = phase_c_client.post(
        "/api/v1/nfc-cards",
        headers=fam_b["headers"],
        json={"uid": "AA:BB:CC:DD", "title": "Khủng Long", "category": "ANIMAL", "sfx_id": "star"},
    )
    assert custom_b.status_code == 201

    # 3. WebSocket /ws/device NFC swipe flow + /ws/parent live transcript + cross-user UID isolation
    async def _bundle(_db, _user_id):
        return ProviderBundle(
            asr=_FakeASR(),
            llm=_FakeLLM(),
            tts=_FakeTTS(),
            direct_audio=True,
            tts_voice="vi-VN-HoaiMyNeural",
            speech_rate="-10%",
            ai_ready=True,
        )

    monkeypatch.setattr(device_gateway, "_resolve_provider_bundle", _bundle)

    with (
        phase_c_client.websocket_connect(f"/ws/parent?token={fam_a['access_token']}") as parent_a_ws,
        phase_c_client.websocket_connect(f"/ws/device?token={fam_a['device_token']}") as dev_a_ws,
        phase_c_client.websocket_connect(f"/ws/device?token={fam_b['device_token']}") as dev_b_ws,
    ):
        assert parent_a_ws.receive_json()["type"] == "snapshot"
        dev_a_ws.send_json({"type": "hello", "version": 1, "client_type": "web_simulator"})
        assert dev_a_ws.receive_json()["type"] == "hello"

        dev_b_ws.send_json({"type": "hello", "version": 1, "client_type": "web_simulator"})
        assert dev_b_ws.receive_json()["type"] == "hello"

        # User B swipes User A's UID `04:A1:2B:01` -> MUST be rejected (`NFC_CARD_UNKNOWN`)
        dev_b_ws.send_json({"type": "nfc", "uid": "04:A1:2B:01"})
        notice_b = dev_b_ws.receive_json()
        assert notice_b["type"] == "system_notice"
        assert notice_b["code"] == "NFC_CARD_UNKNOWN"

        # User A swipes `04:A1:2B:01` (Con Voi) -> nfc_ack + MCP play_sfx + LLM + TTS + Parent Live Transcript
        dev_a_ws.send_json({"type": "nfc", "uid": "04:A1:2B:01"})
        dev_events: list[dict[str, Any]] = []
        for _ in range(60):
            msg = dev_a_ws.receive()
            if msg.get("text"):
                ev = json.loads(msg["text"])
                dev_events.append(ev)
                if ev.get("type") == "tts" and ev.get("state") == "stop":
                    break

        assert any(e.get("type") == "nfc_ack" and e.get("title") == "Con Voi (Elephant)" for e in dev_events)
        assert any(
            e.get("type") == "mcp" and e.get("payload", {}).get("params", {}).get("name") == "self.play_sfx"
            for e in dev_events
        )
        assert any(e.get("type") == "llm" and "Elephant" in e.get("text", "") for e in dev_events)

        # Parent A receives live transcript_turn on /ws/parent
        parent_events: list[dict[str, Any]] = []
        for _ in range(20):
            ev = parent_a_ws.receive_json()
            parent_events.append(ev)
            if ev.get("type") == "transcript_turn" and ev.get("role") == "assistant":
                break
        assert any(e.get("type") == "transcript_turn" and "Elephant" in e.get("text", "") for e in parent_events)
