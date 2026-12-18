#pragma once

#include "esp_err.h"

namespace edubot::hal {

class HalBattery {
public:
    esp_err_t Init();
    int ReadPercent();
    int ReadMillivolts();

private:
    void* adc_handle_ = nullptr;
    void* cali_handle_ = nullptr;
    int adc_channel_ = 0;  // ADC1_CHANNEL_0 (GPIO 1)
    int last_percent_ = 100;
};

}  // namespace edubot::hal
