from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

VALID_MODES = {"storyteller", "wordplay", "curiosity", "miniquiz", "goodhabits"}
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _validate_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not EMAIL_RE.match(cleaned) or ".." in cleaned:
        raise ValueError("Địa chỉ email không hợp lệ.")
    return cleaned


# ------------------------------------------------------------------------------
# Auth Schemas
# ------------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return _validate_email(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return _validate_email(value)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    telegram_chat_id: str | None = None
    telegram_alerts_enabled: bool = False
    created_at: datetime


class AuthTokensResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


# ------------------------------------------------------------------------------
# Child Schemas
# ------------------------------------------------------------------------------
class QuietHoursSchema(BaseModel):
    enabled: bool = True
    start: str = "21:00"
    end: str = "07:00"
    timezone: str = "Asia/Ho_Chi_Minh"

    @field_validator("start", "end")
    @classmethod
    def validate_hhmm(cls, value: str) -> str:
        if not HHMM_RE.match(value):
            raise ValueError("Định dạng giờ phải là HH:MM (00:00 - 23:59)")
        return value


class ChildCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    age: int = Field(ge=2, le=7)
    avatar_color: str = Field(default="#6366F1", max_length=20)
    interests: list[str] = Field(default_factory=list, max_length=15)
    default_mode: str = Field(default="storyteller")
    daily_limit_minutes: int = Field(default=30, ge=5, le=120)
    quiet_hours: QuietHoursSchema = Field(default_factory=QuietHoursSchema)
    blocked_keywords: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("default_mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        if value not in VALID_MODES:
            raise ValueError(f"Chế độ học không hợp lệ. Hỗ trợ: {', '.join(sorted(VALID_MODES))}")
        return value


class ChildUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    age: int | None = Field(default=None, ge=2, le=7)
    avatar_color: str | None = Field(default=None, max_length=20)
    interests: list[str] | None = Field(default=None, max_length=15)
    default_mode: str | None = None
    daily_limit_minutes: int | None = Field(default=None, ge=5, le=120)
    quiet_hours: QuietHoursSchema | None = None
    blocked_keywords: list[str] | None = Field(default=None, max_length=50)

    @field_validator("default_mode")
    @classmethod
    def validate_mode(cls, value: str | None) -> str | None:
        if value is not None and value not in VALID_MODES:
            raise ValueError(f"Chế độ học không hợp lệ. Hỗ trợ: {', '.join(sorted(VALID_MODES))}")
        return value


class ChildResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    name: str
    age: int
    age_group: str
    avatar_color: str
    interests: list[str]
    default_mode: str
    daily_limit_minutes: int
    quiet_hours: dict
    blocked_keywords: list[str]
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------------------
# Device Schemas
# ------------------------------------------------------------------------------
class DeviceActivateRequest(BaseModel):
    activation_code: str = Field(pattern=r"^\d{6}$")
    name: str = Field(default="EduBot của bé", min_length=1, max_length=80)
    child_id: UUID | None = None


class DeviceSimulatorCreateRequest(BaseModel):
    name: str = Field(default="Web Voice Simulator", min_length=1, max_length=80)
    child_id: UUID | None = None


class DeviceUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    child_id: UUID | None = None
    volume_percent: int | None = Field(default=None, ge=0, le=75)
    current_mode: str | None = None

    @field_validator("current_mode")
    @classmethod
    def validate_mode(cls, value: str | None) -> str | None:
        if value is not None and value not in VALID_MODES:
            raise ValueError(f"Chế độ học không hợp lệ. Hỗ trợ: {', '.join(sorted(VALID_MODES))}")
        return value


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None
    child_id: UUID | None
    mac_address: str
    name: str
    chip_model: str
    board_profile: str
    firmware_version: str
    is_activated: bool
    is_simulator: bool
    volume_percent: int
    current_mode: str
    status: str
    emotion: str
    battery_percent: int
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SimulatorDeviceResponse(BaseModel):
    device: DeviceResponse
    device_token: str
    ws_url: str


# ------------------------------------------------------------------------------
# Provider Config Schemas
# ------------------------------------------------------------------------------
class ProviderConfigUpdate(BaseModel):
    asr_provider: Literal["gemini_direct_audio", "deepgram", "openai_whisper"] | None = None
    llm_provider: Literal["gemini", "openai"] | None = None
    llm_model: str | None = Field(default=None, min_length=2, max_length=64)
    tts_provider: Literal["edge_tts", "elevenlabs", "openai_tts"] | None = None
    tts_voice: str | None = Field(default=None, min_length=2, max_length=64)
    speech_rate: str | None = Field(default=None, pattern=r"^[+-]?\d{1,2}%$")
    gemini_api_key: str | None = None
    deepgram_api_key: str | None = None
    openai_api_key: str | None = None
    elevenlabs_api_key: str | None = None


class ProviderConfigResponse(BaseModel):
    id: UUID | None = None
    user_id: UUID
    asr_provider: str
    llm_provider: str
    llm_model: str
    tts_provider: str
    tts_voice: str
    speech_rate: str
    masked_keys: dict[str, str | None]
    ai_ready: bool
    updated_at: datetime | None = None


# ------------------------------------------------------------------------------
# Safety, Conversations & Alerts Schemas
# ------------------------------------------------------------------------------
class SafetySettingsUpdate(BaseModel):
    daily_limit_minutes: int | None = Field(default=None, ge=5, le=120)
    quiet_hours: QuietHoursSchema | None = None
    blocked_keywords: list[str] | None = Field(default=None, max_length=50)


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content_masked: str
    safety_flag: bool
    safety_reason: str | None
    mood_tag: str | None
    latency_ms: int | None
    created_at: datetime


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    child_id: UUID
    device_id: UUID | None
    mode: str
    duration_seconds: int
    started_at: datetime
    ended_at: datetime | None
    messages: list[MessageResponse] = Field(default_factory=list)


class ParentAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    child_id: UUID | None
    device_id: UUID | None
    alert_type: str
    severity: str
    message: str
    is_read: bool
    created_at: datetime


# ------------------------------------------------------------------------------
# Reports Schemas
# ------------------------------------------------------------------------------
class ModeSkillSummary(BaseModel):
    mode: str
    stars_earned: int
    sessions_count: int
    total_minutes: int


class VocabularyItem(BaseModel):
    word: str
    meaning_vi: str = ""
    language: str = "vi"
    learned_at: str | None = None


class ChildReportResponse(BaseModel):
    child_id: UUID
    child_name: str
    age: int
    age_group: str
    total_stars: int
    total_sessions: int
    total_minutes: int
    safety_incidents_count: int
    skills_by_mode: list[ModeSkillSummary]
    recent_vocabulary: list[VocabularyItem]
    weekly_summary: str


# ------------------------------------------------------------------------------
# OTA Schemas (Xiaozhi-Compatible)
# ------------------------------------------------------------------------------
class OTACheckRequest(BaseModel):
    mac_address: str = Field(min_length=11, max_length=32)
    chip_model: str = Field(default="esp32s3", max_length=32)
    board_profile: str = Field(default="esp32s3-n16r8", max_length=48)
    firmware_version: str = Field(default="1.0.0", max_length=32)
    flash_size_mb: int = Field(default=16, ge=4, le=64)
    psram_size_mb: int = Field(default=8, ge=0, le=32)

    @field_validator("mac_address")
    @classmethod
    def normalize_mac(cls, value: str) -> str:
        cleaned = value.strip().upper().replace("-", ":")
        if not MAC_RE.match(cleaned):
            raise ValueError("Địa chỉ MAC không hợp lệ (định dạng AA:BB:CC:DD:EE:FF)")
        return cleaned


class OTAReleaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: str
    board_profile: str
    chip_model: str
    release_type: str
    filename: str
    file_size_bytes: int
    checksum_sha256: str
    is_active: bool
    release_notes: str
    download_url: str = ""
    created_at: datetime


# ------------------------------------------------------------------------------
# Telegram Notification Schemas
# ------------------------------------------------------------------------------
class TelegramConfigUpdate(BaseModel):
    telegram_chat_id: str | None = Field(default=None, max_length=64)
    telegram_alerts_enabled: bool | None = None

    @field_validator("telegram_chat_id")
    @classmethod
    def clean_chat_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class TelegramConfigResponse(BaseModel):
    telegram_chat_id: str | None = None
    telegram_alerts_enabled: bool = False
    bot_token_configured: bool = False


class TelegramSendResponse(BaseModel):
    sent: bool
    configured: bool
    message: str


# ------------------------------------------------------------------------------
# Interactive NFC / RFID Learning Card Schemas
# ------------------------------------------------------------------------------
VALID_NFC_CATEGORIES = {"ANIMAL", "LETTER", "STORY", "HABIT"}


class NfcCardCreate(BaseModel):
    uid: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    category: Literal["ANIMAL", "LETTER", "STORY", "HABIT"] = "ANIMAL"
    prompt_hint: str = Field(default="", max_length=600)
    sfx_id: str | None = Field(default=None, max_length=32)

    @field_validator("uid")
    @classmethod
    def normalize_uid(cls, value: str) -> str:
        cleaned = value.strip().upper().replace(" ", "")
        if len(cleaned) < 2:
            raise ValueError("UID thẻ NFC không hợp lệ.")
        return cleaned


class NfcCardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    uid: str
    title: str
    category: str
    prompt_hint: str
    sfx_id: str | None = None
    created_at: datetime
