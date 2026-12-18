#pragma once

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "audio_config.h"
#include "hal_i2s.h"

namespace edubot::audio {

class AudioPipeline {
public:
    using OpusFrameCallback = std::function<void(const uint8_t* data, size_t len)>;
    using WakeWordCallback = std::function<void()>;

    explicit AudioPipeline(hal::HalI2sAudio& i2s);
    ~AudioPipeline();

    esp_err_t Init(OpusFrameCallback on_opus_tx, WakeWordCallback on_wake_word);

    void SetCaptureStreaming(bool streaming);
    bool IsCaptureStreaming() const { return capture_streaming_.load(); }

    // Decodes incoming 60ms Opus frame from /ws/device into PSRAM speaker ringbuffer (zero dynamic alloc)
    void FeedIncomingOpus(const uint8_t* opus_data, size_t len);

    // Flushes speaker & AEC reference ringbuffers immediately on Barge-in (abort) / Instant Sleep
    void FlushSpeaker();

    // Mounts the 1.875MB SPIFFS `storage` partition at `/storage` for offline SFX & lullabies
    esp_err_t MountStorageSpiffs();
    bool IsStorageMounted() const { return storage_mounted_.load(); }

    // Plays WAV from `/storage/sfx/<name>.wav` if present, else synthesizes pleasant tones
    void PlaySfx(const std::string& name);

    // Offline lullaby playback (works even without Wi-Fi/WebSocket!)
    void PlayOfflineLullaby();

private:
    static void CaptureTask(void* arg);
    static void PlaybackTask(void* arg);

    bool TryPlayWavFromStorage(const std::string& wav_path);
    void EmitPcmBlock(const int16_t* samples, size_t sample_count);
    void PushAfeMicSamples(const int16_t* samples, size_t count);
    void PushSpeakerReference(const int16_t* samples, size_t count);
    void ReadSpeakerReference(int16_t* dst, size_t sample_count);

    hal::HalI2sAudio& i2s_;
    OpusFrameCallback on_opus_tx_;
    WakeWordCallback on_wake_word_;

    // Speaker playback RingBuffer in 8MB Octal PSRAM
    RingbufHandle_t spk_ringbuf_ = nullptr;
    uint8_t* spk_ringbuf_storage_ = nullptr;
    StaticRingbuffer_t* spk_ringbuf_struct_ = nullptr;

    // Speaker reference RingBuffer in PSRAM (feeds 2nd channel to ESP-SR AEC)
    static constexpr size_t kRefRingBufferBytes = 32 * 1024;
    RingbufHandle_t spk_ref_ringbuf_ = nullptr;
    uint8_t* spk_ref_storage_ = nullptr;
    StaticRingbuffer_t* spk_ref_struct_ = nullptr;

    // Pre-allocated static/PSRAM working buffers (ZERO heap alloc in 60ms audio hot loops)
    std::array<int16_t, kSamplesPerFrame> capture_pcm_buf_{};
    std::array<uint8_t, kMaxOpusPacketBytes> opus_tx_buf_{};
    std::array<int16_t, kSamplesPerFrame> decode_pcm_buf_{};
    std::array<int16_t, (kSampleRateHz * 90) / 1000> sfx_note_buf_{};
    std::array<int16_t, 512> wav_read_buf_{};

    // Dynamic ESP-SR AFE feed staging buffers (allocated ONCE in Init() according to get_feed_chunksize)
    int afe_feed_chunksize_ = 512;
    int afe_total_channels_ = 1;
    int16_t* afe_mic_stage_ = nullptr;
    int16_t* afe_ref_stage_ = nullptr;
    int16_t* afe_interleaved_buf_ = nullptr;
    size_t afe_stage_fill_ = 0;

    void* opus_enc_ = nullptr;
    void* opus_dec_ = nullptr;
    void* afe_iface_ = nullptr;
    void* afe_data_ = nullptr;

    std::atomic<bool> capture_streaming_{false};
    std::atomic<bool> running_{false};
    std::atomic<bool> storage_mounted_{false};
};

}  // namespace edubot::audio
