#include "display_ui.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_vendor.h"
#include "esp_log.h"
#include "esp_lvgl_port.h"
#include "esp_random.h"
#include "lvgl.h"
#include "sdkconfig.h"
#include "config/firmware_config.h"

#ifdef CONFIG_EDUBOT_DISPLAY_GC9A01
#include "esp_lcd_gc9a01.h"
#endif

#ifdef CONFIG_EDUBOT_LVGL_VI_FONT
LV_FONT_DECLARE(lv_font_vietnamese_16);
#define EDUBOT_TEXT_FONT (&lv_font_vietnamese_16)
#else
#define EDUBOT_TEXT_FONT (&lv_font_montserrat_16)
#endif

namespace edubot::display {

static constexpr const char* kTag = "DISPLAY_UI";

namespace {

struct Utf8AsciiMap {
    const char* utf8;
    const char* ascii;
};

// Complete Vietnamese UTF-8 diacritic + smart punctuation table so built-in LVGL
// Montserrat fonts NEVER render missing-glyph boxes (`□`) on child subtitles.
static constexpr Utf8AsciiMap kViTable[] = {
    // Lowercase a
    {"à", "a"}, {"á", "a"}, {"ạ", "a"}, {"ả", "a"}, {"ã", "a"},
    {"â", "a"}, {"ầ", "a"}, {"ấ", "a"}, {"ậ", "a"}, {"ẩ", "a"}, {"ẫ", "a"},
    {"ă", "a"}, {"ằ", "a"}, {"ắ", "a"}, {"ặ", "a"}, {"ẳ", "a"}, {"ẵ", "a"},
    // Uppercase A
    {"À", "A"}, {"Á", "A"}, {"Ạ", "A"}, {"Ả", "A"}, {"Ã", "A"},
    {"Â", "A"}, {"Ầ", "A"}, {"Ấ", "A"}, {"Ậ", "A"}, {"Ẩ", "A"}, {"Ẫ", "A"},
    {"Ă", "A"}, {"Ằ", "A"}, {"Ắ", "A"}, {"Ặ", "A"}, {"Ẳ", "A"}, {"Ẵ", "A"},
    // Lowercase e / Uppercase E
    {"è", "e"}, {"é", "e"}, {"ẹ", "e"}, {"ẻ", "e"}, {"ẽ", "e"},
    {"ê", "e"}, {"ề", "e"}, {"ế", "e"}, {"ệ", "e"}, {"ể", "e"}, {"ễ", "e"},
    {"È", "E"}, {"É", "E"}, {"Ẹ", "E"}, {"Ẻ", "E"}, {"Ẽ", "E"},
    {"Ê", "E"}, {"Ề", "E"}, {"Ế", "E"}, {"Ệ", "E"}, {"Ể", "E"}, {"Ễ", "E"},
    // i / I
    {"ì", "i"}, {"í", "i"}, {"ị", "i"}, {"ỉ", "i"}, {"ĩ", "i"},
    {"Ì", "I"}, {"Í", "I"}, {"Ị", "I"}, {"Ỉ", "I"}, {"Ĩ", "I"},
    // o / O
    {"ò", "o"}, {"ó", "o"}, {"ọ", "o"}, {"ỏ", "o"}, {"õ", "o"},
    {"ô", "o"}, {"ồ", "o"}, {"ố", "o"}, {"ộ", "o"}, {"ổ", "o"}, {"ỗ", "o"},
    {"ơ", "o"}, {"ờ", "o"}, {"ớ", "o"}, {"ợ", "o"}, {"ở", "o"}, {"ỡ", "o"},
    {"Ò", "O"}, {"Ó", "O"}, {"Ọ", "O"}, {"Ỏ", "O"}, {"Õ", "O"},
    {"Ô", "O"}, {"Ồ", "O"}, {"Ố", "O"}, {"Ộ", "O"}, {"Ổ", "O"}, {"Ỗ", "O"},
    {"Ơ", "O"}, {"Ờ", "O"}, {"Ớ", "O"}, {"Ợ", "O"}, {"Ở", "O"}, {"Ỡ", "O"},
    // u / U
    {"ù", "u"}, {"ú", "u"}, {"ụ", "u"}, {"ủ", "u"}, {"ũ", "u"},
    {"ư", "u"}, {"ừ", "u"}, {"ứ", "u"}, {"ự", "u"}, {"ử", "u"}, {"ữ", "u"},
    {"Ù", "U"}, {"Ú", "U"}, {"Ụ", "U"}, {"Ủ", "U"}, {"Ũ", "U"},
    {"Ư", "U"}, {"Ừ", "U"}, {"Ứ", "U"}, {"Ự", "U"}, {"Ử", "U"}, {"Ữ", "U"},
    // y / Y / d / D
    {"ỳ", "y"}, {"ý", "y"}, {"ỵ", "y"}, {"ỷ", "y"}, {"ỹ", "y"},
    {"Ỳ", "Y"}, {"Ý", "Y"}, {"Ỵ", "Y"}, {"Ỷ", "Y"}, {"Ỹ", "Y"},
    {"đ", "d"}, {"Đ", "D"},
    // Smart punctuation
    {"“", "\""}, {"”", "\""}, {"‘", "'"}, {"’", "'"},
    {"…", "..."}, {"—", "-"}, {"–", "-"},
};

lv_obj_t* CreateVectorEye(lv_obj_t* parent, int x_offset) {
    lv_obj_t* eye = lv_obj_create(parent);
    lv_obj_remove_style_all(eye);
    lv_obj_set_size(eye, 34, 42);
    lv_obj_set_style_radius(eye, 17, 0);
    lv_obj_set_style_bg_opa(eye, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(eye, lv_color_hex(0x38BDF8), 0);
    lv_obj_align(eye, LV_ALIGN_CENTER, x_offset, -12);
    return eye;
}

lv_obj_t* CreateEyeShine(lv_obj_t* eye_parent) {
    lv_obj_t* shine = lv_obj_create(eye_parent);
    lv_obj_remove_style_all(shine);
    lv_obj_set_size(shine, 10, 10);
    lv_obj_set_style_radius(shine, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(shine, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(shine, lv_color_hex(0xFFFFFF), 0);
    lv_obj_align(shine, LV_ALIGN_TOP_RIGHT, -6, 6);
    return shine;
}

lv_obj_t* CreateCrescentEye(lv_obj_t* parent, int x_offset) {
    lv_obj_t* arc = lv_arc_create(parent);
    lv_obj_set_size(arc, 42, 42);
    lv_arc_set_bg_angles(arc, 200, 340);
    lv_arc_set_value(arc, 0);
    lv_obj_remove_style(arc, nullptr, LV_PART_KNOB);
    lv_obj_remove_style(arc, nullptr, LV_PART_INDICATOR);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_MAIN);
    lv_obj_set_style_arc_rounded(arc, true, LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(0x38BDF8), LV_PART_MAIN);
    lv_obj_clear_flag(arc, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_align(arc, LV_ALIGN_CENTER, x_offset, -4);
    lv_obj_add_flag(arc, LV_OBJ_FLAG_HIDDEN);
    return arc;
}

lv_obj_t* CreateBlush(lv_obj_t* parent, int x_offset) {
    lv_obj_t* blush = lv_obj_create(parent);
    lv_obj_remove_style_all(blush);
    lv_obj_set_size(blush, 22, 10);
    lv_obj_set_style_radius(blush, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(blush, LV_OPA_40, 0);
    lv_obj_set_style_bg_color(blush, lv_color_hex(0xFB7185), 0);
    lv_obj_align(blush, LV_ALIGN_CENTER, x_offset, 14);
    return blush;
}

}  // namespace

std::string DisplayUI::SanitizeForDisplay(const std::string& utf8_text) {
#ifdef CONFIG_EDUBOT_LVGL_VI_FONT
    return utf8_text;
#else
    std::string out;
    out.reserve(utf8_text.size());

    for (size_t i = 0; i < utf8_text.size();) {
        const unsigned char c = static_cast<unsigned char>(utf8_text[i]);
        if (c < 0x80) {
            if (c >= 0x20 || c == '\n' || c == '\t') {
                out.push_back(static_cast<char>(c));
            }
            ++i;
            continue;
        }

        bool matched = false;
        for (const auto& entry : kViTable) {
            const size_t key_len = std::strlen(entry.utf8);
            if (i + key_len <= utf8_text.size() &&
                std::memcmp(utf8_text.data() + i, entry.utf8, key_len) == 0) {
                out.append(entry.ascii);
                i += key_len;
                matched = true;
                break;
            }
        }
        if (!matched) {
            // Advance safely past any remaining multi-byte UTF-8 sequence (e.g. emoji) without rendering '□'
            if ((c & 0xE0) == 0xC0) {
                i += std::min<size_t>(2, utf8_text.size() - i);
            } else if ((c & 0xF0) == 0xE0) {
                i += std::min<size_t>(3, utf8_text.size() - i);
            } else if ((c & 0xF8) == 0xF0) {
                i += std::min<size_t>(4, utf8_text.size() - i);
            } else {
                ++i;
            }
        }
    }
    return out;
#endif
}

esp_err_t DisplayUI::Init() {
    // 1. Configure PWM Backlight (LEDC) for flicker-free night dimming
    ledc_timer_config_t bl_timer = {};
    bl_timer.speed_mode = LEDC_LOW_SPEED_MODE;
    bl_timer.timer_num = config::kBacklightLedcTimer;
    bl_timer.duty_resolution = LEDC_TIMER_10_BIT;
    bl_timer.freq_hz = config::kBacklightPwmFreqHz;
    bl_timer.clk_cfg = LEDC_AUTO_CLK;
    ESP_ERROR_CHECK(ledc_timer_config(&bl_timer));

    ledc_channel_config_t bl_chan = {};
    bl_chan.gpio_num = config::kPinLcdBlk;
    bl_chan.speed_mode = LEDC_LOW_SPEED_MODE;
    bl_chan.channel = config::kBacklightLedcChannel;
    bl_chan.timer_sel = config::kBacklightLedcTimer;
    bl_chan.duty = 0;
    ESP_ERROR_CHECK(ledc_channel_config(&bl_chan));

    // 2. Initialize SPI2_HOST bus
    spi_bus_config_t buscfg = {};
    buscfg.sclk_io_num = config::kPinLcdSclk;
    buscfg.mosi_io_num = config::kPinLcdMosi;
    buscfg.miso_io_num = -1;
    buscfg.quadwp_io_num = -1;
    buscfg.quadhd_io_num = -1;
    buscfg.max_transfer_sz = config::kDisplayWidth * config::kDisplayBufferLines * sizeof(uint16_t);
    ESP_ERROR_CHECK(spi_bus_initialize(config::kDisplaySpiHost, &buscfg, SPI_DMA_CH_AUTO));

    esp_lcd_panel_io_handle_t io_handle = nullptr;
    esp_lcd_panel_io_spi_config_t io_config = {};
    io_config.dc_gpio_num = config::kPinLcdDc;
    io_config.cs_gpio_num = config::kPinLcdCs;
    io_config.pclk_hz = config::kDisplaySpiClockHz;
    io_config.lcd_cmd_bits = 8;
    io_config.lcd_param_bits = 8;
    io_config.spi_mode = 0;
    io_config.trans_queue_depth = 10;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(config::kDisplaySpiHost, &io_config, &io_handle));

    esp_lcd_panel_handle_t panel_handle = nullptr;
    esp_lcd_panel_dev_config_t panel_config = {};
    panel_config.reset_gpio_num = config::kPinLcdRst;
    panel_config.bits_per_pixel = 16;

#ifdef CONFIG_EDUBOT_DISPLAY_GC9A01
    panel_config.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR;
    ESP_ERROR_CHECK(esp_lcd_new_panel_gc9a01(io_handle, &panel_config, &panel_handle));
#else
    panel_config.rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB;
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io_handle, &panel_config, &panel_handle));
#endif

    ESP_ERROR_CHECK(esp_lcd_panel_reset(panel_handle));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel_handle));
    ESP_ERROR_CHECK(esp_lcd_panel_invert_color(panel_handle, true));
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(panel_handle, true));

    // 3. Initialize LVGL port with double buffer in PSRAM/DMA
    const lvgl_port_cfg_t lvgl_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    ESP_ERROR_CHECK(lvgl_port_init(&lvgl_cfg));

    lvgl_port_display_cfg_t disp_cfg = {};
    disp_cfg.io_handle = io_handle;
    disp_cfg.panel_handle = panel_handle;
    disp_cfg.buffer_size = config::kDisplayWidth * config::kDisplayBufferLines;
    disp_cfg.double_buffer = true;
    disp_cfg.hres = config::kDisplayWidth;
    disp_cfg.vres = config::kDisplayHeight;
    disp_cfg.monochrome = false;
    disp_cfg.color_format = LV_COLOR_FORMAT_RGB565;
    disp_cfg.flags.buff_dma = true;
    disp_cfg.flags.swap_bytes = true;

    lv_display_t* disp = lvgl_port_add_disp(&disp_cfg);
    lv_disp_ = disp;

    if (lvgl_port_lock(0)) {
        lv_obj_t* scr = lv_scr_act();
        lv_obj_set_style_bg_color(scr, lv_color_hex(0x0F172A), 0);

        // Vector face container (eyes, crescent smile eyes, blush cheeks, mouth arc, Zzz)
        lv_obj_t* face_box = lv_obj_create(scr);
        lv_obj_remove_style_all(face_box);
        lv_obj_set_size(face_box, config::kDisplayWidth - 20, 124);
        lv_obj_align(face_box, LV_ALIGN_CENTER, 0, -14);
        face_box_ = face_box;

        lv_obj_t* eye_l = CreateVectorEye(face_box, -42);
        lv_obj_t* eye_r = CreateVectorEye(face_box, 42);
        eye_left_ = eye_l;
        eye_right_ = eye_r;
        shine_left_ = CreateEyeShine(eye_l);
        shine_right_ = CreateEyeShine(eye_r);

        arc_eye_left_ = CreateCrescentEye(face_box, -42);
        arc_eye_right_ = CreateCrescentEye(face_box, 42);

        blush_left_ = CreateBlush(face_box, -64);
        blush_right_ = CreateBlush(face_box, 64);

        lv_obj_t* mouth = lv_arc_create(face_box);
        lv_obj_set_size(mouth, 46, 36);
        lv_arc_set_bg_angles(mouth, 20, 160);
        lv_arc_set_value(mouth, 0);
        lv_obj_remove_style(mouth, nullptr, LV_PART_KNOB);
        lv_obj_remove_style(mouth, nullptr, LV_PART_INDICATOR);
        lv_obj_set_style_arc_width(mouth, 5, LV_PART_MAIN);
        lv_obj_set_style_arc_rounded(mouth, true, LV_PART_MAIN);
        lv_obj_set_style_arc_color(mouth, lv_color_hex(0x38BDF8), LV_PART_MAIN);
        lv_obj_clear_flag(mouth, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_align(mouth, LV_ALIGN_CENTER, 0, 24);
        mouth_arc_ = mouth;

        lv_obj_t* zzz = lv_label_create(face_box);
        lv_obj_set_style_text_color(zzz, lv_color_hex(0xCBD5E1), 0);
        lv_obj_set_style_text_font(zzz, &lv_font_montserrat_16, 0);
        lv_label_set_text(zzz, "Zzz");
        lv_obj_align(zzz, LV_ALIGN_TOP_RIGHT, -10, 4);
        lv_obj_add_flag(zzz, LV_OBJ_FLAG_HIDDEN);
        lbl_zzz_ = zzz;

        // Big text overlay for 6-digit Pairing Code, Wi-Fi AP, and OTA %
        lv_obj_t* big = lv_label_create(scr);
        lv_obj_set_style_text_color(big, lv_color_hex(0xFBBF24), 0);
        lv_obj_set_style_text_font(big, &lv_font_montserrat_48, 0);
        lv_obj_align(big, LV_ALIGN_CENTER, 0, -18);
        lv_label_set_text(big, "");
        lv_obj_add_flag(big, LV_OBJ_FLAG_HIDDEN);
        lbl_big_overlay_ = big;

        lv_obj_t* status = lv_label_create(scr);
        lv_obj_set_style_text_color(status, lv_color_hex(0x94A3B8), 0);
        lv_obj_set_style_text_font(status, EDUBOT_TEXT_FONT, 0);
        lv_obj_align(status, LV_ALIGN_TOP_MID, 0, 12);
        lv_label_set_text(status, "EduBot AI");
        lbl_status_ = status;

        lv_obj_t* sub = lv_label_create(scr);
        lv_obj_set_width(sub, config::kDisplayWidth - 24);
        lv_label_set_long_mode(sub, LV_LABEL_LONG_WRAP);
        lv_obj_set_style_text_align(sub, LV_TEXT_ALIGN_CENTER, 0);
        lv_obj_set_style_text_color(sub, lv_color_hex(0xF8FAFC), 0);
        lv_obj_set_style_text_font(sub, EDUBOT_TEXT_FONT, 0);
        lv_obj_align(sub, LV_ALIGN_BOTTOM_MID, 0, -14);
        lv_label_set_text(sub, "Khoi dong...");
        lbl_subtitle_ = sub;

        lv_obj_t* bar = lv_bar_create(scr);
        lv_obj_set_size(bar, config::kDisplayWidth - 48, 14);
        lv_obj_align(bar, LV_ALIGN_CENTER, 0, 34);
        lv_bar_set_range(bar, 0, 100);
        lv_obj_add_flag(bar, LV_OBJ_FLAG_HIDDEN);
        bar_ota_ = bar;

        ApplyEmotionVisuals("happy");

        // Natural eye-blink timer (100ms tick -> blinks every 3.0 - 5.0 seconds)
        blink_timer_ = lv_timer_create(
            reinterpret_cast<lv_timer_cb_t>(&DisplayUI::BlinkTimerCb), 100, this);

        lvgl_port_unlock();
    }

    SetBacklightPercent(config::kBacklightDefaultPercent);
    ESP_LOGI(kTag, "LVGL Vector Display UI initialized (%dx%d)",
             config::kDisplayWidth, config::kDisplayHeight);
    return ESP_OK;
}

