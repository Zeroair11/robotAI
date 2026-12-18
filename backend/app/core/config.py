from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCALHOST_URL_RE = re.compile(r"^(?:https?|wss?)://(?:localhost|127\.0\.0\.1)(?::\d+)?(?:/.*)?$", re.IGNORECASE)


def _resolve_default_config_path() -> str:
    env_path = os.getenv("SYSTEM_CONFIG_PATH")
    if env_path and Path(env_path).exists():
        return env_path
    candidates = [
        Path("/app/config/system.config.yaml"),
        Path(__file__).resolve().parents[3] / "config" / "system.config.yaml",
        Path.cwd() / "config" / "system.config.yaml",
        Path.cwd().parent / "config" / "system.config.yaml",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return str(candidates[1])


class ProtocolConfig(BaseModel):
    version: int = 1
    audio_format: str = "opus"
    sample_rate: int = 16000
    channels: int = 1
    frame_duration_ms: int = 60
    opus_bitrate_bps: int = 24000
    max_binary_frame_bytes: int = 4096
    heartbeat_interval_seconds: int = 30
    heartbeat_timeout_seconds: int = 90
    pairing_code_digits: int = 6
    pairing_code_ttl_seconds: int = 600
    ws_device_path: str = "/ws/device"
    ws_parent_path: str = "/ws/parent"
    ota_check_path: str = "/api/v1/ota/check"


class VADPreset(BaseModel):
    silence_timeout_ms: int
    speech_threshold: float = 0.5
    min_speech_ms: int = 250
    max_utterance_ms: int = 20000
    description: str = ""


class VADPresetsConfig(BaseModel):
    age_2_3: VADPreset = Field(default_factory=lambda: VADPreset(silence_timeout_ms=1800, speech_threshold=0.45))
    age_4_5: VADPreset = Field(default_factory=lambda: VADPreset(silence_timeout_ms=1400, speech_threshold=0.50))
    age_6_7: VADPreset = Field(default_factory=lambda: VADPreset(silence_timeout_ms=1000, speech_threshold=0.55))

    def for_age_group(self, age_group: str) -> VADPreset:
        if age_group == "2-3":
            return self.age_2_3
        if age_group == "6-7":
            return self.age_6_7
        return self.age_4_5


class QuietHoursDefault(BaseModel):
    enabled: bool = True
    start: str = "21:00"
    end: str = "07:00"
    timezone: str = "Asia/Ho_Chi_Minh"


class EducationModeMeta(BaseModel):
    id: str
    name_vi: str
    description_vi: str


class SafetyDefaults(BaseModel):
    pii_masking_enabled: bool = True
    block_violence: bool = True
    block_adult_content: bool = True
    block_horror_scary: bool = True
    block_profanity: bool = True
    negative_mood_alert_threshold: int = 2


class EducationDefaultsConfig(BaseModel):
    daily_limit_minutes: int = 30
    min_daily_limit_minutes: int = 5
    max_daily_limit_minutes: int = 120
    max_output_tokens: int = 180
    default_speech_rate: str = "-10%"
    max_volume_percent: int = 75
    default_volume_percent: int = 60
    min_age: int = 2
    max_age: int = 7
    default_mode: str = "storyteller"
    chime_on_listen_start: bool = True
    quiet_hours: QuietHoursDefault = Field(default_factory=QuietHoursDefault)
    supported_modes: list[EducationModeMeta] = Field(default_factory=list)
    safety: SafetyDefaults = Field(default_factory=SafetyDefaults)


class RateLimitsConfig(BaseModel):
    api_requests_per_min: int = 120
    voice_turns_per_min: int = 15
    auth_attempts_per_min: int = 10
    ota_checks_per_min: int = 30
    ws_frames_per_min: int = 1500
    broadcast_per_min: int = 10


class AIDefaultsConfig(BaseModel):
    mode: str = "gemini_direct_audio"
    asr_provider: str = "gemini_direct_audio"
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"
    tts_provider: str = "edge_tts"
    tts_voice_vi: str = "vi-VN-HoaiMyNeural"
    tts_voice_en: str = "en-US-AnaNeural"
    temperature: float = 0.7
    request_timeout_seconds: int = 25
    supported_providers: dict[str, Any] = Field(default_factory=dict)


class HardwareConfig(BaseModel):
    target_chip: str = "esp32s3"
    board_profile: str = "esp32s3-n16r8"
    flash_size_mb: int = 16
    psram_size_mb: int = 8
    psram_mode: str = "octal"
    merged_flash_offset: str = "0x0"
    flasher_baudrates: list[int] = Field(default_factory=lambda: [921600, 460800, 115200])
    supported_displays: list[str] = Field(default_factory=lambda: ["st7789", "gc9a01"])


class SecurityConfig(BaseModel):
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    device_token_expire_days: int = 365
    password_min_length: int = 8
    jwt_algorithm: str = "HS256"
    cors_allow_origin_regex: str = (
        r"^https?://(localhost|127\.0\.0\.1|"
        r"192\.168\.\d{1,3}\.\d{1,3}|"
        r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
        r"172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$"
        r"|^https://[a-zA-Z0-9-]+\.(trycloudflare\.com|ngrok-free\.app|ngrok\.io)$"
    )


class StorageConfig(BaseModel):
    ota_bins_dir: str = "/app/storage/ota_bins"
    max_ota_file_size_mb: int = 20


class NotificationsConfig(BaseModel):
    telegram_enabled_default: bool = False
    telegram_timeout_seconds: int = 5
    alert_types: list[str] = Field(
        default_factory=lambda: ["safety_flag", "negative_mood", "quota_reached", "quiet_hours"]
    )


class AppMetaConfig(BaseModel):
    name: str = "EduBot AI"
    version: str = "1.0.0"
    target_age_range: str = "2-7"
    default_language: str = "vi"
    supported_languages: list[str] = Field(default_factory=lambda: ["vi", "en"])


class SystemYamlConfig(BaseModel):
    app: AppMetaConfig = Field(default_factory=AppMetaConfig)
    protocol: ProtocolConfig = Field(default_factory=ProtocolConfig)
    vad_presets: VADPresetsConfig = Field(default_factory=VADPresetsConfig)
    education_defaults: EducationDefaultsConfig = Field(default_factory=EducationDefaultsConfig)
    rate_limits: RateLimitsConfig = Field(default_factory=RateLimitsConfig)
    ai_defaults: AIDefaultsConfig = Field(default_factory=AIDefaultsConfig)
    hardware: HardwareConfig = Field(default_factory=HardwareConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)


class Settings(BaseSettings):
    """Unified Settings loading system.config.yaml and overriding with environment/.env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    log_level: str = "INFO"
    system_config_path: str = Field(default_factory=_resolve_default_config_path)
    ota_storage_dir: str | None = None

    database_url: str = "postgresql+asyncpg://edubot:edubot_dev_password_change_me@localhost:5432/edubot_ai"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "dev_jwt_secret_replace_with_64_hex_chars_before_production_use_01"
    fernet_key: str = "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg="

    initial_admin_email: str = "admin@edubot.local"
    initial_admin_password: str = "Admin@EduBot2026!"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    # Unified zero-config public URL (leave empty to auto-detect from incoming Request Host/X-Forwarded-Proto)
    server_public_url: str = ""
    # Legacy fallbacks preserved for backward compatibility with older .env files
    public_base_url: str = ""
    public_ws_url: str = ""

    # Cloud AI Keys: optional at boot; server starts cleanly even when empty
    gemini_api_key: str = ""
    deepgram_api_key: str = ""
    openai_api_key: str = ""
    elevenlabs_api_key: str = ""

    # Telegram Bot token for Parent push alerts & weekly summaries (optional)
    telegram_bot_token: str = ""

    # Loaded YAML structured configuration
    system: SystemYamlConfig = Field(default_factory=SystemYamlConfig)

    def model_post_init(self, __context: Any) -> None:
        cfg_path = Path(self.system_config_path)
        if cfg_path.exists():
            raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            self.system = SystemYamlConfig.model_validate(raw)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_ota_dir(self) -> Path:
        """
        Resolves the persistent OTA binary directory reliably in both Docker (/app/storage/ota_bins)
        and local Dev on Windows/macOS/Linux (always anchored to the monorepo root).
        """
        repo_root = Path(__file__).resolve().parents[3]
        if self.ota_storage_dir:
            candidate = Path(self.ota_storage_dir)
            if not candidate.is_absolute():
                candidate = (repo_root / candidate).resolve()
            elif str(self.ota_storage_dir).startswith("/app/") and not Path("/app").exists():
                # Docker-style /app/... path inherited from .env when running locally outside Docker
                rel = str(self.ota_storage_dir).removeprefix("/app/")
                candidate = (repo_root / rel).resolve()
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate

        yaml_dir = self.system.storage.ota_bins_dir
        if yaml_dir.startswith("/app/") and not Path("/app").exists():
            candidate = (repo_root / yaml_dir.removeprefix("/app/")).resolve()
        else:
            candidate = Path(yaml_dir)
            if not candidate.is_absolute():
                candidate = (repo_root / candidate).resolve()
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate

    @property
    def has_system_ai_key(self) -> bool:
        return bool(self.gemini_api_key.strip() or self.openai_api_key.strip())

    def resolve_public_urls(self, request: Any | None = None) -> tuple[str, str]:
        """
        Zero-Config URL resolver:
        1. If `SERVER_PUBLIC_URL` (or legacy non-localhost `PUBLIC_BASE_URL`) is explicitly set -> use it.
        2. Otherwise derive exact scheme (`X-Forwarded-Proto` / `request.url.scheme`) + `Host` from the
           incoming HTTP request so ESP32-S3 on any LAN IP or Cloudflare Tunnel works out of the box.
        3. Fallback to `http://localhost:8000` / `ws://localhost:8000`.
        """
        explicit = self.server_public_url.strip().rstrip("/")
        if explicit and not _LOCALHOST_URL_RE.match(explicit):
            ws_url = re.sub(r"^https://", "wss://", explicit, flags=re.IGNORECASE)
            ws_url = re.sub(r"^http://", "ws://", ws_url, flags=re.IGNORECASE)
            return explicit, ws_url

        legacy_http = self.public_base_url.strip().rstrip("/")
        legacy_ws = self.public_ws_url.strip().rstrip("/")
        if legacy_http and not _LOCALHOST_URL_RE.match(legacy_http):
            if not legacy_ws or _LOCALHOST_URL_RE.match(legacy_ws):
                legacy_ws = re.sub(r"^https://", "wss://", legacy_http, flags=re.IGNORECASE)
                legacy_ws = re.sub(r"^http://", "ws://", legacy_ws, flags=re.IGNORECASE)
            return legacy_http, legacy_ws

        if request is not None:
            headers = getattr(request, "headers", {})
            raw_proto = (headers.get("x-forwarded-proto") or getattr(request.url, "scheme", "http") or "http")
            proto = str(raw_proto).split(",")[0].strip().lower()
            if proto not in ("http", "https"):
                proto = "http"

            raw_host = (
                headers.get("x-forwarded-host")
                or headers.get("host")
                or getattr(request.url, "netloc", "")
                or "localhost:8000"
            )
            host = str(raw_host).split(",")[0].strip()
            if host and host != "testserver":
                http_base = f"{proto}://{host}".rstrip("/")
                ws_proto = "wss" if proto == "https" else "ws"
                ws_base = f"{ws_proto}://{host}".rstrip("/")
                return http_base, ws_base

        fallback_http = explicit or legacy_http or "http://localhost:8000"
        fallback_ws = legacy_ws or re.sub(r"^http", "ws", fallback_http, count=1, flags=re.IGNORECASE)
        return fallback_http, fallback_ws

    def get_public_config(self, request: Any | None = None) -> dict[str, Any]:
        """Safe public configuration exposed at GET /api/v1/system/public-config."""
        http_base, ws_base = self.resolve_public_urls(request)
        return {
            "app": self.system.app.model_dump(),
            "protocol": self.system.protocol.model_dump(),
            "vad_presets": self.system.vad_presets.model_dump(),
            "education_defaults": self.system.education_defaults.model_dump(),
            "rate_limits": self.system.rate_limits.model_dump(),
            "ai_defaults": self.system.ai_defaults.model_dump(),
            "hardware": self.system.hardware.model_dump(),
            "notifications": {
                **self.system.notifications.model_dump(),
                "telegram_bot_configured": bool(self.telegram_bot_token.strip()),
            },
            "system_ai_configured": {
                "gemini": bool(self.gemini_api_key.strip()),
                "deepgram": bool(self.deepgram_api_key.strip()),
                "openai": bool(self.openai_api_key.strip()),
                "elevenlabs": bool(self.elevenlabs_api_key.strip()),
            },
            "endpoints": {
                "public_base_url": http_base,
                "public_ws_url": ws_base,
                "ws_device_url": f"{ws_base}{self.system.protocol.ws_device_path}",
                "ws_parent_url": f"{ws_base}{self.system.protocol.ws_parent_path}",
                "ota_check_url": f"{http_base}{self.system.protocol.ota_check_path}",
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
