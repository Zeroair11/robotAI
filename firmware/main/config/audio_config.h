#pragma once

#include <cstdint>
#include "sdkconfig.h"

// =============================================================================
// EduBot AI — Unified Audio Configuration (Mirrors config/system.config.yaml)
// =============================================================================

namespace edubot::audio {

inline constexpr int kProtocolVersion = 1;
inline constexpr const char* kAudioFormat = "opus";
inline constexpr int kSampleRateHz = 16000;
inline constexpr int kChannels = 1;
inline constexpr int kFrameDurationMs = 60;
inline constexpr int kSamplesPerFrame = (kSampleRateHz * kFrameDurationMs) / 1000;  // 960 samples
inline constexpr int kPcmBytesPerFrame = kSamplesPerFrame * kChannels * sizeof(int16_t);  // 1920 bytes
inline constexpr int kOpusBitrateBps = 24000;
inline constexpr int kMaxOpusPacketBytes = 1024;

// Child hearing protection: hard cap <= 75%
#ifdef CONFIG_EDUBOT_MAX_VOLUME_PERCENT
inline constexpr int kMaxSafeVolumePercent =
    (CONFIG_EDUBOT_MAX_VOLUME_PERCENT > 75) ? 75 : CONFIG_EDUBOT_MAX_VOLUME_PERCENT;
#else
inline constexpr int kMaxSafeVolumePercent = 75;
#endif
inline constexpr int kDefaultVolumePercent = 60;

// PSRAM ringbuffer capacity (~2.4 seconds of 16kHz mono PCM16)
inline constexpr size_t kSpeakerRingBufferBytes = 96 * 1024;
inline constexpr size_t kMicRingBufferBytes = 64 * 1024;

}  // namespace edubot::audio
