import type { PublicSystemConfig } from "@/shared/types/api";

// Zero-config same-origin defaults: all /api/v1 and /ws traffic flows through
// Vite dev proxy or Nginx reverse proxy automatically across localhost, LAN IP, and HTTPS tunnels.
const explicitApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? "";
const explicitWsBase = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim() ?? "";

function isLocalhostUrl(url: string): boolean {
  return /^(?:https?|wss?):\/\/(?:localhost|127\.0\.0\.1)(?::\d+)?/i.test(url);
}

function deriveApiBase(): string {
  if (explicitApiBase && !isLocalhostUrl(explicitApiBase)) {
    return explicitApiBase.replace(/\/+$/, "");
  }
  return "";
}

function deriveWsBase(): string {
  if (explicitWsBase && !isLocalhostUrl(explicitWsBase)) {
    return explicitWsBase.replace(/\/+$/, "");
  }
  if (explicitApiBase && !isLocalhostUrl(explicitApiBase)) {
    return explicitApiBase.replace(/^http/i, "ws").replace(/\/+$/, "");
  }
  if (typeof window !== "undefined") {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}`;
  }
  return "ws://localhost:8000";
}

export const appConfig = {
  appName: (import.meta.env.VITE_APP_NAME as string | undefined)?.trim() || "EduBot AI",
  apiBaseUrl: deriveApiBase(),
  wsBaseUrl: deriveWsBase(),
};

export const fallbackPublicConfig: PublicSystemConfig = {
  app: {
    name: "EduBot AI",
    version: "1.0.0",
    target_age_range: "2-7",
    default_language: "vi",
    supported_languages: ["vi", "en"],
  },
  protocol: {
    version: 1,
    audio_format: "opus",
    sample_rate: 16000,
    channels: 1,
    frame_duration_ms: 60,
    ws_device_path: "/ws/device",
    ws_parent_path: "/ws/parent",
    ota_check_path: "/api/v1/ota/check",
  },
  vad_presets: {
    age_2_3: { silence_timeout_ms: 1800, speech_threshold: 0.45, description: "Trẻ 2-3 tuổi" },
    age_4_5: { silence_timeout_ms: 1400, speech_threshold: 0.5, description: "Trẻ 4-5 tuổi" },
    age_6_7: { silence_timeout_ms: 1000, speech_threshold: 0.55, description: "Trẻ 6-7 tuổi" },
  },
  education_defaults: {
    daily_limit_minutes: 30,
    min_daily_limit_minutes: 5,
    max_daily_limit_minutes: 120,
    max_output_tokens: 180,
    default_speech_rate: "-10%",
    max_volume_percent: 75,
    default_volume_percent: 60,
    min_age: 2,
    max_age: 7,
    default_mode: "storyteller",
    chime_on_listen_start: true,
    supported_modes: [
      { id: "storyteller", name_vi: "Kể chuyện", description_vi: "Kể chuyện cổ tích dịu dàng, phân nhánh" },
      { id: "wordplay", name_vi: "Học từ vựng", description_vi: "Từ vựng Việt - Anh cơ bản qua trò chơi" },
      { id: "curiosity", name_vi: "Vì sao thế nhỉ?", description_vi: "Giải đáp câu hỏi khám phá thế giới" },
      { id: "miniquiz", name_vi: "Đố vui & Tập đếm", description_vi: "Câu đố tư duy và toán phạm vi 20" },
      { id: "goodhabits", name_vi: "Thói quen tốt", description_vi: "Đánh răng, ăn rau, cất đồ chơi, ngủ ngon" },
    ],
  },
  ai_defaults: {
    mode: "gemini_direct_audio",
    asr_provider: "gemini_direct_audio",
    llm_provider: "gemini",
    llm_model: "gemini-2.5-flash",
    tts_provider: "edge_tts",
    tts_voice_vi: "vi-VN-HoaiMyNeural",
    tts_voice_en: "en-US-AnaNeural",
    supported_providers: {
      asr: [
        { id: "gemini_direct_audio", label: "Gemini Direct Audio (1 API Key)" },
        { id: "deepgram", label: "Deepgram Nova-2" },
        { id: "openai_whisper", label: "OpenAI Whisper" },
      ],
      llm: [
        { id: "gemini", label: "Google Gemini", models: ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"] },
        { id: "openai", label: "OpenAI GPT", models: ["gpt-4o-mini", "gpt-4o"] },
      ],
      tts: [
        {
          id: "edge_tts",
          label: "Microsoft Edge-TTS (Miễn phí)",
          voices: [
            { id: "vi-VN-HoaiMyNeural", label: "Hoài My (Nữ, dịu dàng - VN)", lang: "vi" },
            { id: "vi-VN-NamMinhNeural", label: "Nam Minh (Nam, ấm áp - VN)", lang: "vi" },
            { id: "en-US-AnaNeural", label: "Ana (Trẻ em - EN)", lang: "en" },
          ],
        },
        {
          id: "elevenlabs",
          label: "ElevenLabs",
          voices: [{ id: "EXAVITQu4vr4xnSDxMaL", label: "Sarah (Warm)", lang: "multi" }],
        },
        {
          id: "openai_tts",
          label: "OpenAI TTS",
          voices: [
            { id: "nova", label: "Nova (Warm)", lang: "multi" },
            { id: "shimmer", label: "Shimmer (Gentle)", lang: "multi" },
          ],
        },
      ],
    },
  },
  hardware: {
    target_chip: "esp32s3",
    board_profile: "esp32s3-n16r8",
    flash_size_mb: 16,
    psram_size_mb: 8,
    merged_flash_offset: "0x0",
    flasher_baudrates: [921600, 460800, 115200],
    supported_displays: ["st7789", "gc9a01"],
  },
  system_ai_configured: {
    gemini: false,
    deepgram: false,
    openai: false,
    elevenlabs: false,
  },
  endpoints: {
    public_base_url: appConfig.apiBaseUrl || "http://localhost:8000",
    public_ws_url: appConfig.wsBaseUrl,
    ws_device_url: `${appConfig.wsBaseUrl}/ws/device`,
    ws_parent_url: `${appConfig.wsBaseUrl}/ws/parent`,
    ota_check_url: `${appConfig.apiBaseUrl || "http://localhost:8000"}/api/v1/ota/check`,
  },
};

export function buildWsUrl(path: string, token: string): string {
  const base = appConfig.wsBaseUrl.replace(/\/+$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  return `${base}${cleanPath}?token=${encodeURIComponent(token)}`;
}
