#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <string>
#include "esp_err.h"

namespace edubot::protocol {

class WsClient {
public:
    using JsonCallback = std::function<void(const std::string& json_text)>;
    using BinaryCallback = std::function<void(const uint8_t* data, size_t len)>;
    using ConnCallback = std::function<void(bool connected)>;

    ~WsClient();

    esp_err_t Connect(
        const std::string& ws_url,
        const std::string& device_token,
        const std::string& mac_address,
        JsonCallback on_json,
        BinaryCallback on_binary,
        ConnCallback on_conn);

    void Disconnect();
    bool IsConnected() const { return connected_; }

    void SendHello();
    void SendListen(const std::string& state, const std::string& mode = "auto");
    void SendAbort(const std::string& reason);
    void SendTouch(const std::string& gesture = "pat");
    void SendNfc(const std::string& uid);
    void SendTelemetry(int battery_percent, int rssi);
    void SendJson(const std::string& json_str);
    void SendOpusBinary(const uint8_t* data, size_t len);

private:
    static void EventHandler(void* arg, const char* base, int32_t event_id, void* event_data);

    void* client_ = nullptr;
    bool connected_ = false;
    JsonCallback on_json_;
    BinaryCallback on_binary_;
    ConnCallback on_conn_;
    std::string text_accum_;
};

}  // namespace edubot::protocol
