#pragma once

#include <cstddef>
#include <cstdint>
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "sdkconfig.h"

// =============================================================================
// EduBot AI — Unified Firmware Configuration (SINGLE SOURCE OF TRUTH)
// Target Board: ESP32-S3-WROOM-1-N16R8 (16MB Flash, 8MB Octal SPI PSRAM)
//
// ALL hardware pins, peripheral timings, audio/protocol parameters, and network
// defaults live in THIS SINGLE FILE.
//
// Synced with:
//   - config/system.config.yaml  (verified via firmware/scripts/sync_config.py)
//   - docs/hardware_wiring.md    (100% pinout parity)
//   - firmware/main/Kconfig.projbuild (runtime overrides via idf.py menuconfig)
// =============================================================================

namespace edubot::config {

// =============================================================================
// [1] BOARD & FORBIDDEN PINS GUARD (ESP32-S3 N16R8)
// =============================================================================
// FORBIDDEN GPIOs on ESP32-S3-WROOM-1-N16R8 (NEVER USE):
//   - GPIO 35, 36, 37 : Octal SPI PSRAM 8MB (R8) -> causes crash / bootloop!
//   - GPIO 26 .. 32   : Internal 16MB SPI Flash (N16)
//   - GPIO 19, 20     : Native USB D- / D+ (flashing & JTAG/CDC debug)
//   - GPIO 43, 44     : UART0 TXD0 / RXD0 (Serial Monitor)
//   - GPIO 45, 46     : Strapping pins (VDD_SPI / boot mode)

constexpr bool IsSafeN16R8Pin(gpio_num_t pin) {
    const int p = static_cast<int>(pin);
    const bool is_octal_psram = (p >= 35 && p <= 37);
    const bool is_spi_flash = (p >= 26 && p <= 32);
    const bool is_usb_native = (p == 19 || p == 20);
    const bool is_uart0 = (p == 43 || p == 44);
    const bool is_strapping = (p == 45 || p == 46);
    return !(is_octal_psram || is_spi_flash || is_usb_native || is_uart0 || is_strapping);
}

// =============================================================================
// [2] PINOUT MAP (21 Safe GPIOs — Edit ONLY here if your wiring differs!)
// =============================================================================

// --- 2.1. Mic INMP441 (I2S_NUM_0 RX | VDD: 3.3V, L/R: GND) ---
inline constexpr i2s_port_t kMicI2sPort = I2S_NUM_0;
inline constexpr gpio_num_t kPinMicSck = GPIO_NUM_4;
inline constexpr gpio_num_t kPinMicWs = GPIO_NUM_5;
inline constexpr gpio_num_t kPinMicSd = GPIO_NUM_6;

// --- 2.2. Speaker + Amp MAX98357A (I2S_NUM_1 TX | VIN: 5V, 4-Ohm 3W Speaker) ---
inline constexpr i2s_port_t kSpkI2sPort = I2S_NUM_1;
inline constexpr gpio_num_t kPinSpkBclk = GPIO_NUM_15;
inline constexpr gpio_num_t kPinSpkLrc = GPIO_NUM_16;
inline constexpr gpio_num_t kPinSpkDin = GPIO_NUM_7;
inline constexpr gpio_num_t kPinAmpEnable = GPIO_NUM_17;  // SD pin: HIGH=ON, LOW=OFF/pop-suppress

// --- 2.3. TFT Display ST7789 / GC9A01 (SPI2_HOST | VCC: 3.3V) ---
inline constexpr spi_host_device_t kDisplaySpiHost = SPI2_HOST;
inline constexpr gpio_num_t kPinLcdSclk = GPIO_NUM_12;
inline constexpr gpio_num_t kPinLcdMosi = GPIO_NUM_11;
inline constexpr gpio_num_t kPinLcdCs = GPIO_NUM_10;
inline constexpr gpio_num_t kPinLcdDc = GPIO_NUM_9;
inline constexpr gpio_num_t kPinLcdRst = GPIO_NUM_14;
inline constexpr gpio_num_t kPinLcdBlk = GPIO_NUM_13;     // LEDC PWM night-dimming backlight

// --- 2.4. Buttons & Capacitive Head-Pat Touch ---
inline constexpr gpio_num_t kPinBtnPtt = GPIO_NUM_0;      // Active Low (PTT / Barge-in / Hold 5s reset Wi-Fi)
inline constexpr gpio_num_t kPinBtnVolUp = GPIO_NUM_18;   // Active Low (Optional, digital pull-up)
inline constexpr gpio_num_t kPinBtnVolDown = GPIO_NUM_2;  // Active Low (Optional, digital pull-up)
inline constexpr gpio_num_t kPinTouchHead = GPIO_NUM_8;   // TTP223 Active High (Head pat / Offline Lullaby)

// --- 2.5. RGB LED WS2812 (RMT) ---
inline constexpr gpio_num_t kPinLedRgb = GPIO_NUM_48;     // Onboard DevKitC-1 N16R8 LED or external WS2812

// --- 2.6. I2C Expansion (PN532 NFC) & Battery ADC1 ---
inline constexpr i2c_port_num_t kI2cPort = I2C_NUM_0;
inline constexpr gpio_num_t kPinI2cSda = GPIO_NUM_41;     // PN532 NFC SDA (or I2C sensors)
inline constexpr gpio_num_t kPinI2cScl = GPIO_NUM_42;     // PN532 NFC SCL
inline constexpr gpio_num_t kPinBatteryAdc = GPIO_NUM_1;  // ADC1_CHANNEL_0 (Wi-Fi safe!) 100k/100k divider

// Compile-time forbidden-pin verification across all 21 GPIOs
static_assert(IsSafeN16R8Pin(kPinMicSck), "kPinMicSck violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinMicWs), "kPinMicWs violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinMicSd), "kPinMicSd violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinSpkBclk), "kPinSpkBclk violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinSpkLrc), "kPinSpkLrc violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinSpkDin), "kPinSpkDin violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinAmpEnable), "kPinAmpEnable violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdSclk), "kPinLcdSclk violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdMosi), "kPinLcdMosi violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdCs), "kPinLcdCs violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdDc), "kPinLcdDc violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdRst), "kPinLcdRst violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLcdBlk), "kPinLcdBlk violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinBtnPtt), "kPinBtnPtt violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinBtnVolUp), "kPinBtnVolUp violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinBtnVolDown), "kPinBtnVolDown violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinTouchHead), "kPinTouchHead violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinLedRgb), "kPinLedRgb violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinI2cSda), "kPinI2cSda violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinI2cScl), "kPinI2cScl violates N16R8 forbidden GPIO rule");
static_assert(IsSafeN16R8Pin(kPinBatteryAdc), "kPinBatteryAdc violates N16R8 forbidden GPIO rule");