void DisplayUI::SetBacklightPercent(int percent) {
    int clamped = std::clamp(percent, 0, 100);
    uint32_t duty = static_cast<uint32_t>((clamped * 1023) / 100);
    ledc_set_duty(LEDC_LOW_SPEED_MODE, config::kBacklightLedcChannel, duty);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, config::kBacklightLedcChannel);
}

void DisplayUI::ApplyEmotionVisuals(const std::string& emotion) {
    current_emotion_ = emotion;
    auto* eye_l = static_cast<lv_obj_t*>(eye_left_);
    auto* eye_r = static_cast<lv_obj_t*>(eye_right_);
    auto* shine_l = static_cast<lv_obj_t*>(shine_left_);
    auto* shine_r = static_cast<lv_obj_t*>(shine_right_);
    auto* arc_l = static_cast<lv_obj_t*>(arc_eye_left_);
    auto* arc_r = static_cast<lv_obj_t*>(arc_eye_right_);
    auto* blush_l = static_cast<lv_obj_t*>(blush_left_);
    auto* blush_r = static_cast<lv_obj_t*>(blush_right_);
    auto* mouth = static_cast<lv_obj_t*>(mouth_arc_);
    auto* zzz = static_cast<lv_obj_t*>(lbl_zzz_);

    // Reset defaults
    lv_obj_add_flag(arc_l, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(arc_r, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(zzz, LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(eye_l, LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(eye_r, LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(shine_l, LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(shine_r, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_style_bg_opa(blush_l, LV_OPA_30, 0);
    lv_obj_set_style_bg_opa(blush_r, LV_OPA_30, 0);

    uint32_t color = 0x38BDF8;

    if (emotion == "happy") {
        // Smiling crescent eyes (vầng trăng cười)
        color = 0x38BDF8;
        lv_obj_add_flag(eye_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(eye_r, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(arc_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(arc_r, LV_OBJ_FLAG_HIDDEN);
        lv_obj_set_style_arc_color(arc_l, lv_color_hex(color), LV_PART_MAIN);
        lv_obj_set_style_arc_color(arc_r, lv_color_hex(color), LV_PART_MAIN);
        lv_arc_set_bg_angles(mouth, 15, 165);
        lv_obj_set_style_bg_opa(blush_l, LV_OPA_50, 0);
        lv_obj_set_style_bg_opa(blush_r, LV_OPA_50, 0);
    } else if (emotion == "loving") {
        // Warm pink crescent eyes + rosy cheeks
        color = 0xF472B6;
        lv_obj_add_flag(eye_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(eye_r, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(arc_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(arc_r, LV_OBJ_FLAG_HIDDEN);
        lv_obj_set_style_arc_color(arc_l, lv_color_hex(color), LV_PART_MAIN);
        lv_obj_set_style_arc_color(arc_r, lv_color_hex(color), LV_PART_MAIN);
        lv_arc_set_bg_angles(mouth, 25, 155);
        lv_obj_set_style_bg_opa(blush_l, LV_OPA_70, 0);
        lv_obj_set_style_bg_opa(blush_r, LV_OPA_70, 0);
    } else if (emotion == "encouraging" || emotion == "cheering") {
        // Bright sparkling golden eyes
        color = 0xFBBF24;
        lv_obj_set_size(eye_l, 38, 46);
        lv_obj_set_size(eye_r, 38, 46);
        lv_obj_set_style_radius(eye_l, 19, 0);
        lv_obj_set_style_radius(eye_r, 19, 0);
        lv_obj_set_size(shine_l, 14, 14);
        lv_obj_set_size(shine_r, 14, 14);
        lv_arc_set_bg_angles(mouth, 10, 170);
        lv_obj_set_style_bg_opa(blush_l, LV_OPA_60, 0);
        lv_obj_set_style_bg_opa(blush_r, LV_OPA_60, 0);
    } else if (emotion == "listening") {
        // Wide attentive emerald eyes
        color = 0x34D399;
        lv_obj_set_size(eye_l, 40, 48);
        lv_obj_set_size(eye_r, 40, 48);
        lv_obj_set_style_radius(eye_l, 20, 0);
        lv_obj_set_style_radius(eye_r, 20, 0);
        lv_obj_set_size(shine_l, 12, 12);
        lv_obj_set_size(shine_r, 12, 12);
        lv_arc_set_bg_angles(mouth, 55, 125);
    } else if (emotion == "curious" || emotion == "thinking") {
        // Curious asymmetric eyes
        color = 0xA78BFA;
        lv_obj_set_size(eye_l, 32, 38);
        lv_obj_set_size(eye_r, 40, 46);
        lv_obj_set_style_radius(eye_l, 16, 0);
        lv_obj_set_style_radius(eye_r, 20, 0);
        lv_obj_set_size(shine_l, 10, 10);
        lv_obj_set_size(shine_r, 12, 12);
        lv_arc_set_bg_angles(mouth, 65, 115);
    } else if (emotion == "sleepy") {
        // Half-closed sleepy eyelids + Zzz
        color = 0x94A3B8;
        lv_obj_set_size(eye_l, 36, 7);
        lv_obj_set_size(eye_r, 36, 7);
        lv_obj_set_style_radius(eye_l, 4, 0);
        lv_obj_set_style_radius(eye_r, 4, 0);
        lv_obj_add_flag(shine_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(shine_r, LV_OBJ_FLAG_HIDDEN);
        lv_obj_clear_flag(zzz, LV_OBJ_FLAG_HIDDEN);
        lv_arc_set_bg_angles(mouth, 70, 110);
        lv_obj_set_style_bg_opa(blush_l, LV_OPA_20, 0);
        lv_obj_set_style_bg_opa(blush_r, LV_OPA_20, 0);
    } else if (emotion == "sad") {
        // Gentle droopy blue eyes
        color = 0x60A5FA;
        lv_obj_set_size(eye_l, 32, 26);
        lv_obj_set_size(eye_r, 32, 26);
        lv_obj_set_style_radius(eye_l, 12, 0);
        lv_obj_set_style_radius(eye_r, 12, 0);
        lv_obj_set_size(shine_l, 8, 8);
        lv_obj_set_size(shine_r, 8, 8);
        lv_arc_set_bg_angles(mouth, 210, 330);
    } else {
        // Default friendly eyes
        lv_obj_set_size(eye_l, 34, 42);
        lv_obj_set_size(eye_r, 34, 42);
        lv_obj_set_style_radius(eye_l, 17, 0);
        lv_obj_set_style_radius(eye_r, 17, 0);
        lv_obj_set_size(shine_l, 10, 10);
        lv_obj_set_size(shine_r, 10, 10);
        lv_arc_set_bg_angles(mouth, 25, 155);
    }

    lv_obj_set_style_bg_color(eye_l, lv_color_hex(color), 0);
    lv_obj_set_style_bg_color(eye_r, lv_color_hex(color), 0);
    lv_obj_set_style_arc_color(mouth, lv_color_hex(color), LV_PART_MAIN);
}

void DisplayUI::BlinkTimerCb(void* raw_timer) {
    auto* timer = static_cast<lv_timer_t*>(raw_timer);
    auto* self = static_cast<DisplayUI*>(lv_timer_get_user_data(timer));
    if (self != nullptr) {
        self->HandleBlinkTick();
    }
}

void DisplayUI::HandleBlinkTick() {
    if (!face_visible_ || current_emotion_ == "sleepy") {
        // Gentle Zzz floating animation when sleeping
        if (face_visible_ && current_emotion_ == "sleepy" && lbl_zzz_) {
            ++blink_tick_counter_;
            int y_shift = (blink_tick_counter_ / 6) % 2 == 0 ? 4 : 10;
            lv_obj_align(static_cast<lv_obj_t*>(lbl_zzz_), LV_ALIGN_TOP_RIGHT, -10, y_shift);
        }
        return;
    }

    auto* eye_l = static_cast<lv_obj_t*>(eye_left_);
    auto* eye_r = static_cast<lv_obj_t*>(eye_right_);
    auto* shine_l = static_cast<lv_obj_t*>(shine_left_);
    auto* shine_r = static_cast<lv_obj_t*>(shine_right_);

    // Subtle cheerful sparkle pulse on encouraging/cheering
    if (current_emotion_ == "encouraging" || current_emotion_ == "cheering") {
        ++blink_tick_counter_;
        if (blink_tick_counter_ % 5 == 0) {
            bool big = ((blink_tick_counter_ / 5) % 2) == 0;
            int sz = big ? 15 : 10;
            lv_obj_set_size(shine_l, sz, sz);
            lv_obj_set_size(shine_r, sz, sz);
        }
    }

    // For crescent-eye modes (`happy`/`loving`), gently pulse cheek blush instead of eyelid close
    if (current_emotion_ == "happy" || current_emotion_ == "loving") {
        return;
    }

    if (blink_closed_) {
        // Re-open eyes after 1 tick (~100ms blink duration)
        blink_closed_ = false;
        ApplyEmotionVisuals(current_emotion_);
        blink_tick_counter_ = 0;
        // Randomize next blink between 3.0s and 5.0s (30..50 ticks)
        next_blink_ticks_ = 30 + static_cast<int>(esp_random() % 21);
        return;
    }

    ++blink_tick_counter_;
    if (blink_tick_counter_ >= next_blink_ticks_) {
        blink_closed_ = true;
        lv_obj_set_height(eye_l, 5);
        lv_obj_set_height(eye_r, 5);
        lv_obj_add_flag(shine_l, LV_OBJ_FLAG_HIDDEN);
        lv_obj_add_flag(shine_r, LV_OBJ_FLAG_HIDDEN);
    }
}

void DisplayUI::ShowFace(const std::string& emotion, const std::string& status_text) {
    if (!lvgl_port_lock(100)) return;
    face_visible_ = true;
    blink_closed_ = false;
    lv_obj_clear_flag(static_cast<lv_obj_t*>(face_box_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(static_cast<lv_obj_t*>(lbl_big_overlay_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(static_cast<lv_obj_t*>(bar_ota_), LV_OBJ_FLAG_HIDDEN);

    ApplyEmotionVisuals(emotion);
    const std::string clean_status = SanitizeForDisplay(status_text);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_status_), clean_status.c_str());
    lvgl_port_unlock();
}

void DisplayUI::ShowSubtitle(const std::string& text) {
    if (!lvgl_port_lock(100)) return;
    const std::string clean_sub = SanitizeForDisplay(text);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_subtitle_), clean_sub.c_str());
    lvgl_port_unlock();
}

void DisplayUI::ShowWifiPortal(const std::string& ap_ssid) {
    if (!lvgl_port_lock(100)) return;
    face_visible_ = false;
    lv_obj_add_flag(static_cast<lv_obj_t*>(face_box_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(static_cast<lv_obj_t*>(bar_ota_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(static_cast<lv_obj_t*>(lbl_big_overlay_), LV_OBJ_FLAG_HIDDEN);

    lv_label_set_text(static_cast<lv_obj_t*>(lbl_status_), "Cau hinh Wi-Fi");
    lv_obj_set_style_text_color(static_cast<lv_obj_t*>(lbl_big_overlay_), lv_color_hex(0x38BDF8), 0);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_big_overlay_), "Wi-Fi");
    const std::string msg = SanitizeForDisplay("Ket noi: " + ap_ssid + "\nhttp://192.168.4.1");
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_subtitle_), msg.c_str());
    lvgl_port_unlock();
}

void DisplayUI::ShowActivationCode(const std::string& six_digit_code) {
    if (!lvgl_port_lock(100)) return;
    face_visible_ = false;
    lv_obj_add_flag(static_cast<lv_obj_t*>(face_box_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(static_cast<lv_obj_t*>(bar_ota_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(static_cast<lv_obj_t*>(lbl_big_overlay_), LV_OBJ_FLAG_HIDDEN);

    lv_label_set_text(static_cast<lv_obj_t*>(lbl_status_), "Ma kich hoat EduBot");
    lv_obj_set_style_text_color(static_cast<lv_obj_t*>(lbl_big_overlay_), lv_color_hex(0xFBBF24), 0);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_big_overlay_), six_digit_code.c_str());
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_subtitle_), "Nhap ma 6 so tren Web EduBot AI");
    lvgl_port_unlock();
}

void DisplayUI::ShowOtaProgress(int percent, const std::string& version) {
    if (!lvgl_port_lock(100)) return;
    face_visible_ = false;
    lv_obj_add_flag(static_cast<lv_obj_t*>(face_box_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(static_cast<lv_obj_t*>(lbl_big_overlay_), LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(static_cast<lv_obj_t*>(bar_ota_), LV_OBJ_FLAG_HIDDEN);

    const int clamped = std::clamp(percent, 0, 100);
    lv_bar_set_value(static_cast<lv_obj_t*>(bar_ota_), clamped, LV_ANIM_OFF);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_status_), ("OTA v" + SanitizeForDisplay(version)).c_str());
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%d%%", clamped);
    lv_obj_set_style_text_color(static_cast<lv_obj_t*>(lbl_big_overlay_), lv_color_hex(0x34D399), 0);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_big_overlay_), buf);
    lv_label_set_text(static_cast<lv_obj_t*>(lbl_subtitle_), "Dang cap nhat, khong tat nguon...");
    lvgl_port_unlock();
}

}  // namespace edubot::display
