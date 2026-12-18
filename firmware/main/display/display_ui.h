#pragma once

#include <string>
#include "esp_err.h"

namespace edubot::display {

class DisplayUI {
public:
    esp_err_t Init();
    void SetBacklightPercent(int percent);

    void ShowFace(const std::string& emotion, const std::string& status_text);
    void ShowSubtitle(const std::string& text);
    void ShowWifiPortal(const std::string& ap_ssid);
    void ShowActivationCode(const std::string& six_digit_code);
    void ShowOtaProgress(int percent, const std::string& version);

    // Converts Vietnamese UTF-8 text cleanly for built-in LVGL Montserrat fonts
    // (returns original UTF-8 untouched when CONFIG_EDUBOT_LVGL_VI_FONT is enabled).
    static std::string SanitizeForDisplay(const std::string& utf8_text);

private:
    void ApplyEmotionVisuals(const std::string& emotion);
    void HandleBlinkTick();
    static void BlinkTimerCb(void* timer);

    void* lv_disp_ = nullptr;
    void* face_box_ = nullptr;
    void* eye_left_ = nullptr;
    void* eye_right_ = nullptr;
    void* shine_left_ = nullptr;
    void* shine_right_ = nullptr;
    void* arc_eye_left_ = nullptr;
    void* arc_eye_right_ = nullptr;
    void* blush_left_ = nullptr;
    void* blush_right_ = nullptr;
    void* mouth_arc_ = nullptr;
    void* lbl_zzz_ = nullptr;

    void* lbl_big_overlay_ = nullptr;
    void* lbl_status_ = nullptr;
    void* lbl_subtitle_ = nullptr;
    void* bar_ota_ = nullptr;
    void* blink_timer_ = nullptr;

    std::string current_emotion_ = "happy";
    bool face_visible_ = true;
    bool blink_closed_ = false;
    int blink_tick_counter_ = 0;
    int next_blink_ticks_ = 36;  // ~3.6s at 100ms timer period
};

}  // namespace edubot::display
