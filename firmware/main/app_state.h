#pragma once

#include <atomic>
#include <string>
#include "audio_pipeline.h"
#include "display_ui.h"
#include "hal_battery.h"
#include "hal_button.h"
#include "hal_i2s.h"
#include "hal_led.h"
#include "hal_nfc.h"
#include "mcp_server.h"
#include "ota_client.h"
#include "wifi_manager.h"
#include "ws_client.h"

namespace edubot {

enum class DeviceState {
    kWifiConfig,
    kActivating,
    kOtaUpdating,
    kIdle,
    kListening,
    kThinking,
    kSpeaking,
    kSleeping,
};

class EduBotApp {
public:
    EduBotApp();
    void Run();

private:
    void TransitionTo(DeviceState next_state);
    std::string StateName(DeviceState st) const;

    void OnInputEvent(hal::InputEvent evt);
    void OnWakeWord();
    void OnNfcCard(const std::string& uid);
    void StartOfflineLullaby();
    void OnWsJson(const std::string& json_text);
    void OnWsBinary(const uint8_t* data, size_t len);
    void EnterSleep(const std::string& reason);
    void WakeFromSleep();

    hal::HalI2sAudio i2s_;
    hal::HalRgbLed led_;
    hal::HalButtons buttons_;
    hal::HalBattery battery_;
    hal::HalNfcReader nfc_;
    audio::AudioPipeline audio_;
    display::DisplayUI display_;
    wifi::WifiManager wifi_;
    protocol::OtaClient ota_;
    protocol::WsClient ws_;
    mcp::McpDeviceServer mcp_;

    std::atomic<DeviceState> state_{DeviceState::kIdle};
    std::string current_emotion_ = "happy";
    std::string server_url_;
    std::string mac_address_;
};

}  // namespace edubot
