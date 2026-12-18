#pragma once

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "driver/spi_master.h"

// =============================================================================
// EduBot AI — Master Pinout for ESP32-S3-WROOM-1-N16R8 (16MB Flash, 8MB Octal PSRAM)
// Mirrors docs/hardware_wiring.md 100%.
//
// FORBIDDEN GPIOs on ESP32-S3 N16R8 (NEVER USE):
//   - GPIO 35, 36, 37 : Octal SPI PSRAM 8MB (using causes crash / bootloop!)
//   - GPIO 26 .. 32   : Internal 16MB SPI Flash
//   - GPIO 19, 20     : Native USB D- / D+ (reserved for flashing & debug)
//   - GPIO 43, 44     : UART0 TXD0 / RXD0
//   - GPIO 45, 46     : Strapping pins
// =============================================================================

namespace edubot::board {

inline constexpr const char* kBoardProfile = "esp32s3-n16r8";
inline constexpr const char* kChipModel = "esp32s3";
inline constexpr int kFlashSizeMB = 16;
inline constexpr int kPsramSizeMB = 8;

// --- Mic INMP441 (I2S_NUM_0 RX, VDD: 3.3V, L/R: GND) ---
inline constexpr i2s_port_t kMicI2sPort = I2S_NUM_0;
inline constexpr gpio_num_t kPinMicSck = GPIO_NUM_4;
inline constexpr gpio_num_t kPinMicWs = GPIO_NUM_5;
inline constexpr gpio_num_t kPinMicSd = GPIO_NUM_6;

// --- Speaker + Amp MAX98357A (I2S_NUM_1 TX, VIN: 5V, 4-Ohm 3W Speaker) ---
inline constexpr i2s_port_t kSpkI2sPort = I2S_NUM_1;
inline constexpr gpio_num_t kPinSpkBclk = GPIO_NUM_15;
inline constexpr gpio_num_t kPinSpkLrc = GPIO_NUM_16;
inline constexpr gpio_num_t kPinSpkDin = GPIO_NUM_7;
inline constexpr gpio_num_t kPinAmpEnable = GPIO_NUM_17;  // SD pin: HIGH=on, LOW=sleep/pop-suppress

// --- TFT Display ST7789 / GC9A01 (SPI2_HOST, VCC: 3.3V) ---
inline constexpr spi_host_device_t kDisplaySpiHost = SPI2_HOST;
inline constexpr gpio_num_t kPinLcdSclk = GPIO_NUM_12;
inline constexpr gpio_num_t kPinLcdMosi = GPIO_NUM_11;
inline constexpr gpio_num_t kPinLcdCs = GPIO_NUM_10;
inline constexpr gpio_num_t kPinLcdDc = GPIO_NUM_9;
inline constexpr gpio_num_t kPinLcdRst = GPIO_NUM_14;
inline constexpr gpio_num_t kPinLcdBlk = GPIO_NUM_13;  // PWM backlight for night dimming

// --- Buttons & Capacitive Touch ---
inline constexpr gpio_num_t kPinBtnPtt = GPIO_NUM_0;       // Active Low (PTT / Barge-in / 5s Wi-Fi reset)
inline constexpr gpio_num_t kPinBtnVolUp = GPIO_NUM_18;    // Active Low (Digital Pull-up, swapped with BAT_ADC)
inline constexpr gpio_num_t kPinBtnVolDown = GPIO_NUM_2;   // Active Low (Optional)
inline constexpr gpio_num_t kPinTouchHead = GPIO_NUM_8;    // TTP223 Active High (head pat)

// --- RGB LED WS2812 (RMT) ---
inline constexpr gpio_num_t kPinLedRgb = GPIO_NUM_48;
inline constexpr int kLedRgbCount = 1;

// --- I2C Expansion & Battery ADC ---
inline constexpr i2c_port_num_t kExpansionI2cPort = I2C_NUM_0;
inline constexpr gpio_num_t kPinI2cSda = GPIO_NUM_41;
inline constexpr gpio_num_t kPinI2cScl = GPIO_NUM_42;
inline constexpr gpio_num_t kPinBatteryAdc = GPIO_NUM_1;   // ADC1_CHANNEL_0 (Wi-Fi safe!) 100k/100k divider from VBAT

// Compile-time safety guard against forbidden ESP32-S3 N16R8 GPIOs
constexpr bool IsSafeN16R8Pin(gpio_num_t pin) {
    const int p = static_cast<int>(pin);
    const bool is_octal_psram = (p >= 35 && p <= 37);
    const bool is_spi_flash = (p >= 26 && p <= 32);
    const bool is_usb_native = (p == 19 || p == 20);
    const bool is_uart0 = (p == 43 || p == 44);
    const bool is_strapping = (p == 45 || p == 46);
    return !(is_octal_psram || is_spi_flash || is_usb_native || is_uart0 || is_strapping);
}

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

}  // namespace edubot::board
