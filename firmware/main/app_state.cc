#include "app_state.h"

#include "cJSON.h"
#include "esp_log.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"
#include "config/firmware_config.h"

namespace edubot {

static constexpr const char* kTag = "EDUBOT_APP";

EduBotApp::EduBotApp()
    : audio_(i2s_),
      mcp_(mcp::McpDeviceCallbacks{
          .set_emotion = [this](const std::string& emo) {
              current_emotion_ = emo;
              display_.ShowFace(emo, StateName(state_.load()));
          },
          .set_led = [this](uint8_t r, uint8_t g, uint8_t b, const std::string& pat) {
              led_.SetColor(r, g, b, pat);
          },
          .set_volume = [this](int vol) { i2s_.SetVolumePercent(vol); },
          .play_sfx = [this](const std::string& sfx) { audio_.PlaySfx(sfx); },
          .sleep_device = [this](const std::string& reason) { EnterSleep(reason); },
          .get_volume = [this]() { return i2s_.GetVolumePercent(); },
          .get_battery = [this]() { return battery_.ReadPercent(); },
          .get_state = [this]() { return StateName(state_.load()); },
      }) {}

std::string EduBotApp::StateName(DeviceState st) const {
    switch (st) {
        case DeviceState::kWifiConfig: return "wifi_config";
        case DeviceState::kActivating: return "activating";
        case DeviceState::kOtaUpdating: return "ota_updating";
        case DeviceState::kIdle: return "idle";
        case DeviceState::kListening: return "listening";
        case DeviceState::kThinking: return "thinking";
        case DeviceState::kSpeaking: return "speaking";
        case DeviceState::kSleeping: return "sleeping";
    }
    return "idle";
}

void EduBotApp::TransitionTo(DeviceState next_state) {
    state_.store(next_state);
    switch (next_state) {
        case DeviceState::kIdle:
            audio_.SetCaptureStreaming(false);
            display_.SetBacklightPercent(config::kBacklightDefaultPercent);
            display_.ShowFace(current_emotion_, "San sang");
            led_.SetColor(56, 189, 248, "solid");
            break;
        case DeviceState::kListening:
            display_.SetBacklightPercent(config::kBacklightListenPercent);
            display_.ShowFace("listening", "Dang nghe be...");
            led_.SetColor(52, 211, 153, "breathe");
            audio_.SetCaptureStreaming(true);
            break;
        case DeviceState::kThinking:
            audio_.SetCaptureStreaming(false);
            display_.ShowFace("curious", "Dang suy nghi...");
            led_.SetColor(168, 85, 247, "breathe");
            break;
        case DeviceState::kSpeaking:
            audio_.SetCaptureStreaming(false);
            display_.ShowFace(current_emotion_, "EduBot dang noi");
            led_.SetColor(99, 102, 241, "solid");
            break;
        case DeviceState::kSleeping:
            audio_.SetCaptureStreaming(false);
            audio_.FlushSpeaker();
            i2s_.SetAmpEnabled(false);
            display_.SetBacklightPercent(config::kBacklightSleepPercent);
            display_.ShowFace("sleepy", "Dang ngu ngon...");
            led_.Off();
            break;
        default:
            break;
    }
}

void EduBotApp::EnterSleep(const std::string& reason) {
    ESP_LOGI(kTag, "Entering SLEEPING state (reason=%s)", reason.c_str());
    audio_.PlaySfx("sleep");
    vTaskDelay(pdMS_TO_TICKS(220));
    TransitionTo(DeviceState::kSleeping);
}

void EduBotApp::WakeFromSleep() {
    i2s_.SetAmpEnabled(true);
    current_emotion_ = "happy";
    TransitionTo(DeviceState::kIdle);
}

void EduBotApp::OnWakeWord() {
    const DeviceState st = state_.load();
    if (st == DeviceState::kSleeping) {
        WakeFromSleep();
    }
    if (st == DeviceState::kSpeaking || st == DeviceState::kThinking) {
        // Immediate Barge-in
        audio_.FlushSpeaker();
        ws_.SendAbort("wake_word_detected");
    }
    if (ws_.IsConnected()) {
        ws_.SendListen("detect", "auto");
#ifdef CONFIG_EDUBOT_CHIME_ON_LISTEN
        audio_.PlaySfx("listen_start");
#endif
        TransitionTo(DeviceState::kListening);
    }
}

void EduBotApp::OnInputEvent(hal::InputEvent evt) {
    switch (evt) {
        case hal::InputEvent::kPttPress: {
            const DeviceState st = state_.load();
            if (st == DeviceState::kSleeping) {
                WakeFromSleep();
                return;
            }
            if (st == DeviceState::kSpeaking || st == DeviceState::kThinking) {
                // Barge-in: cancel ongoing speech immediately
                audio_.FlushSpeaker();
                ws_.SendAbort("ptt_pressed");
            }
            if (ws_.IsConnected()) {
                ws_.SendListen("start", "manual");
#ifdef CONFIG_EDUBOT_CHIME_ON_LISTEN
                audio_.PlaySfx("listen_start");
#endif
                TransitionTo(DeviceState::kListening);
            }
            break;
        }
        case hal::InputEvent::kPttRelease:
            if (state_.load() == DeviceState::kListening && ws_.IsConnected()) {
                audio_.SetCaptureStreaming(false);
                ws_.SendListen("stop", "manual");
                TransitionTo(DeviceState::kThinking);
            }
            break;
        case hal::InputEvent::kPttLongHold5s:
            ESP_LOGW(kTag, "PTT held 5s -> clearing Wi-Fi NVS and rebooting into Captive Portal");
            wifi_.ClearConfig();
            esp_restart();
            break;
        case hal::InputEvent::kVolUp:
            i2s_.SetVolumePercent(i2s_.GetVolumePercent() + config::kVolumeStepPercent);
            break;
        case hal::InputEvent::kVolDown:
            i2s_.SetVolumePercent(i2s_.GetVolumePercent() - config::kVolumeStepPercent);
            break;
        case hal::InputEvent::kTouchHeadPat:
            if (!ws_.IsConnected()) {
                // Offline Lullaby mode: works seamlessly even without Wi-Fi!
                StartOfflineLullaby();
                break;
            }
            if (state_.load() == DeviceState::kSleeping) WakeFromSleep();
            audio_.PlaySfx("pat_giggle");
            display_.ShowFace("loving", "Hihi nhot qua!");
            ws_.SendTouch("pat");
            break;
    }
}

void EduBotApp::StartOfflineLullaby() {
    ESP_LOGI(kTag, "Starting Offline Lullaby mode (SPIFFS /storage/sfx/lullaby.wav or melody fallback)");
    i2s_.SetAmpEnabled(true);
    display_.SetBacklightPercent(config::kBacklightLullabyPercent);
    display_.ShowFace("sleepy", "Ru ngu Offline");
    display_.ShowSubtitle("Chuc be ngu that ngon nhe...");
    led_.SetColor(255, 180, 90, "breathe");
    audio_.PlayOfflineLullaby();
}

void EduBotApp::OnNfcCard(const std::string& uid) {
    if (state_.load() == DeviceState::kSleeping) {
        WakeFromSleep();
    }
    if (ws_.IsConnected()) {
        audio_.FlushSpeaker();
        display_.ShowFace("curious", "Da quet the NFC");
        display_.ShowSubtitle("Dang doc the: " + uid);
        ws_.SendNfc(uid);
    } else {
        // Offline tactile feedback when Wi-Fi is unavailable
        audio_.PlaySfx("star");
        display_.ShowSubtitle("The NFC: " + uid + " (Offline)");
    }
}

void EduBotApp::OnWsJson(const std::string& json_text) {
    cJSON* root = cJSON_Parse(json_text.c_str());
    if (!root) return;

    cJSON* type_item = cJSON_GetObjectItem(root, "type");
    if (!cJSON_IsString(type_item)) {
        cJSON_Delete(root);
        return;
    }
    const std::string type = type_item->valuestring;

    if (type == "chime") {
        cJSON* sound = cJSON_GetObjectItem(root, "sound");
        if (cJSON_IsString(sound)) audio_.PlaySfx(sound->valuestring);
    } else if (type == "llm") {
        cJSON* emo = cJSON_GetObjectItem(root, "emotion");
        cJSON* txt = cJSON_GetObjectItem(root, "text");
        if (cJSON_IsString(emo)) current_emotion_ = emo->valuestring;
        if (cJSON_IsString(txt)) display_.ShowSubtitle(txt->valuestring);
    } else if (type == "tts") {
        cJSON* st = cJSON_GetObjectItem(root, "state");
        const std::string tts_state = cJSON_IsString(st) ? st->valuestring : "";
        if (tts_state == "start") {
            TransitionTo(DeviceState::kSpeaking);
        } else if (tts_state == "stop") {
            if (cJSON_GetObjectItem(root, "reason") != nullptr) {
                audio_.FlushSpeaker();
            }
            if (state_.load() != DeviceState::kSleeping) {
                TransitionTo(DeviceState::kIdle);
            }
        }
    } else if (type == "system_notice") {
        cJSON* msg = cJSON_GetObjectItem(root, "message");
        if (cJSON_IsString(msg)) display_.ShowSubtitle(msg->valuestring);
    } else if (type == "mcp") {
        cJSON* payload = cJSON_GetObjectItem(root, "payload");
        cJSON* sid = cJSON_GetObjectItem(root, "session_id");
        if (payload) {
            char* raw = cJSON_PrintUnformatted(payload);
            if (raw) {
                std::string reply = mcp_.HandleMcpPayload(raw, cJSON_IsString(sid) ? sid->valuestring : "");
                cJSON_free(raw);
                if (!reply.empty()) ws_.SendJson(reply);
            }
        }
    }

    cJSON_Delete(root);
}

void EduBotApp::OnWsBinary(const uint8_t* data, size_t len) {
    if (state_.load() != DeviceState::kSleeping) {
        audio_.FeedIncomingOpus(data, len);
    }
}

void EduBotApp::Run() {
    // 1. Validate OTA boot & initialize Component HAL + SPIFFS storage + optional PN532 NFC
    protocol::OtaClient::ConfirmRunningFirmwareValid();
    ESP_ERROR_CHECK(display_.Init());
    ESP_ERROR_CHECK(led_.Init());
    ESP_ERROR_CHECK(i2s_.Init());
    audio_.MountStorageSpiffs();
    battery_.Init();
    nfc_.Init([this](const std::string& uid) { OnNfcCard(uid); });
    ESP_ERROR_CHECK(buttons_.Init([this](hal::InputEvent evt) { OnInputEvent(evt); }));
    ESP_ERROR_CHECK(wifi_.Init());

    mac_address_ = wifi_.GetMacAddress();
    ESP_LOGI(kTag, "EduBot ESP32-S3 N16R8 booting (MAC=%s, FW=%s)",
             mac_address_.c_str(), config::kFirmwareVersion);

    // 2. Wi-Fi Provisioning (Captive Portal if unconfigured or PTT held at boot)
    wifi::WifiConfig wcfg;
    const bool has_wifi = wifi_.LoadConfig(wcfg);
    if (!has_wifi || buttons_.IsPttHeldAtBoot()) {
        TransitionTo(DeviceState::kWifiConfig);
        std::string ap = wifi_.StartCaptivePortal();
        display_.ShowWifiPortal(ap);
        led_.SetColor(245, 158, 11, "breathe");
        while (true) vTaskDelay(pdMS_TO_TICKS(1000));
    }

    display_.ShowSubtitle("Dang ket noi Wi-Fi...");
    if (!wifi_.ConnectStation(wcfg)) {
        TransitionTo(DeviceState::kWifiConfig);
        std::string ap = wifi_.StartCaptivePortal();
        display_.ShowWifiPortal(ap);
        while (true) vTaskDelay(pdMS_TO_TICKS(1000));
    }
    server_url_ = wcfg.server_url;

    // 3. Xiaozhi-style Activation (6-digit pairing) & Wireless OTA Check
    protocol::OtaCheckResult ota_res;
    while (true) {
        ota_res = ota_.CheckActivationAndOta(server_url_, mac_address_);
        if (ota_res.ok && ota_res.activated) {
            break;
        }
        TransitionTo(DeviceState::kActivating);
        if (ota_res.ok && !ota_res.activation_code.empty()) {
            display_.ShowActivationCode(ota_res.activation_code);
            led_.SetColor(251, 191, 36, "breathe");
        } else {
            display_.ShowSubtitle("Cho ket noi Server...");
        }
        vTaskDelay(pdMS_TO_TICKS(config::kActivationPollIntervalMs));
    }

    // 4. Perform automatic Dual-OTA update if server published newer firmware
    if (ota_res.has_firmware_update) {
        TransitionTo(DeviceState::kOtaUpdating);
        ota_.PerformOtaUpdate(ota_res, [this](int pct, const std::string& ver) {
            display_.ShowOtaProgress(pct, ver);
        });
    }

    // 5. Start Audio Pipeline (ESP-SR + Opus 60ms) & WebSocket /ws/device
    ESP_ERROR_CHECK(audio_.Init(
        [this](const uint8_t* data, size_t len) { ws_.SendOpusBinary(data, len); },
        [this]() { OnWakeWord(); }));

    ESP_ERROR_CHECK(ws_.Connect(
        ota_res.ws_url,
        ota_res.ws_token,
        mac_address_,
        [this](const std::string& json_str) { OnWsJson(json_str); },
        [this](const uint8_t* bin, size_t len) { OnWsBinary(bin, len); },
        [this](bool connected) {
            if (connected) {
                audio_.PlaySfx("star");
                TransitionTo(DeviceState::kIdle);
                display_.ShowSubtitle("Chao be! Nhan nut hoac goi ten ban nhe!");
            } else {
                display_.ShowSubtitle("Mat ket noi, dang thu lai...");
            }
        }));

    // 6. Periodic Battery & RSSI Telemetry Loop (synced with system.config.yaml heartbeat_interval_seconds)
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(config::kTelemetryIntervalMs));
        if (ws_.IsConnected()) {
            ws_.SendTelemetry(battery_.ReadPercent(), wifi_.GetRssi());
        }
    }
}

}  // namespace edubot
