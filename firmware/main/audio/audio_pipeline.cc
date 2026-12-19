#include "audio_pipeline.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include "esp_audio_dec_default.h"
#include "esp_audio_enc_default.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_opus_dec.h"
#include "esp_opus_enc.h"
#include "esp_spiffs.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "config/firmware_config.h"

#ifdef CONFIG_EDUBOT_ENABLE_WAKE_WORD
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_wn_iface.h"
#include "esp_wn_models.h"
#include "model_path.h"
#endif

namespace edubot::audio {

static constexpr const char* kTag = "AUDIO_PIPE";

AudioPipeline::AudioPipeline(hal::HalI2sAudio& i2s) : i2s_(i2s) {}

AudioPipeline::~AudioPipeline() {
    running_.store(false);
    if (opus_enc_) esp_opus_enc_close(opus_enc_);
    if (opus_dec_) esp_opus_dec_close(opus_dec_);
    if (spk_ringbuf_) vRingbufferDelete(spk_ringbuf_);
    if (spk_ringbuf_storage_) heap_caps_free(spk_ringbuf_storage_);
    if (spk_ringbuf_struct_) heap_caps_free(spk_ringbuf_struct_);
    if (spk_ref_ringbuf_) vRingbufferDelete(spk_ref_ringbuf_);
    if (spk_ref_storage_) heap_caps_free(spk_ref_storage_);
    if (spk_ref_struct_) heap_caps_free(spk_ref_struct_);
    if (afe_mic_stage_) heap_caps_free(afe_mic_stage_);
    if (afe_ref_stage_) heap_caps_free(afe_ref_stage_);
    if (afe_interleaved_buf_) heap_caps_free(afe_interleaved_buf_);
}

esp_err_t AudioPipeline::Init(OpusFrameCallback on_opus_tx, WakeWordCallback on_wake_word) {
    on_opus_tx_ = std::move(on_opus_tx);
    on_wake_word_ = std::move(on_wake_word);

    // 1. Allocate Speaker Playback RingBuffer in 8MB Octal PSRAM
    spk_ringbuf_storage_ = static_cast<uint8_t*>(
        heap_caps_malloc(config::kSpeakerRingBufferBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    spk_ringbuf_struct_ = static_cast<StaticRingbuffer_t*>(
        heap_caps_malloc(sizeof(StaticRingbuffer_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    if (!spk_ringbuf_storage_ || !spk_ringbuf_struct_) {
        ESP_LOGE(kTag, "Failed to allocate PSRAM speaker ringbuffer");
        return ESP_ERR_NO_MEM;
    }
    spk_ringbuf_ = xRingbufferCreateStatic(
        config::kSpeakerRingBufferBytes, RINGBUF_TYPE_BYTEBUF, spk_ringbuf_storage_, spk_ringbuf_struct_);

    // 2. Allocate Speaker Reference RingBuffer in PSRAM (for 2-channel AEC)
    spk_ref_storage_ = static_cast<uint8_t*>(
        heap_caps_malloc(config::kAecRefRingBufferBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    spk_ref_struct_ = static_cast<StaticRingbuffer_t*>(
        heap_caps_malloc(sizeof(StaticRingbuffer_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    if (!spk_ref_storage_ || !spk_ref_struct_) {
        ESP_LOGE(kTag, "Failed to allocate PSRAM AEC reference ringbuffer");
        return ESP_ERR_NO_MEM;
    }
    spk_ref_ringbuf_ = xRingbufferCreateStatic(
        config::kAecRefRingBufferBytes, RINGBUF_TYPE_BYTEBUF, spk_ref_storage_, spk_ref_struct_);

    // 3. Initialize Opus 60ms Encoder (16kHz, Mono, 24kbps VOIP)
    esp_opus_enc_config_t enc_cfg = ESP_OPUS_ENC_CONFIG_DEFAULT();
    enc_cfg.sample_rate = config::kSampleRateHz;
    enc_cfg.channel = config::kChannels;
    enc_cfg.bitrate = config::kOpusBitrateBps;
    enc_cfg.frame_duration = ESP_OPUS_ENC_FRAME_DURATION_60_MS;
    enc_cfg.application_mode = ESP_OPUS_ENC_APPLICATION_VOIP;
    enc_cfg.complexity = 2;
    if (esp_opus_enc_open(&enc_cfg, sizeof(enc_cfg), &opus_enc_) != ESP_AUDIO_ERR_OK) {
        ESP_LOGE(kTag, "Failed to open Opus encoder");
        return ESP_FAIL;
    }

    // 4. Initialize Opus 60ms Decoder (16kHz, Mono)
    esp_opus_dec_cfg_t dec_cfg = ESP_OPUS_DEC_CONFIG_DEFAULT();
    dec_cfg.sample_rate = config::kSampleRateHz;
    dec_cfg.channel = config::kChannels;
    dec_cfg.frame_duration = ESP_OPUS_DEC_FRAME_DURATION_60_MS;
    if (esp_opus_dec_open(&dec_cfg, sizeof(dec_cfg), &opus_dec_) != ESP_AUDIO_ERR_OK) {
        ESP_LOGE(kTag, "Failed to open Opus decoder");
        return ESP_FAIL;
    }

    // 5. Optional ESP-SR AFE (WakeNet + Noise Suppression + Proper 2-Channel AEC or 1-Channel Mic-only)
#ifdef CONFIG_EDUBOT_ENABLE_WAKE_WORD
    srmodel_list_t* models = esp_srmodel_init("model");
    if (models != nullptr) {
        afe_config_t afe_cfg = AFE_CONFIG_DEFAULT();
        afe_cfg.se_init = true;
        afe_cfg.vad_init = true;
        afe_cfg.wakenet_init = true;
        afe_cfg.wakenet_model_name = esp_srmodel_filter(models, ESP_WN_PREFIX, nullptr);
        afe_cfg.memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;

#ifdef CONFIG_EDUBOT_ENABLE_AEC
        afe_cfg.aec_init = true;
        afe_cfg.pcm_config.total_ch_num = 2;  // [Mic, Speaker Reference]
        afe_cfg.pcm_config.mic_num = 1;
        afe_cfg.pcm_config.ref_num = 1;
        afe_total_channels_ = 2;
#else
        afe_cfg.aec_init = false;
        afe_cfg.pcm_config.total_ch_num = 1;  // Mic-only (explicitly disables AEC to prevent assert)
        afe_cfg.pcm_config.mic_num = 1;
        afe_cfg.pcm_config.ref_num = 0;
        afe_total_channels_ = 1;
#endif

        auto* afe = const_cast<esp_afe_sr_iface_t*>(&ESP_AFE_SR_HANDLE);
        auto* data = afe->create_from_config(&afe_cfg);
        if (data != nullptr) {
            afe_iface_ = afe;
            afe_data_ = data;
            afe_feed_chunksize_ = std::max(128, afe->get_feed_chunksize(data));
            afe_mic_stage_ = static_cast<int16_t*>(
                heap_caps_malloc(static_cast<size_t>(afe_feed_chunksize_) * sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            afe_ref_stage_ = static_cast<int16_t*>(
                heap_caps_malloc(static_cast<size_t>(afe_feed_chunksize_) * sizeof(int16_t), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            afe_interleaved_buf_ = static_cast<int16_t*>(
                heap_caps_malloc(static_cast<size_t>(afe_feed_chunksize_ * afe_total_channels_) * sizeof(int16_t),
                                 MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            afe_stage_fill_ = 0;
            ESP_LOGI(kTag, "ESP-SR AFE initialized: ch=%d (AEC=%s), feed_chunksize=%d samples",
                     afe_total_channels_, afe_total_channels_ == 2 ? "ON" : "OFF", afe_feed_chunksize_);
        }
    } else {
        ESP_LOGW(kTag, "SPIFFS 'model' partition has no WakeNet assets; PTT mode remains active");
    }
#endif

    running_.store(true);
    xTaskCreatePinnedToCore(CaptureTask, "audio_cap", 8192, this, 6, nullptr, 1);
    xTaskCreatePinnedToCore(PlaybackTask, "audio_play", 6144, this, 6, nullptr, 0);
    ESP_LOGI(kTag, "AudioPipeline ready (%dHz, %dch, %dms Opus, zero-alloc hot loops)",
             config::kSampleRateHz, config::kChannels, config::kFrameDurationMs);
    return ESP_OK;
}

void AudioPipeline::SetCaptureStreaming(bool streaming) {
    capture_streaming_.store(streaming);
}

void AudioPipeline::FeedIncomingOpus(const uint8_t* opus_data, size_t len) {
    if (!opus_dec_ || !spk_ringbuf_ || !opus_data || len == 0) return;

    esp_audio_dec_in_raw_t raw = {
        .buffer = const_cast<uint8_t*>(opus_data),
        .len = static_cast<uint32_t>(len),
        .consumed = 0,
        .frame_recover = ESP_AUDIO_DEC_RECOVERY_NONE,
    };
    esp_audio_dec_out_frame_t out = {
        .buffer = reinterpret_cast<uint8_t*>(decode_pcm_buf_.data()),
        .len = static_cast<uint32_t>(decode_pcm_buf_.size() * sizeof(int16_t)),
        .decoded_size = 0,
    };

    if (esp_opus_dec_decode(opus_dec_, &raw, &out, nullptr) == ESP_AUDIO_ERR_OK && out.decoded_size > 0) {
        xRingbufferSend(spk_ringbuf_, out.buffer, out.decoded_size, pdMS_TO_TICKS(50));
    }
}

void AudioPipeline::FlushSpeaker() {
    if (spk_ringbuf_) {
        size_t item_size = 0;
        while (void* item = xRingbufferReceiveUpTo(spk_ringbuf_, &item_size, 0, 2048)) {
            vRingbufferReturnItem(spk_ringbuf_, item);
        }
    }
    if (spk_ref_ringbuf_) {
        size_t item_size = 0;
        while (void* item = xRingbufferReceiveUpTo(spk_ref_ringbuf_, &item_size, 0, 2048)) {
            vRingbufferReturnItem(spk_ref_ringbuf_, item);
        }
    }
}

void AudioPipeline::PushSpeakerReference(const int16_t* samples, size_t count) {
    if (!spk_ref_ringbuf_ || !samples || count == 0 || afe_total_channels_ < 2) return;
    // Non-blocking tap: if full, drop oldest chunk to keep AEC reference time-aligned
    const size_t bytes = count * sizeof(int16_t);
    if (xRingbufferSend(spk_ref_ringbuf_, samples, bytes, 0) != pdTRUE) {
        size_t dropped = 0;
        if (void* old = xRingbufferReceiveUpTo(spk_ref_ringbuf_, &dropped, 0, bytes)) {
            vRingbufferReturnItem(spk_ref_ringbuf_, old);
        }
        xRingbufferSend(spk_ref_ringbuf_, samples, bytes, 0);
    }
}

void AudioPipeline::ReadSpeakerReference(int16_t* dst, size_t sample_count) {
    std::memset(dst, 0, sample_count * sizeof(int16_t));
    if (!spk_ref_ringbuf_ || sample_count == 0) return;

    size_t filled_bytes = 0;
    const size_t target_bytes = sample_count * sizeof(int16_t);
    uint8_t* dst_bytes = reinterpret_cast<uint8_t*>(dst);
    while (filled_bytes < target_bytes) {
        size_t got = 0;
        void* chunk = xRingbufferReceiveUpTo(spk_ref_ringbuf_, &got, 0, target_bytes - filled_bytes);
        if (!chunk || got == 0) break;
        std::memcpy(dst_bytes + filled_bytes, chunk, got);
        vRingbufferReturnItem(spk_ref_ringbuf_, chunk);
        filled_bytes += got;
    }
}

void AudioPipeline::PushAfeMicSamples(const int16_t* samples, size_t count) {
#ifdef CONFIG_EDUBOT_ENABLE_WAKE_WORD
    if (!afe_iface_ || !afe_data_ || !afe_mic_stage_ || !afe_interleaved_buf_) return;

    auto* afe = static_cast<esp_afe_sr_iface_t*>(afe_iface_);
    auto* data = static_cast<esp_afe_sr_data_t*>(afe_data_);
    const size_t chunk_sz = static_cast<size_t>(afe_feed_chunksize_);

    size_t idx = 0;
    while (idx < count) {
        const size_t take = std::min(count - idx, chunk_sz - afe_stage_fill_);
        std::memcpy(afe_mic_stage_ + afe_stage_fill_, samples + idx, take * sizeof(int16_t));
        afe_stage_fill_ += take;
        idx += take;

        if (afe_stage_fill_ == chunk_sz) {
            if (afe_total_channels_ == 2 && afe_ref_stage_) {
                ReadSpeakerReference(afe_ref_stage_, chunk_sz);
                for (size_t i = 0; i < chunk_sz; ++i) {
                    afe_interleaved_buf_[i * 2] = afe_mic_stage_[i];
                    afe_interleaved_buf_[i * 2 + 1] = afe_ref_stage_[i];
                }
                afe->feed(data, afe_interleaved_buf_);
            } else {
                afe->feed(data, afe_mic_stage_);
            }

            afe_fetch_result_t* res = afe->fetch(data);
            if (res && res->wakeup_state == WAKENET_DETECTED && on_wake_word_) {
                on_wake_word_();
            }
            afe_stage_fill_ = 0;
        }
    }
#else
    (void)samples;
    (void)count;
#endif
}

esp_err_t AudioPipeline::MountStorageSpiffs() {
    if (storage_mounted_.load()) {
        return ESP_OK;
    }
    esp_vfs_spiffs_conf_t conf = {
        .base_path = config::kSpiffsMountPath,
        .partition_label = config::kSpiffsPartitionLabel,
        .max_files = 5,
        .format_if_mount_failed = false,
    };
    const esp_err_t err = esp_vfs_spiffs_register(&conf);
    if (err != ESP_OK) {
        ESP_LOGW(kTag, "SPIFFS '%s' partition not mounted (%s); using synthesized SFX fallback",
                 config::kSpiffsPartitionLabel, esp_err_to_name(err));
        storage_mounted_.store(false);
        return err;
    }
    size_t total = 0, used = 0;
    if (esp_spiffs_info(config::kSpiffsPartitionLabel, &total, &used) == ESP_OK) {
        ESP_LOGI(kTag, "Mounted SPIFFS %s (%u/%u bytes used) for offline SFX & lullabies",
                 config::kSpiffsMountPath, static_cast<unsigned>(used), static_cast<unsigned>(total));
    }
    storage_mounted_.store(true);
    return ESP_OK;
}

void AudioPipeline::EmitPcmBlock(const int16_t* samples, size_t sample_count) {
    if (!samples || sample_count == 0) return;
    if (spk_ringbuf_ && running_.load()) {
        xRingbufferSend(spk_ringbuf_, samples, sample_count * sizeof(int16_t), pdMS_TO_TICKS(60));
    } else {
        // Direct I2S playback when PlaybackTask is not yet started (e.g. Offline Lullaby without Wi-Fi)
        i2s_.WriteSpeakerPcm16(samples, sample_count, 100);
    }
}

bool AudioPipeline::TryPlayWavFromStorage(const std::string& wav_path) {
    if (!storage_mounted_.load()) return false;
    FILE* fp = std::fopen(wav_path.c_str(), "rb");
    if (!fp) return false;

    // Parse standard RIFF/WAVE header (skip to "data" sub-chunk; fallback to 44 bytes)
    uint8_t header[44] = {0};
    if (std::fread(header, 1, sizeof(header), fp) < sizeof(header)) {
        std::fclose(fp);
        return false;
    }
    if (std::memcmp(header, "RIFF", 4) == 0 && std::memcmp(header + 8, "WAVE", 4) == 0) {
        // Already positioned at byte 44 (PCM data payload for canonical 16kHz 16-bit mono WAV)
        if (std::memcmp(header + 36, "data", 4) != 0) {
            // Scan forward for "data" chunk if extra metadata chunks exist
            std::fseek(fp, 12, SEEK_SET);
            uint8_t chunk_hdr[8];
            while (std::fread(chunk_hdr, 1, 8, fp) == 8) {
                const uint32_t chunk_sz = static_cast<uint32_t>(chunk_hdr[4]) |
                                          (static_cast<uint32_t>(chunk_hdr[5]) << 8) |
                                          (static_cast<uint32_t>(chunk_hdr[6]) << 16) |
                                          (static_cast<uint32_t>(chunk_hdr[7]) << 24);
                if (std::memcmp(chunk_hdr, "data", 4) == 0) break;
                std::fseek(fp, static_cast<long>(chunk_sz), SEEK_CUR);
            }
        }
    } else {
        // Raw 16kHz PCM16 file without WAV header
        std::fseek(fp, 0, SEEK_SET);
    }

    ESP_LOGI(kTag, "Playing offline SFX from SPIFFS: %s", wav_path.c_str());
    while (true) {
        const size_t got = std::fread(wav_read_buf_.data(), sizeof(int16_t), wav_read_buf_.size(), fp);
        if (got == 0) break;
        EmitPcmBlock(wav_read_buf_.data(), got);
    }
    std::fclose(fp);
    return true;
}

void AudioPipeline::PlaySfx(const std::string& name) {
    // 1. Prefer rich preloaded WAV files from SPIFFS /storage/sfx/<name>.wav
    std::string file_key = name;
    if (name == "listen_start" || name == "chime") file_key = "listen";
    else if (name == "pat_giggle") file_key = "giggle";
    else if (name == "sleep") file_key = "lullaby";

    const std::string wav_path = std::string(config::kSpiffsMountPath) + "/sfx/" + file_key + ".wav";
    if (TryPlayWavFromStorage(wav_path)) {
        return;
    }

    // 2. Fallback: synthesize pleasant musical tones using pre-allocated static buffer (zero heap alloc)
    static constexpr float kNotesListen[2] = {659.25f, 880.0f};
    static constexpr float kNotesGiggle[3] = {523.25f, 659.25f, 783.99f};
    static constexpr float kNotesCat[3] = {740.0f, 880.0f, 622.25f};
    static constexpr float kNotesSleep[4] = {392.0f, 329.63f, 293.66f, 261.63f};
    static constexpr float kNotesReward[4] = {523.25f, 659.25f, 783.99f, 1046.5f};

    const float* notes = kNotesReward;
    size_t note_count = 4;
    if (file_key == "listen") {
        notes = kNotesListen;
        note_count = 2;
    } else if (file_key == "giggle") {
        notes = kNotesGiggle;
        note_count = 3;
    } else if (file_key == "cat") {
        notes = kNotesCat;
        note_count = 3;
    } else if (file_key == "lullaby") {
        notes = kNotesSleep;
        note_count = 4;
    }

    const size_t n_samples = sfx_note_buf_.size();
    for (size_t n = 0; n < note_count; ++n) {
        const float freq = notes[n];
        for (size_t i = 0; i < n_samples; ++i) {
            const float env = 1.0f - (static_cast<float>(i) / static_cast<float>(n_samples));
            const float s = std::sin(2.0f * 3.14159265f * freq * static_cast<float>(i) / static_cast<float>(config::kSampleRateHz));
            sfx_note_buf_[i] = static_cast<int16_t>(9000.0f * env * s);
        }
        EmitPcmBlock(sfx_note_buf_.data(), n_samples);
    }
}

void AudioPipeline::PlayOfflineLullaby() {
    // Prefer `/storage/sfx/lullaby.wav`; fallback to gentle Twinkle-Star lullaby melody
    if (TryPlayWavFromStorage(std::string(config::kSpiffsMountPath) + "/sfx/lullaby.wav")) {
        return;
    }
    static constexpr float kLullabyNotes[8] = {
        261.63f, 261.63f, 392.00f, 392.00f, 440.00f, 440.00f, 392.00f, 329.63f};
    const size_t n_samples = sfx_note_buf_.size();
    for (float freq : kLullabyNotes) {
        // Play each lullaby note gently across 2 blocks (~180ms) at soothing low amplitude
        for (int rep = 0; rep < 2; ++rep) {
            for (size_t i = 0; i < n_samples; ++i) {
                const float phase = static_cast<float>(rep * n_samples + i) / static_cast<float>(n_samples * 2);
                const float env = std::sin(3.14159265f * phase);
                const float s = std::sin(2.0f * 3.14159265f * freq * static_cast<float>(i) / static_cast<float>(config::kSampleRateHz));
                sfx_note_buf_[i] = static_cast<int16_t>(5500.0f * env * s);
            }
            EmitPcmBlock(sfx_note_buf_.data(), n_samples);
        }
    }
}

void AudioPipeline::CaptureTask(void* arg) {
    auto* self = static_cast<AudioPipeline*>(arg);

    while (self->running_.load()) {
        size_t samples_read = 0;
        if (self->i2s_.ReadMicPcm16(self->capture_pcm_buf_.data(), config::kSamplesPerFrame, &samples_read, 100) != ESP_OK ||
            samples_read < static_cast<size_t>(config::kSamplesPerFrame)) {
            continue;
        }

        // Feed exact chunksize to ESP-SR AFE (with 2-channel speaker reference when AEC enabled)
        self->PushAfeMicSamples(self->capture_pcm_buf_.data(), samples_read);

        if (self->capture_streaming_.load() && self->opus_enc_ && self->on_opus_tx_) {
            esp_audio_enc_in_frame_t in_frame = {
                .buffer = reinterpret_cast<uint8_t*>(self->capture_pcm_buf_.data()),
                .len = static_cast<uint32_t>(config::kPcmBytesPerFrame),
            };
            esp_audio_enc_out_frame_t out_frame = {
                .buffer = self->opus_tx_buf_.data(),
                .len = static_cast<uint32_t>(self->opus_tx_buf_.size()),
                .encoded_bytes = 0,
            };
            if (esp_opus_enc_process(self->opus_enc_, &in_frame, &out_frame) == ESP_AUDIO_ERR_OK &&
                out_frame.encoded_bytes > 0) {
                self->on_opus_tx_(out_frame.buffer, out_frame.encoded_bytes);
            }
        }
    }
    vTaskDelete(nullptr);
}

void AudioPipeline::PlaybackTask(void* arg) {
    auto* self = static_cast<AudioPipeline*>(arg);
    while (self->running_.load()) {
        size_t bytes_recv = 0;
        void* data = xRingbufferReceiveUpTo(
            self->spk_ringbuf_, &bytes_recv, pdMS_TO_TICKS(50), config::kPcmBytesPerFrame);
        if (data && bytes_recv >= sizeof(int16_t)) {
            const auto* pcm = static_cast<const int16_t*>(data);
            const size_t sample_count = bytes_recv / sizeof(int16_t);
            self->PushSpeakerReference(pcm, sample_count);
            self->i2s_.WriteSpeakerPcm16(pcm, sample_count, 100);
            vRingbufferReturnItem(self->spk_ringbuf_, data);
        }
    }
    vTaskDelete(nullptr);
}

}  // namespace edubot::audio