// =============================================================================
// [3] DISPLAY & PERIPHERAL PARAMS
// =============================================================================

// --- TFT Display & Backlight PWM ---
#ifdef CONFIG_EDUBOT_DISPLAY_WIDTH
inline constexpr int kDisplayWidth = CONFIG_EDUBOT_DISPLAY_WIDTH;
#else
inline constexpr int kDisplayWidth = 240;
#endif
#ifdef CONFIG_EDUBOT_DISPLAY_HEIGHT
inline constexpr int kDisplayHeight = CONFIG_EDUBOT_DISPLAY_HEIGHT;
#else
inline constexpr int kDisplayHeight = 240;
#endif
inline constexpr int kDisplaySpiClockHz = 40 * 1000 * 1000;  // 40 MHz SPI
inline constexpr int kDisplayBufferLines = 40;
inline constexpr ledc_timer_t kBacklightLedcTimer = LEDC_TIMER_0;
inline constexpr ledc_channel_t kBacklightLedcChannel = LEDC_CHANNEL_0;
inline constexpr uint32_t kBacklightPwmFreqHz = 5000;        // 5 kHz flicker-free PWM
inline constexpr int kBacklightDefaultPercent = 85;
inline constexpr int kBacklightListenPercent = 95;
inline constexpr int kBacklightSleepPercent = 12;
inline constexpr int kBacklightLullabyPercent = 18;

// --- WS2812 RGB LED ---
inline constexpr int kLedRgbCount = 1;
inline constexpr uint32_t kLedRmtResolutionHz = 10 * 1000 * 1000;  // 10 MHz RMT
inline constexpr int kLedMaxBrightnessPercent = 40;                // Soft brightness for children's eyes

// --- Buttons, Touch & Volume ---
inline constexpr uint32_t kButtonPollIntervalMs = 30;
inline constexpr int64_t kButtonWifiResetHoldMs = 5000;  // Hold PTT 5s to clear Wi-Fi NVS
inline constexpr int kVolumeStepPercent = 5;

// --- Battery ADC1 (1S Li-Ion via 100k/100k Voltage Divider) ---
inline constexpr int kBatteryDividerMultiplier = 2;  // VBAT = 2 * V_ADC
inline constexpr int kBatteryEmptyMv = 3300;         // 0% Li-Ion cutoff
inline constexpr int kBatteryFullMv = 4200;          // 100% Li-Ion full charge

// --- PN532 NFC/RFID over I2C ---
inline constexpr uint16_t kNfcPn532I2cAddr = 0x24;
inline constexpr uint32_t kI2cClockHz = 100000;         // 100 kHz standard mode for PN532 stability
inline constexpr uint32_t kNfcPollIntervalMs = 250;     // 4 Hz card scan
inline constexpr int64_t kNfcDebounceUs = 2500000;      // 2.5s debounce between repeated swipes

