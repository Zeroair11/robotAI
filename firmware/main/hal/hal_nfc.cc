#include "hal_nfc.h"

#include <cstdio>
#include <cstring>
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "board_config.h"

namespace edubot::hal {

static constexpr const char* kTag = "HAL_NFC";
static constexpr uint16_t kPn532I2cAddr = 0x24;
static constexpr int64_t kDebounceUs = 2500000;  // 2.5s debounce between repeated swipes

HalNfcReader::~HalNfcReader() {
    running_.store(false);
    if (i2c_dev_) {
        i2c_master_bus_rm_device(static_cast<i2c_master_dev_handle_t>(i2c_dev_));
        i2c_dev_ = nullptr;
    }
    if (i2c_bus_) {
        i2c_del_master_bus(static_cast<i2c_master_bus_handle_t>(i2c_bus_));
        i2c_bus_ = nullptr;
    }
}

esp_err_t HalNfcReader::Init(CardScannedCallback on_card_scanned) {
    on_card_scanned_ = std::move(on_card_scanned);

#ifndef CONFIG_EDUBOT_ENABLE_NFC
    ESP_LOGI(kTag, "PN532 NFC reader disabled in Kconfig (CONFIG_EDUBOT_ENABLE_NFC=n)");
    available_.store(false);
    return ESP_OK;
#else
    i2c_master_bus_config_t bus_cfg = {};
    bus_cfg.i2c_port = board::kI2cPort;
    bus_cfg.sda_io_num = board::kPinI2cSda;
    bus_cfg.scl_io_num = board::kPinI2cScl;
    bus_cfg.clk_source = I2C_CLK_SRC_DEFAULT;
    bus_cfg.glitch_ignore_cnt = 7;
    bus_cfg.flags.enable_internal_pullup = true;

    i2c_master_bus_handle_t bus = nullptr;
    if (i2c_new_master_bus(&bus_cfg, &bus) != ESP_OK || !bus) {
        ESP_LOGW(kTag, "I2C bus init failed on GPIO%d/%d; NFC skipped safely",
                 board::kPinI2cSda, board::kPinI2cScl);
        return ESP_OK;
    }
    i2c_bus_ = bus;

    // Non-fatal probe so boards without PN532 attached continue booting normally
    if (i2c_master_probe(bus, kPn532I2cAddr, 100) != ESP_OK) {
        ESP_LOGW(kTag, "No PN532 NFC module detected at I2C 0x%02X (GPIO%d/%d); continuing without NFC",
                 kPn532I2cAddr, board::kPinI2cSda, board::kPinI2cScl);
        return ESP_OK;
    }

    i2c_device_config_t dev_cfg = {};
    dev_cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
    dev_cfg.device_address = kPn532I2cAddr;
    dev_cfg.scl_speed_hz = 100000;

    i2c_master_dev_handle_t dev = nullptr;
    if (i2c_master_bus_add_device(bus, &dev_cfg, &dev) != ESP_OK || !dev) {
        ESP_LOGW(kTag, "Failed attaching PN532 device handle; continuing without NFC");
        return ESP_OK;
    }
    i2c_dev_ = dev;

    if (!ProbePn532() || !ConfigureSam()) {
        ESP_LOGW(kTag, "PN532 handshake failed on I2C 0x%02X; disabling NFC gracefully", kPn532I2cAddr);
        return ESP_OK;
    }

    available_.store(true);
    running_.store(true);
    xTaskCreate(PollTask, "nfc_poll", 3072, this, 4, nullptr);
    ESP_LOGI(kTag, "PN532 NFC reader active on I2C GPIO%d(SDA)/GPIO%d(SCL)",
             board::kPinI2cSda, board::kPinI2cScl);
    return ESP_OK;
#endif
}

bool HalNfcReader::SendCommand(
    const uint8_t* cmd, size_t cmd_len, uint8_t* resp_buf, size_t resp_cap, size_t& out_len) {
    out_len = 0;
    if (!i2c_dev_ || !cmd || cmd_len == 0 || cmd_len > 32) return false;
    auto dev = static_cast<i2c_master_dev_handle_t>(i2c_dev_);

    // Build standard PN532 Normal Information Frame: 00 00 FF LEN LCS TFI DATA... DCS 00
    uint8_t frame[48];
    const uint8_t len = static_cast<uint8_t>(cmd_len + 1);  // TFI + cmd
    const uint8_t lcs = static_cast<uint8_t>(0x00 - len);
    frame[0] = 0x00;
    frame[1] = 0x00;
    frame[2] = 0xFF;
    frame[3] = len;
    frame[4] = lcs;
    frame[5] = 0xD4;  // Host -> PN532
    uint8_t sum = 0xD4;
    for (size_t i = 0; i < cmd_len; ++i) {
        frame[6 + i] = cmd[i];
        sum = static_cast<uint8_t>(sum + cmd[i]);
    }
    frame[6 + cmd_len] = static_cast<uint8_t>(0x00 - sum);
    frame[7 + cmd_len] = 0x00;

    if (i2c_master_transmit(dev, frame, 8 + cmd_len, 100) != ESP_OK) {
        return false;
    }

    // Wait for PN532 ready status byte (0x01) + ACK frame
    uint8_t ack[7] = {0};
    bool ready = false;
    for (int attempt = 0; attempt < 15; ++attempt) {
        vTaskDelay(pdMS_TO_TICKS(10));
        if (i2c_master_receive(dev, ack, sizeof(ack), 50) == ESP_OK && ack[0] == 0x01) {
            ready = (ack[1] == 0x00 && ack[2] == 0x00 && ack[3] == 0xFF && ack[4] == 0x00 && ack[5] == 0xFF);
            break;
        }
    }
    if (!ready) return false;

    // Wait for PN532 response frame
    uint8_t raw[64] = {0};
    for (int attempt = 0; attempt < 25; ++attempt) {
        vTaskDelay(pdMS_TO_TICKS(10));
        if (i2c_master_receive(dev, raw, sizeof(raw), 80) == ESP_OK && raw[0] == 0x01) {
            if (raw[1] == 0x00 && raw[2] == 0x00 && raw[3] == 0xFF) {
                const uint8_t resp_len = raw[4];
                if (resp_len >= 2 && resp_len <= 50 && raw[6] == 0xD5) {
                    const size_t payload_len = resp_len - 1;  // exclude TFI 0xD5
                    const size_t copy_len = (payload_len < resp_cap) ? payload_len : resp_cap;
                    std::memcpy(resp_buf, raw + 7, copy_len);
                    out_len = copy_len;
                    return true;
                }
            }
            return false;
        }
    }
    return false;
}

bool HalNfcReader::ProbePn532() {
    static constexpr uint8_t kGetFwCmd[1] = {0x02};
    uint8_t resp[16] = {0};
    size_t len = 0;
    if (!SendCommand(kGetFwCmd, sizeof(kGetFwCmd), resp, sizeof(resp), len) || len < 5 || resp[0] != 0x03) {
        return false;
    }
    ESP_LOGI(kTag, "Found PN532 IC=0x%02X Ver=%u.%u", resp[1], resp[2], resp[3]);
    return true;
}

bool HalNfcReader::ConfigureSam() {
    // SAMConfiguration: Normal mode (0x01), timeout 50ms*20 = 1s (0x14), IRQ enabled (0x01)
    static constexpr uint8_t kSamCmd[4] = {0x14, 0x01, 0x14, 0x01};
    uint8_t resp[8] = {0};
    size_t len = 0;
    return SendCommand(kSamCmd, sizeof(kSamCmd), resp, sizeof(resp), len) && len >= 1 && resp[0] == 0x15;
}

bool HalNfcReader::PollTypeAUid(std::string& out_uid) {
    // InListPassiveTarget: MaxTg=1, BrTy=0x00 (106 kbps ISO14443A / MIFARE / NTAG)
    static constexpr uint8_t kPollCmd[3] = {0x4A, 0x01, 0x00};
    uint8_t resp[32] = {0};
    size_t len = 0;
    if (!SendCommand(kPollCmd, sizeof(kPollCmd), resp, sizeof(resp), len)) {
        return false;
    }
    // Response format: 0x4B, NbTg, Tg, SENS_RES(2), SEL_RES(1), NFCIDLength, NFCID...
    if (len < 8 || resp[0] != 0x4B || resp[1] < 1) {
        return false;
    }
    const uint8_t uid_len = resp[6];
    if (uid_len == 0 || uid_len > 10 || static_cast<size_t>(7 + uid_len) > len) {
        return false;
    }

    char buf[48] = {0};
    size_t offset = 0;
    for (uint8_t i = 0; i < uid_len; ++i) {
        offset += static_cast<size_t>(std::snprintf(
            buf + offset, sizeof(buf) - offset, i == 0 ? "%02X" : ":%02X", resp[7 + i]));
    }
    out_uid.assign(buf);
    return true;
}

void HalNfcReader::PollTask(void* arg) {
    auto* self = static_cast<HalNfcReader*>(arg);
    while (self->running_.load()) {
        std::string uid;
        if (self->PollTypeAUid(uid)) {
            const int64_t now = esp_timer_get_time();
            if (uid != self->last_uid_ || (now - self->last_scan_us_) >= kDebounceUs) {
                self->last_uid_ = uid;
                self->last_scan_us_ = now;
                ESP_LOGI(kTag, "NFC Card scanned: UID=%s", uid.c_str());
                if (self->on_card_scanned_) {
                    self->on_card_scanned_(uid);
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(250));
    }
    vTaskDelete(nullptr);
}

}  // namespace edubot::hal
