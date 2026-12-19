#include "hal_i2s.h"

#include <algorithm>
#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "config/firmware_config.h"

namespace edubot::hal {

static constexpr const char* kTag = "HAL_I2S";

HalI2sAudio::~HalI2sAudio() {
    SetAmpEnabled(false);
    if (rx_handle_) {
        i2s_channel_disable(static_cast<i2s_chan_handle_t>(rx_handle_));
        i2s_del_channel(static_cast<i2s_chan_handle_t>(rx_handle_));
    }
    if (tx_handle_) {
        i2s_channel_disable(static_cast<i2s_chan_handle_t>(tx_handle_));
        i2s_del_channel(static_cast<i2s_chan_handle_t>(tx_handle_));
    }
}

esp_err_t HalI2sAudio::Init() {
    // 1. Configure MAX98357A SD (Amp Enable) LOW initially to suppress boot pop
    gpio_config_t amp_cfg = {};
    amp_cfg.pin_bit_mask = (1ULL << config::kPinAmpEnable);
    amp_cfg.mode = GPIO_MODE_OUTPUT;
    amp_cfg.pull_down_en = GPIO_PULLDOWN_ENABLE;
    ESP_ERROR_CHECK(gpio_config(&amp_cfg));
    gpio_set_level(config::kPinAmpEnable, 0);

    // 2. Initialize I2S_NUM_0 RX for INMP441 (32-bit Phillips standard, L/R tied to GND -> Left slot)
    i2s_chan_handle_t rx_chan = nullptr;
    i2s_chan_config_t rx_chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(config::kMicI2sPort, I2S_ROLE_MASTER);
    rx_chan_cfg.dma_desc_num = config::kI2sDmaDescNum;
    rx_chan_cfg.dma_frame_num = config::kI2sDmaFrameNum;
    ESP_ERROR_CHECK(i2s_new_channel(&rx_chan_cfg, nullptr, &rx_chan));

    i2s_std_config_t rx_std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(config::kSampleRateHz),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = config::kPinMicSck,
            .ws = config::kPinMicWs,
            .dout = I2S_GPIO_UNUSED,
            .din = config::kPinMicSd,
            .invert_flags = {false, false, false},
        },
    };
    rx_std_cfg.slot_cfg.slot_mask = I2S_STD_SLOT_LEFT;
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(rx_chan, &rx_std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(rx_chan));
    rx_handle_ = rx_chan;

    // 3. Initialize I2S_NUM_1 TX for MAX98357A (16-bit mono)
    i2s_chan_handle_t tx_chan = nullptr;
    i2s_chan_config_t tx_chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(config::kSpkI2sPort, I2S_ROLE_MASTER);
    tx_chan_cfg.dma_desc_num = config::kI2sDmaDescNum;
    tx_chan_cfg.dma_frame_num = config::kI2sDmaFrameNum;
    tx_chan_cfg.auto_clear = true;
    ESP_ERROR_CHECK(i2s_new_channel(&tx_chan_cfg, &tx_chan, nullptr));

    i2s_std_config_t tx_std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(config::kSampleRateHz),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = config::kPinSpkBclk,
            .ws = config::kPinSpkLrc,
            .dout = config::kPinSpkDin,
            .din = I2S_GPIO_UNUSED,
            .invert_flags = {false, false, false},
        },
    };
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(tx_chan, &tx_std_cfg));
    ESP_ERROR_CHECK(i2s_channel_enable(tx_chan));
    tx_handle_ = tx_chan;

    SetVolumePercent(config::kDefaultVolumePercent);
    SetAmpEnabled(true);
    ESP_LOGI(kTag, "Initialized INMP441 (I2S0) & MAX98357A (I2S1), max_vol=%d%% (static zero-alloc buffers)",
             config::kMaxSafeVolumePercent);
    return ESP_OK;
}

void HalI2sAudio::SetAmpEnabled(bool enabled) {
    amp_enabled_ = enabled;
    gpio_set_level(config::kPinAmpEnable, enabled ? 1 : 0);
}

void HalI2sAudio::SetVolumePercent(int volume_percent) {
    volume_percent_ = std::clamp(volume_percent, 0, config::kMaxSafeVolumePercent);
}

esp_err_t HalI2sAudio::ReadMicPcm16(int16_t* dst, size_t sample_count, size_t* out_samples, uint32_t timeout_ms) {
    if (!rx_handle_ || !dst || sample_count == 0) {
        if (out_samples) *out_samples = 0;
        return ESP_ERR_INVALID_ARG;
    }

    size_t total_samples = 0;
    esp_err_t last_err = ESP_OK;
    while (total_samples < sample_count) {
        const size_t chunk = std::min(sample_count - total_samples, mic_raw32_buf_.size());
        size_t bytes_read = 0;
        last_err = i2s_channel_read(
            static_cast<i2s_chan_handle_t>(rx_handle_),
            mic_raw32_buf_.data(),
            chunk * sizeof(int32_t),
            &bytes_read,
            pdMS_TO_TICKS(timeout_ms));

        const size_t got = bytes_read / sizeof(int32_t);
        for (size_t i = 0; i < got; ++i) {
            // INMP441 delivers 24-bit signed audio left-aligned in 32-bit slot
            const int32_t scaled = mic_raw32_buf_[i] >> 14;
            dst[total_samples + i] = static_cast<int16_t>(std::clamp<int32_t>(scaled, -32768, 32767));
        }
        total_samples += got;
        if (last_err != ESP_OK || got < chunk) break;
    }

    if (out_samples) *out_samples = total_samples;
    return last_err;
}

esp_err_t HalI2sAudio::WriteSpeakerPcm16(const int16_t* src, size_t sample_count, uint32_t timeout_ms) {
    if (!tx_handle_ || !src || sample_count == 0) {
        return ESP_ERR_INVALID_ARG;
    }
    if (!amp_enabled_) {
        SetAmpEnabled(true);
    }

    const float gain = static_cast<float>(volume_percent_) / 100.0f;
    size_t offset = 0;
    esp_err_t last_err = ESP_OK;

    while (offset < sample_count) {
        const size_t chunk = std::min(sample_count - offset, spk_scaled_buf_.size());
        for (size_t i = 0; i < chunk; ++i) {
            const float v = static_cast<float>(src[offset + i]) * gain;
            spk_scaled_buf_[i] = static_cast<int16_t>(std::clamp(v, -32768.0f, 32767.0f));
        }
        size_t bytes_written = 0;
        last_err = i2s_channel_write(
            static_cast<i2s_chan_handle_t>(tx_handle_),
            spk_scaled_buf_.data(),
            chunk * sizeof(int16_t),
            &bytes_written,
            pdMS_TO_TICKS(timeout_ms));
        offset += chunk;
        if (last_err != ESP_OK) break;
    }
    return last_err;
}

}  // namespace edubot::hal
