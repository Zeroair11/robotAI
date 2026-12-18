#pragma once

#include <cstdint>
#include <functional>
#include <string>

namespace edubot::mcp {

struct McpDeviceCallbacks {
    std::function<void(const std::string& emotion)> set_emotion;
    std::function<void(uint8_t r, uint8_t g, uint8_t b, const std::string& pattern)> set_led;
    std::function<void(int volume_percent)> set_volume;
    std::function<void(const std::string& sfx_name)> play_sfx;
    std::function<void(const std::string& reason)> sleep_device;
    std::function<int()> get_volume;
    std::function<int()> get_battery;
    std::function<std::string()> get_state;
};

class McpDeviceServer {
public:
    explicit McpDeviceServer(McpDeviceCallbacks callbacks);

    // Processes incoming JSON-RPC 2.0 MCP payload and returns JSON string response to send back
    std::string HandleMcpPayload(const std::string& payload_json, const std::string& session_id);

private:
    McpDeviceCallbacks cb_;
};

}  // namespace edubot::mcp
