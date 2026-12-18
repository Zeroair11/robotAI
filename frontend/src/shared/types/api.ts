export type UserRole = "PARENT" | "ADMIN";
export type EducationModeId = "storyteller" | "wordplay" | "curiosity" | "miniquiz" | "goodhabits";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  telegram_chat_id?: string | null;
  telegram_alerts_enabled?: boolean;
  created_at: string;
}

export interface TelegramConfig {
  telegram_chat_id: string | null;
  telegram_alerts_enabled: boolean;
  bot_token_configured: boolean;
}

export interface TelegramSendResponse {
  sent: boolean;
  configured: boolean;
  message: string;
}

export type NfcCardCategory = "ANIMAL" | "LETTER" | "STORY" | "HABIT";

export interface NfcCardItem {
  id: string;
  user_id: string;
  uid: string;
  title: string;
  category: NfcCardCategory;
  prompt_hint: string;
  sfx_id: string | null;
  created_at: string;
}

export interface AuthTokensResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface QuietHours {
  enabled: boolean;
  start: string;
  end: string;
  timezone: string;
}

export interface ChildProfile {
  id: string;
  user_id: string;
  name: string;
  age: number;
  age_group: "2-3" | "4-5" | "6-7" | string;
  avatar_color: string;
  interests: string[];
  default_mode: EducationModeId | string;
  daily_limit_minutes: number;
  quiet_hours: QuietHours;
  blocked_keywords: string[];
  created_at: string;
  updated_at: string;
}

export interface DeviceItem {
  id: string;
  user_id: string | null;
  child_id: string | null;
  mac_address: string;
  name: string;
  chip_model: string;
  board_profile: string;
  firmware_version: string;
  is_activated: boolean;
  is_simulator: boolean;
  volume_percent: number;
  current_mode: string;
  status: string;
  emotion: string;
  battery_percent: number;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SimulatorDeviceResponse {
  device: DeviceItem;
  device_token: string;
  ws_url: string;
}

export interface ProviderConfig {
  id: string | null;
  user_id: string;
  asr_provider: "gemini_direct_audio" | "deepgram" | "openai_whisper";
  llm_provider: "gemini" | "openai";
  llm_model: string;
  tts_provider: "edge_tts" | "elevenlabs" | "openai_tts";
  tts_voice: string;
  speech_rate: string;
  masked_keys: {
    gemini?: string | null;
    deepgram?: string | null;
    openai?: string | null;
    elevenlabs?: string | null;
  };
  ai_ready: boolean;
  updated_at: string | null;
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  role: "child" | "assistant" | "parent_broadcast" | string;
  content_masked: string;
  safety_flag: boolean;
  safety_reason: string | null;
  mood_tag: string | null;
  latency_ms: number | null;
  created_at: string;
}

export interface ConversationItem {
  id: string;
  child_id: string;
  device_id: string | null;
  mode: string;
  duration_seconds: number;
  started_at: string;
  ended_at: string | null;
  messages: MessageItem[];
}

export interface ParentAlertItem {
  id: string;
  user_id?: string;
  child_id: string | null;
  device_id: string | null;
  alert_type: string;
  severity: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface ModeSkillSummary {
  mode: string;
  stars_earned: number;
  sessions_count: number;
  total_minutes: number;
}

export interface VocabularyItem {
  word: string;
  meaning_vi: string;
  language: string;
  learned_at: string | null;
}

export interface ChildReport {
  child_id: string;
  child_name: string;
  age: number;
  age_group: string;
  total_stars: number;
  total_sessions: number;
  total_minutes: number;
  safety_incidents_count: number;
  skills_by_mode: ModeSkillSummary[];
  recent_vocabulary: VocabularyItem[];
  weekly_summary: string;
}

export interface OTAReleaseItem {
  id: string;
  version: string;
  board_profile: string;
  chip_model: string;
  release_type: "app" | "merged" | string;
  filename: string;
  file_size_bytes: number;
  checksum_sha256: string;
  is_active: boolean;
  release_notes: string;
  download_url: string;
  created_at: string;
}

export interface LiveMonitorDevice {
  device_id: string;
  device_name: string;
  is_online: boolean;
  is_simulator: boolean;
  child_id: string | null;
  child_name: string | null;
  child_age: number | null;
  status: string;
  emotion: string;
  mode: string;
  volume: number;
  battery_percent: number;
  daily_used_minutes: number;
  daily_limit_minutes: number;
  last_seen_at: string | null;
}

export interface LiveTranscriptTurn {
  id: string;
  device_id: string;
  conversation_id: string | null;
  role: "child" | "assistant" | "parent_broadcast" | string;
  text: string;
  mood_tag?: string | null;
  safety_flag?: boolean;
  latency_ms?: number | null;
  timestamp: string;
}

export interface PublicSystemConfig {
  app: {
    name: string;
    version: string;
    target_age_range: string;
    default_language: string;
    supported_languages: string[];
  };
  protocol: {
    version: number;
    audio_format: string;
    sample_rate: number;
    channels: number;
    frame_duration_ms: number;
    ws_device_path: string;
    ws_parent_path: string;
    ota_check_path: string;
  };
  vad_presets: Record<string, { silence_timeout_ms: number; speech_threshold: number; description: string }>;
  education_defaults: {
    daily_limit_minutes: number;
    min_daily_limit_minutes: number;
    max_daily_limit_minutes: number;
    max_output_tokens: number;
    default_speech_rate: string;
    max_volume_percent: number;
    default_volume_percent: number;
    min_age: number;
    max_age: number;
    default_mode: string;
    chime_on_listen_start: boolean;
    supported_modes: Array<{ id: string; name_vi: string; description_vi: string }>;
  };
  ai_defaults: {
    mode: string;
    asr_provider: string;
    llm_provider: string;
    llm_model: string;
    tts_provider: string;
    tts_voice_vi: string;
    tts_voice_en: string;
    supported_providers: {
      asr: Array<{ id: string; label: string }>;
      llm: Array<{ id: string; label: string; models: string[] }>;
      tts: Array<{ id: string; label: string; voices: Array<{ id: string; label: string; lang: string }> }>;
    };
  };
  hardware: {
    target_chip: string;
    board_profile: string;
    flash_size_mb: number;
    psram_size_mb: number;
    merged_flash_offset: string;
    flasher_baudrates: number[];
    supported_displays: string[];
  };
  system_ai_configured: {
    gemini: boolean;
    deepgram: boolean;
    openai: boolean;
    elevenlabs: boolean;
  };
  endpoints: {
    public_base_url: string;
    public_ws_url: string;
    ws_device_url: string;
    ws_parent_url: string;
    ota_check_url: string;
  };
}
