#include "hal_battery.h"

#include <algorithm>
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#include "board_config.h"

namespace edubot::hal {

static constexpr const char* kTag = "HAL_BAT";

esp_err_t HalBattery::Init() {
    // GPIO 1 maps to ADC1_CHANNEL_0 on ESP32-S3 -> 100% immune to Wi-Fi ADC2 contention
    adc_unit_t unit = ADC_UNIT_1;
    adc_channel_t chan = ADC_CHANNEL_0;
    ESP_ERROR_CHECK(adc_oneshot_io_to_channel(board::kPinBatteryAdc, &unit, &chan));
    adc_channel_ = static_cast<int>(chan);

    adc_oneshot_unit_init_cfg_t init_cfg = {};
    init_cfg.unit_id = unit;
    adc_oneshot_unit_handle_t handle = nullptr;
    esp_err_t err = adc_oneshot_new_unit(&init_cfg, &handle);
    if (err != ESP_OK) {
        ESP_LOGW(kTag, "Battery ADC1 init skipped (%s)", esp_err_to_name(err));
        return err;
    }

    adc_oneshot_chan_cfg_t chan_cfg = {};
    chan_cfg.bitwidth = ADC_BITWIDTH_DEFAULT;
    chan_cfg.atten = ADC_ATTEN_DB_12;
    ESP_ERROR_CHECK(adc_oneshot_config_channel(handle, chan, &chan_cfg));
    adc_handle_ = handle;

    adc_cali_curve_fitting_config_t cali_cfg = {};
    cali_cfg.unit_id = unit;
    cali_cfg.chan = chan;
    cali_cfg.atten = ADC_ATTEN_DB_12;
    cali_cfg.bitwidth = ADC_BITWIDTH_DEFAULT;
    adc_cali_handle_t cali = nullptr;
    if (adc_cali_create_scheme_curve_fitting(&cali_cfg, &cali) == ESP_OK) {
        cali_handle_ = cali;
    }
    ESP_LOGI(kTag, "Initialized Battery ADC1 on GPIO %d (unit=%d ch=%d, Wi-Fi safe)",
             board::kPinBatteryAdc, unit, adc_channel_);
    return ESP_OK;
}

int HalBattery::ReadMillivolts() {
    if (!adc_handle_) return 4200;
    int raw = 0;
    esp_err_t err = adc_oneshot_read(
        static_cast<adc_oneshot_unit_handle_t>(adc_handle_),
        static_cast<adc_channel_t>(adc_channel_),
        &raw);
    if (err != ESP_OK) {
        // ADC2 may temporarily return ESP_ERR_TIMEOUT during active Wi-Fi TX; keep cached reading
        return 3000 + (last_percent_ * 12);
    }

    int mv = (raw * 3300) / 4095;
    if (cali_handle_) {
        adc_cali_raw_to_voltage(static_cast<adc_cali_handle_t>(cali_handle_), raw, &mv);
    }
    // 100k / 100k voltage divider -> VBAT = 2 * V_ADC
    return mv * 2;
}

int HalBattery::ReadPercent() {
    const int mv = ReadMillivolts();
    // Standard 1S Li-Ion discharge range: 3300mV (0%) -> 4200mV (100%)
    int pct = ((mv - 3300) * 100) / (4200 - 3300);
    last_percent_ = std::clamp(pct, 0, 100);
    return last_percent_;
}

}  // namespace edubot::hal
