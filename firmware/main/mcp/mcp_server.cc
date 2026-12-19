#include "mcp_server.h"

#include <algorithm>
#include "cJSON.h"
#include "esp_log.h"
#include "config/firmware_config.h"

namespace edubot::mcp {

static constexpr const char* kTag = "MCP_DEV";

McpDeviceServer::McpDeviceServer(McpDeviceCallbacks callbacks) : cb_(std::move(callbacks)) {}

std::string McpDeviceServer::HandleMcpPayload(const std::string& payload_json, const std::string& session_id) {
    cJSON* req = cJSON_Parse(payload_json.c_str());
    if (!req) return "";

    cJSON* id_item = cJSON_GetObjectItem(req, "id");
    cJSON* method_item = cJSON_GetObjectItem(req, "method");
    cJSON* params = cJSON_GetObjectItem(req, "params");

    cJSON* wrap = cJSON_CreateObject();
    cJSON_AddStringToObject(wrap, "type", "mcp");
    if (!session_id.empty()) cJSON_AddStringToObject(wrap, "session_id", session_id.c_str());

    cJSON* rpc = cJSON_AddObjectToObject(wrap, "payload");
    cJSON_AddStringToObject(rpc, "jsonrpc", "2.0");
    if (cJSON_IsNumber(id_item)) cJSON_AddNumberToObject(rpc, "id", id_item->valuedouble);
    else if (cJSON_IsString(id_item)) cJSON_AddStringToObject(rpc, "id", id_item->valuestring);

    cJSON* result = cJSON_AddObjectToObject(rpc, "result");

    if (cJSON_IsString(method_item)) {
        const std::string method = method_item->valuestring;
        if (method == "tools/list") {
            cJSON* tools = cJSON_AddArrayToObject(result, "tools");
            const char* kToolNames[] = {
                "self.set_emotion", "self.set_led", "self.set_volume",
                "self.play_sfx", "self.sleep", "self.get_device_status"
            };
            for (const char* name : kToolNames) {
                cJSON* t = cJSON_CreateObject();
                cJSON_AddStringToObject(t, "name", name);
                cJSON_AddItemToArray(tools, t);
            }
        } else if (method == "tools/call" && params) {
            cJSON* name_item = cJSON_GetObjectItem(params, "name");
            cJSON* args = cJSON_GetObjectItem(params, "arguments");
            const std::string tool = cJSON_IsString(name_item) ? name_item->valuestring : "";

            ESP_LOGI(kTag, "MCP tools/call: %s", tool.c_str());
            cJSON_AddBoolToObject(result, "ok", true);

            if (tool == "self.set_emotion" && args && cb_.set_emotion) {
                cJSON* emo = cJSON_GetObjectItem(args, "emotion");
                if (cJSON_IsString(emo)) cb_.set_emotion(emo->valuestring);
            } else if (tool == "self.set_led" && args && cb_.set_led) {
                uint8_t r = static_cast<uint8_t>(std::clamp(cJSON_IsNumber(cJSON_GetObjectItem(args, "r")) ? cJSON_GetObjectItem(args, "r")->valueint : 0, 0, 255));
                uint8_t g = static_cast<uint8_t>(std::clamp(cJSON_IsNumber(cJSON_GetObjectItem(args, "g")) ? cJSON_GetObjectItem(args, "g")->valueint : 0, 0, 255));
                uint8_t b = static_cast<uint8_t>(std::clamp(cJSON_IsNumber(cJSON_GetObjectItem(args, "b")) ? cJSON_GetObjectItem(args, "b")->valueint : 0, 0, 255));
                cJSON* pat = cJSON_GetObjectItem(args, "pattern");
                cb_.set_led(r, g, b, cJSON_IsString(pat) ? pat->valuestring : "solid");
            } else if (tool == "self.set_volume" && args && cb_.set_volume) {
                cJSON* vol = cJSON_GetObjectItem(args, "volume");
                if (cJSON_IsNumber(vol)) {
                    int clamped = std::clamp(vol->valueint, 0, config::kMaxSafeVolumePercent);
                    cb_.set_volume(clamped);
                    cJSON_AddNumberToObject(result, "volume", clamped);
                }
            } else if (tool == "self.play_sfx" && args && cb_.play_sfx) {
                cJSON* sfx = cJSON_GetObjectItem(args, "name");
                if (cJSON_IsString(sfx)) cb_.play_sfx(sfx->valuestring);
            } else if (tool == "self.sleep" && cb_.sleep_device) {
                cJSON* reason = args ? cJSON_GetObjectItem(args, "reason") : nullptr;
                cb_.sleep_device(cJSON_IsString(reason) ? reason->valuestring : "parent_command");
            } else if (tool == "self.get_device_status") {
                cJSON_AddNumberToObject(result, "volume", cb_.get_volume ? cb_.get_volume() : 60);
                cJSON_AddNumberToObject(result, "battery_percent", cb_.get_battery ? cb_.get_battery() : 100);
                cJSON_AddStringToObject(result, "state", cb_.get_state ? cb_.get_state().c_str() : "idle");
            }
        }
    }

    char* out_str = cJSON_PrintUnformatted(wrap);
    std::string response(out_str ? out_str : "");
    if (out_str) cJSON_free(out_str);
    cJSON_Delete(wrap);
    cJSON_Delete(req);
    return response;
}

}  // namespace edubot::mcp
