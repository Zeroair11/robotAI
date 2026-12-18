#pragma once

#include <atomic>
#include <cstdint>
#include <functional>
#include <string>
#include "esp_err.h"

namespace edubot::hal {

/**
 * Optional PN532 NFC/RFID reader driver over I2C (SDA=GPIO 41, SCL=GPIO 42).
 * - Controlled by CONFIG_EDUBOT_ENABLE_NFC in menuconfig.
 * - Probes PN532 (0x24) at boot; if absent, skips silently so robot boots cleanly without NFC hardware.
 * - Emits normalized uppercase hex UIDs (e.g. "04:A1:2B:01") with 2.5s debounce.
 */
class HalNfcReader {
public:
    using CardScannedCallback = std::function<void(const std::string& uid)>;

    ~HalNfcReader();

    esp_err_t Init(CardScannedCallback on_card_scanned);
    bool IsAvailable() const { return available_.load(); }

private:
    static void PollTask(void* arg);
    bool ProbePn532();
    bool ConfigureSam();
    bool PollTypeAUid(std::string& out_uid);
    bool SendCommand(const uint8_t* cmd, size_t cmd_len, uint8_t* resp_buf, size_t resp_cap, size_t& out_len);

    CardScannedCallback on_card_scanned_;
    std::atomic<bool> available_{false};
    std::atomic<bool> running_{false};
    void* i2c_bus_ = nullptr;
    void* i2c_dev_ = nullptr;
    std::string last_uid_;
    int64_t last_scan_us_ = 0;
};

}  // namespace edubot::hal
