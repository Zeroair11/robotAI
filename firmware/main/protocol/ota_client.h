#pragma once

#include <functional>
#include <string>
#include "esp_err.h"

namespace edubot::protocol {

struct OtaCheckResult {
    bool ok = false;
    bool activated = false;
    std::string activation_code;
    std::string device_id;
    std::string ws_url;
    std::string ws_token;
    bool has_firmware_update = false;
    std::string latest_version;
    std::string firmware_url;
    std::string expected_sha256;
    int firmware_size_bytes = 0;
};

class OtaClient {
public:
    using ProgressCallback = std::function<void(int percent, const std::string& version)>;

    OtaCheckResult CheckActivationAndOta(const std::string& server_base_url, const std::string& mac_address);

    // Streams firmware into inactive Dual-OTA slot, verifies SHA-256, sets boot partition & reboots
    esp_err_t PerformOtaUpdate(const OtaCheckResult& info, ProgressCallback on_progress);

    // Marks running OTA firmware healthy so ESP-IDF bootloader cancels rollback
    static void ConfirmRunningFirmwareValid();
};

}  // namespace edubot::protocol
