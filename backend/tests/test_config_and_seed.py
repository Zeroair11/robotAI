from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.core.seed import seed_initial_admin
from app.models.orm import User


@pytest.mark.asyncio
async def test_unified_yaml_config_and_boot_without_gemini_key(test_env: dict) -> None:
    client = test_env["client"]
    settings = test_env["settings"]

    # Unified YAML parameters loaded properly
    assert settings.system.protocol.version == 1
    assert settings.system.protocol.audio_format == "opus"
    assert settings.system.protocol.sample_rate == 16000
    assert settings.system.protocol.channels == 1
    assert settings.system.protocol.frame_duration_ms == 60
    assert settings.system.vad_presets.age_2_3.silence_timeout_ms == 1800
    assert settings.system.vad_presets.age_4_5.silence_timeout_ms == 1400
    assert settings.system.vad_presets.age_6_7.silence_timeout_ms == 1000
    assert settings.system.education_defaults.daily_limit_minutes == 30
    assert settings.system.education_defaults.max_output_tokens == 180
    assert settings.system.education_defaults.default_speech_rate == "-10%"
    assert settings.system.education_defaults.max_volume_percent == 75
    assert settings.system.rate_limits.api_requests_per_min == 120
    assert settings.system.rate_limits.voice_turns_per_min == 15
    assert settings.system.rate_limits.auth_attempts_per_min == 10
    assert settings.system.ai_defaults.mode == "gemini_direct_audio"
    assert settings.system.ai_defaults.llm_model == "gemini-2.5-flash"
    assert settings.system.ai_defaults.tts_provider == "edge_tts"
    assert settings.system.ai_defaults.tts_voice_vi == "vi-VN-HoaiMyNeural"

    # Server boots cleanly without GEMINI_API_KEY
    health = await client.get("/api/v1/system/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["ai_key_configured_in_env"] is False

    pub = await client.get("/api/v1/system/public-config")
    assert pub.status_code == 200
    body = pub.json()
    assert body["success"] is True
    assert body["data"]["protocol"]["frame_duration_ms"] == 60
    assert body["data"]["education_defaults"]["max_volume_percent"] == 75
    assert "jwt_secret" not in str(body).lower()
    assert "fernet_key" not in str(body).lower()


@pytest.mark.asyncio
async def test_idempotent_admin_seed_and_login(test_env: dict, db_session) -> None:
    client = test_env["client"]
    settings = test_env["settings"]

    # Run seed_initial_admin multiple times to prove idempotency
    admin1 = await seed_initial_admin(db_session, settings)
    admin2 = await seed_initial_admin(db_session, settings)
    admin3 = await seed_initial_admin(db_session, settings)

    assert admin1 is not None and admin2 is not None and admin3 is not None
    assert admin1.id == admin2.id == admin3.id
    assert admin1.role == "ADMIN"

    count_result = await db_session.execute(
        select(func.count(User.id)).where(User.email == settings.initial_admin_email)
    )
    assert count_result.scalar() == 1

    # Seeded admin can log in immediately
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={
            "email": settings.initial_admin_email,
            "password": settings.initial_admin_password,
        },
    )
    assert login_resp.status_code == 200
    data = login_resp.json()
    assert data["user"]["role"] == "ADMIN"
    assert data["access_token"]
