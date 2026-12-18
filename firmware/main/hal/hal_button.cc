#include "hal_button.h"

#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "board_config.h"

namespace edubot::hal {

static constexpr const char* kTag = "HAL_BTN";

esp_err_t HalButtons::Init(Callback callback) {
    callback_ = std::move(callback);

    // Pull-up buttons: PTT (GPIO 0), Vol+ (GPIO 18), Vol- (GPIO 2)
    gpio_config_t btn_cfg = {};
    btn_cfg.pin_bit_mask = (1ULL << board::kPinBtnPtt) | (1ULL << board::kPinBtnVolUp) | (1ULL << board::kPinBtnVolDown);
    btn_cfg.mode = GPIO_MODE_INPUT;
    btn_cfg.pull_up_en = GPIO_PULLUP_ENABLE;
    ESP_ERROR_CHECK(gpio_config(&btn_cfg));

    // Capacitive Touch TTP223 (GPIO 8, Active High)
    gpio_config_t touch_cfg = {};
    touch_cfg.pin_bit_mask = (1ULL << board::kPinTouchHead);
    touch_cfg.mode = GPIO_MODE_INPUT;
    touch_cfg.pull_down_en = GPIO_PULLDOWN_ENABLE;
    ESP_ERROR_CHECK(gpio_config(&touch_cfg));

    xTaskCreatePinnedToCore(PollTask, "hal_btn_poll", 3072, this, 4, nullptr, 0);
    ESP_LOGI(kTag, "Initialized PTT(GPIO%d), Vol+/-(%d/%d), TTP223(GPIO%d)",
             board::kPinBtnPtt, board::kPinBtnVolUp, board::kPinBtnVolDown, board::kPinTouchHead);
    return ESP_OK;
}

bool HalButtons::IsPttHeldAtBoot() const {
    return gpio_get_level(board::kPinBtnPtt) == 0;
}

void HalButtons::PollTask(void* arg) {
    auto* self = static_cast<HalButtons*>(arg);
    bool prev_ptt = false;
    bool prev_vol_up = false;
    bool prev_vol_down = false;
    bool prev_touch = false;
    bool long_fired = false;
    int64_t ptt_down_ms = 0;

    while (true) {
        const int64_t now_ms = esp_timer_get_time() / 1000;
        const bool ptt = (gpio_get_level(board::kPinBtnPtt) == 0);
        const bool vol_up = (gpio_get_level(board::kPinBtnVolUp) == 0);
        const bool vol_down = (gpio_get_level(board::kPinBtnVolDown) == 0);
        const bool touch = (gpio_get_level(board::kPinTouchHead) == 1);

        if (ptt && !prev_ptt) {
            ptt_down_ms = now_ms;
            long_fired = false;
            if (self->callback_) self->callback_(InputEvent::kPttPress);
        } else if (ptt && !long_fired && (now_ms - ptt_down_ms >= 5000)) {
            long_fired = true;
            if (self->callback_) self->callback_(InputEvent::kPttLongHold5s);
        } else if (!ptt && prev_ptt) {
            if (self->callback_) self->callback_(InputEvent::kPttRelease);
        }

        if (vol_up && !prev_vol_up && self->callback_) self->callback_(InputEvent::kVolUp);
        if (vol_down && !prev_vol_down && self->callback_) self->callback_(InputEvent::kVolDown);
        if (touch && !prev_touch && self->callback_) self->callback_(InputEvent::kTouchHeadPat);

        prev_ptt = ptt;
        prev_vol_up = vol_up;
        prev_vol_down = vol_down;
        prev_touch = touch;
        vTaskDelay(pdMS_TO_TICKS(30));
    }
}

}  // namespace edubot::hal