// --- I2S DMA & SPIFFS Offline Audio Storage ---
inline constexpr int kI2sDmaDescNum = 6;
inline constexpr int kI2sDmaFrameNum = 320;
inline constexpr const char* kSpiffsMountPath = "/storage";
inline constexpr const char* kSpiffsPartitionLabel = "storage";

// =============================================================================
// [4] AUDIO & PROTOCOL PARAMS (Synced 1:1 with config/system.config.yaml)
// =============================================================================
// <SYNC_FROM_SYSTEM_YAML_START>
inline constexpr const char* kBoardProfile = "esp32s3-n16r8";
inline constexpr const char* kChipModel = "esp32s3";
inline constexpr int kFlashSizeMB = 16;
inline constexpr int kPsramSizeMB = 8;

inline constexpr int kProtocolVersion = 1;
inline constexpr const char* kAudioFormat = "opus";
inline constexpr int kSampleRateHz = 16000;
inline constexpr int kChannels = 1;
inline constexpr int kFrameDurationMs = 60;
inline constexpr int kOpusBitrateBps = 24000;
inline constexpr int kYamlMaxVolumePercent = 75;
inline constexpr int kDefaultVolumePercent = 60;
inline constexpr uint32_t kTelemetryIntervalMs = 30000;
// <SYNC_FROM_SYSTEM_YAML_END>

inline constexpr int kSamplesPerFrame = (kSampleRateHz * kFrameDurationMs) / 1000;        // 960 samples
inline constexpr int kPcmBytesPerFrame = kSamplesPerFrame * kChannels * sizeof(int16_t);  // 1920 bytes
inline constexpr int kMaxOpusPacketBytes = 1024;

// Child hearing protection: hard cap <= kYamlMaxVolumePercent (75%)
#ifdef CONFIG_EDUBOT_MAX_VOLUME_PERCENT
inline constexpr int kMaxSafeVolumePercent =
    (CONFIG_EDUBOT_MAX_VOLUME_PERCENT > kYamlMaxVolumePercent)
        ? kYamlMaxVolumePercent
        : CONFIG_EDUBOT_MAX_VOLUME_PERCENT;
#else
inline constexpr int kMaxSafeVolumePercent = kYamlMaxVolumePercent;
#endif
static_assert(kMaxSafeVolumePercent <= 75, "Child safety: max speaker volume must not exceed 75%");

// PSRAM RingBuffer capacities (8MB Octal PSRAM)
inline constexpr size_t kSpeakerRingBufferBytes = 96 * 1024;   // ~3.0s of 16kHz mono PCM16
inline constexpr size_t kMicRingBufferBytes = 64 * 1024;
inline constexpr size_t kAecRefRingBufferBytes = 32 * 1024;    // 2-channel ESP-SR AEC speaker reference

// =============================================================================
// [5] NETWORK, CAPTIVE PORTAL & OTA DEFAULTS (Overridable via idf.py menuconfig)
// =============================================================================
#ifdef CONFIG_EDUBOT_FIRMWARE_VERSION
inline constexpr const char* kFirmwareVersion = CONFIG_EDUBOT_FIRMWARE_VERSION;
#else
inline constexpr const char* kFirmwareVersion = "1.0.0";
#endif

#ifdef CONFIG_EDUBOT_OTA_URL
inline constexpr const char* kDefaultOtaServerUrl = CONFIG_EDUBOT_OTA_URL;
#else
inline constexpr const char* kDefaultOtaServerUrl = "http://192.168.1.5:8000";
#endif

#ifdef CONFIG_EDUBOT_WIFI_AP_PREFIX
inline constexpr const char* kWifiApPrefix = CONFIG_EDUBOT_WIFI_AP_PREFIX;
#else
inline constexpr const char* kWifiApPrefix = "EduBot-";
#endif

#ifdef CONFIG_EDUBOT_DEFAULT_LANGUAGE
inline constexpr const char* kDefaultLanguage = CONFIG_EDUBOT_DEFAULT_LANGUAGE;
#else
inline constexpr const char* kDefaultLanguage = "vi";
#endif

inline constexpr const char* kNvsNamespace = "edubot_cfg";
inline constexpr int kWifiStaMaxRetries = 8;
inline constexpr uint32_t kWifiConnectTimeoutMs = 20000;
inline constexpr uint16_t kCaptiveDnsPort = 53;
inline constexpr uint8_t kCaptivePortalIp[4] = {192, 168, 4, 1};
inline constexpr uint32_t kActivationPollIntervalMs = 5000;
inline constexpr uint32_t kOtaCheckTimeoutMs = 10000;
inline constexpr uint32_t kOtaDownloadTimeoutMs = 20000;
inline constexpr uint32_t kWsReconnectTimeoutMs = 4000;
inline constexpr uint32_t kWsNetworkTimeoutMs = 10000;
inline constexpr size_t kWsBufferSizeBytes = 4096;

}  // namespace edubot::config
