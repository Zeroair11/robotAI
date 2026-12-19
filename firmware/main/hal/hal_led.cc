#include "hal_led.h"

#include "esp_log.h"
#include "led_strip.h"
#include "config/firmware_config.h"

namespace edubot::hal {

static constexpr const char* kTag = "HAL_LED";

esp_err_t HalRgbLed::Init() {
    led_strip_config_t strip_config = {};
    strip_config.strip_gpio_num = config::kPinLedRgb;
    strip_config.max_leds = config::kLedRgbCount;
    strip_config.led_pixel_format = LED_PIXEL_FORMAT_GRB;
    strip_config.led_model = LED_MODEL_WS2812;

    led_strip_rmt_config_t rmt_config = {};
    rmt_config.clk_src = RMT_CLK_SRC_DEFAULT;
    rmt_config.resolution_hz = config::kLedRmtResolutionHz;

    led_strip_handle_t handle = nullptr;
    esp_err_t err = led_strip_new_rmt_device(&strip_config, &rmt_config, &handle);
    if (err != ESP_OK) {
        ESP_LOGW(kTag, "WS2812 RMT init failed (%s)", esp_err_to_name(err));
        return err;
    }
    strip_handle_ = handle;
    Off();
    ESP_LOGI(kTag, "Initialized WS2812 RGB LED on GPIO %d", config::kPinLedRgb);
    return ESP_OK;
}

void HalRgbLed::SetColor(uint8_t r, uint8_t g, uint8_t b, const std::string& pattern) {
    if (!strip_handle_) return;
    auto handle = static_cast<led_strip_handle_t>(strip_handle_);
    if (pattern == "off") {
        Off();
        return;
    }
    // Keep brightness gentle for young children's eyes
    const uint8_t sr = static_cast<uint8_t>((r * config::kLedMaxBrightnessPercent) / 100);
    const uint8_t sg = static_cast<uint8_t>((g * config::kLedMaxBrightnessPercent) / 100);
    const uint8_t sb = static_cast<uint8_t>((b * config::kLedMaxBrightnessPercent) / 100);
    led_strip_set_pixel(handle, 0, sr, sg, sb);
    led_strip_refresh(handle);
}

void HalRgbLed::Off() {
    if (!strip_handle_) return;
    auto handle = static_cast<led_strip_handle_t>(strip_handle_);
    led_strip_clear(handle);
}

}  // namespace edubot::hal
