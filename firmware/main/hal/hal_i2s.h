#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include "esp_err.h"
#include "config/firmware_config.h"

namespace edubot::hal {

class HalI2sAudio {
public:
    HalI2sAudio() = default;
    ~HalI2sAudio();

    esp_err_t Init();
    void SetAmpEnabled(bool enabled);
    void SetVolumePercent(int volume_percent);
    int GetVolumePercent() const { return volume_percent_; }

    // Reads 16-bit mono PCM samples from INMP441 (zero dynamic allocation in hot path)
    esp_err_t ReadMicPcm16(int16_t* dst, size_t sample_count, size_t* out_samples, uint32_t timeout_ms = 100);

    // Writes 16-bit mono PCM samples to MAX98357A with volume scaling <= 75% (zero dynamic allocation)
    esp_err_t WriteSpeakerPcm16(const int16_t* src, size_t sample_count, uint32_t timeout_ms = 100);

private:
    void* rx_handle_ = nullptr;
    void* tx_handle_ = nullptr;
    int volume_percent_ = config::kDefaultVolumePercent;
    bool amp_enabled_ = false;

    // Pre-allocated static buffers (zero heap allocation during 60ms audio loops)
    std::array<int32_t, config::kSamplesPerFrame> mic_raw32_buf_{};
    std::array<int16_t, config::kSamplesPerFrame> spk_scaled_buf_{};
};

}  // namespace edubot::hal
