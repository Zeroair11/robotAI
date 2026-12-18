#pragma once

#include <cstdint>
#include <string>
#include "esp_err.h"

namespace edubot::hal {

class HalRgbLed {
public:
    esp_err_t Init();
    void SetColor(uint8_t r, uint8_t g, uint8_t b, const std::string& pattern = "solid");
    void Off();

private:
    void* strip_handle_ = nullptr;
};

}  // namespace edubot::hal
