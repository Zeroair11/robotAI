#include "ws_client.h"

#include <cstdio>
#include "cJSON.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_websocket_client.h"
#include "config/firmware_config.h"

namespace edubot::protocol {

static constexpr const char* kTag = "WS_CLIENT";

WsClient::~WsClient() {
    Disconnect();
}

esp_err_t WsClient::Connect(
    const std::string& ws_url,
    const std::string& device_token,
    const std::string& mac_address,
    JsonCallback on_json,
    BinaryCallback on_binary,
    ConnCallback on_conn) {
    Disconnect();
    on_json_ = std::move(on_json);
    on_binary_ = std::move(on_binary);
    on_conn_ = std::move(on_conn);

    std::string headers =
        "Authorization: Bearer " + device_token + "\r\n" +
        "Protocol-Version: 1\r\n" +
        "Device-Id: " + mac_address + "\r\n" +
        "Client-Id: edubot-esp32s3-" + mac_address + "\r\n";

    esp_websocket_client_config_t cfg = {};
    cfg.uri = ws_url.c_str();
    cfg.headers = headers.c_str();
    cfg.buffer_size = static_cast<int>(config::kWsBufferSizeBytes);
    cfg.reconnect_timeout_ms = static_cast<int>(config::kWsReconnectTimeoutMs);
    cfg.network_timeout_ms = static_cast<int>(config::kWsNetworkTimeoutMs);

    auto handle = esp_websocket_client_init(&cfg);
    if (!handle) return ESP_FAIL;

    esp_websocket_register_events(
        handle, WEBSOCKET_EVENT_ANY,
        reinterpret_cast<esp_event_handler_t>(EventHandler), this);
    client_ = handle;
    return esp_websocket_client_start(handle);
}

void WsClient::Disconnect() {
    if (client_) {
        auto handle = static_cast<esp_websocket_client_handle_t>(client_);
        esp_websocket_client_stop(handle);
        esp_websocket_client_destroy(handle);
        client_ = nullptr;
        connected_ = false;
    }
}

void WsClient::EventHandler(void* arg, const char*, int32_t event_id, void* event_data) {
    auto* self = static_cast<WsClient*>(arg);
    auto* data = static_cast<esp_websocket_event_data_t*>(event_data);

    if (event_id == WEBSOCKET_EVENT_CONNECTED) {
        self->connected_ = true;
        ESP_LOGI(kTag, "Connected to /ws/device");
        self->SendHello();
        if (self->on_conn_) self->on_conn_(true);
    } else if (event_id == WEBSOCKET_EVENT_DISCONNECTED) {
        self->connected_ = false;
        ESP_LOGW(kTag, "Disconnected from /ws/device");
        if (self->on_conn_) self->on_conn_(false);
    } else if (event_id == WEBSOCKET_EVENT_DATA && data && data->data_len > 0) {
        if (data->op_code == 0x01) {  // Text JSON frame
            self->text_accum_.append(data->data_ptr, data->data_len);
            if (data->payload_offset + data->data_len >= data->payload_len) {
                if (self->on_json_) self->on_json_(self->text_accum_);
                self->text_accum_.clear();
            }
        } else if (data->op_code == 0x02) {  // Binary Opus frame
            if (self->on_binary_) {
                self->on_binary_(reinterpret_cast<const uint8_t*>(data->data_ptr), data->data_len);
            }
        }
    }
}

void WsClient::SendJson(const std::string& json_str) {
    if (!client_ || !connected_) return;
    esp_websocket_client_send_text(
        static_cast<esp_websocket_client_handle_t>(client_),
        json_str.c_str(),
        static_cast<int>(json_str.size()),
        pdMS_TO_TICKS(500));
}

void WsClient::SendOpusBinary(const uint8_t* data, size_t len) {
    if (!client_ || !connected_ || !data || len == 0) return;
    esp_websocket_client_send_bin(
        static_cast<esp_websocket_client_handle_t>(client_),
        reinterpret_cast<const char*>(data),
        static_cast<int>(len),
        pdMS_TO_TICKS(200));
}

void WsClient::SendHello() {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "hello");
    cJSON_AddNumberToObject(root, "version", config::kProtocolVersion);
    cJSON_AddStringToObject(root, "transport", "websocket");
    cJSON_AddStringToObject(root, "client_type", "esp32s3");

    cJSON* features = cJSON_AddObjectToObject(root, "features");
    cJSON_AddBoolToObject(features, "mcp", true);
    cJSON_AddBoolToObject(features, "chime", true);
    cJSON_AddBoolToObject(features, "barge_in", true);

    cJSON* ap = cJSON_AddObjectToObject(root, "audio_params");
    cJSON_AddStringToObject(ap, "format", config::kAudioFormat);
    cJSON_AddNumberToObject(ap, "sample_rate", config::kSampleRateHz);
    cJSON_AddNumberToObject(ap, "channels", config::kChannels);
    cJSON_AddNumberToObject(ap, "frame_duration", config::kFrameDurationMs);

    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

void WsClient::SendListen(const std::string& state, const std::string& mode) {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "listen");
    cJSON_AddStringToObject(root, "state", state.c_str());
    cJSON_AddStringToObject(root, "mode", mode.c_str());
    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

void WsClient::SendAbort(const std::string& reason) {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "abort");
    cJSON_AddStringToObject(root, "reason", reason.c_str());
    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

void WsClient::SendTouch(const std::string& gesture) {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "touch");
    cJSON_AddStringToObject(root, "gesture", gesture.c_str());
    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

void WsClient::SendNfc(const std::string& uid) {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "nfc");
    cJSON_AddStringToObject(root, "uid", uid.c_str());
    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

void WsClient::SendTelemetry(int battery_percent, int rssi) {
    cJSON* root = cJSON_CreateObject();
    cJSON_AddStringToObject(root, "type", "telemetry");
    cJSON_AddNumberToObject(root, "battery_percent", battery_percent);
    cJSON_AddNumberToObject(root, "rssi", rssi);
    cJSON_AddNumberToObject(root, "free_heap", static_cast<double>(heap_caps_get_free_size(MALLOC_CAP_INTERNAL)));
    cJSON_AddNumberToObject(root, "free_psram", static_cast<double>(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)));
    char* str = cJSON_PrintUnformatted(root);
    SendJson(str);
    cJSON_free(str);
    cJSON_Delete(root);
}

}  // namespace edubot::protocol
