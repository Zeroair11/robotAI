#include "ota_client.h"

#include <cstdio>
#include <cstring>
#include <vector>
#include "cJSON.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "mbedtls/sha256.h"
#include "sdkconfig.h"
#include "config/firmware_config.h"

namespace edubot::protocol {

static constexpr const char* kTag = "OTA_CLIENT";

void OtaClient::ConfirmRunningFirmwareValid() {
    const esp_partition_t* running = esp_ota_get_running_partition();
    esp_ota_img_states_t state = ESP_OTA_IMG_UNDEFINED;
    if (esp_ota_get_state_partition(running, &state) == ESP_OK && state == ESP_OTA_IMG_PENDING_VERIFY) {
        esp_ota_mark_app_valid_cancel_rollback();
        ESP_LOGI(kTag, "Confirmed OTA firmware valid (partition: %s)", running->label);
    }
}

OtaCheckResult OtaClient::CheckActivationAndOta(const std::string& server_base_url, const std::string& mac_address) {
    OtaCheckResult result;
    std::string url = server_base_url;
    while (!url.empty() && url.back() == '/') url.pop_back();
    url += "/api/v1/ota/check";

    cJSON* body = cJSON_CreateObject();
    cJSON_AddStringToObject(body, "mac_address", mac_address.c_str());
    cJSON_AddStringToObject(body, "chip_model", config::kChipModel);
    cJSON_AddStringToObject(body, "board_profile", config::kBoardProfile);
    cJSON_AddStringToObject(body, "firmware_version", config::kFirmwareVersion);
    cJSON_AddNumberToObject(body, "flash_size_mb", config::kFlashSizeMB);
    cJSON_AddNumberToObject(body, "psram_size_mb", config::kPsramSizeMB);
    char* body_str = cJSON_PrintUnformatted(body);
    cJSON_Delete(body);

    std::string response_buf;
    esp_http_client_config_t cfg = {};
    cfg.url = url.c_str();
    cfg.method = HTTP_METHOD_POST;
    cfg.timeout_ms = static_cast<int>(config::kOtaCheckTimeoutMs);
    cfg.event_handler = [](esp_http_client_event_t* evt) -> esp_err_t {
        if (evt->event_id == HTTP_EVENT_ON_DATA && evt->user_data && evt->data_len > 0) {
            auto* buf = static_cast<std::string*>(evt->user_data);
            buf->append(static_cast<const char*>(evt->data), evt->data_len);
        }
        return ESP_OK;
    };
    cfg.user_data = &response_buf;

    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_header(client, "Device-Id", mac_address.c_str());
    esp_http_client_set_post_field(client, body_str, static_cast<int>(std::strlen(body_str)));

    esp_err_t err = esp_http_client_perform(client);
    int status = esp_http_client_get_status_code(client);
    esp_http_client_cleanup(client);
    cJSON_free(body_str);

    if (err != ESP_OK || status != 200) {
        ESP_LOGW(kTag, "OTA check failed (err=%s, http=%d)", esp_err_to_name(err), status);
        return result;
    }

    cJSON* root = cJSON_Parse(response_buf.c_str());
    if (!root) return result;

    result.ok = true;
    cJSON* act_item = cJSON_GetObjectItem(root, "activated");
    result.activated = cJSON_IsTrue(act_item);

    if (!result.activated) {
        cJSON* activation = cJSON_GetObjectItem(root, "activation");
        cJSON* code = activation ? cJSON_GetObjectItem(activation, "code") : nullptr;
        if (cJSON_IsString(code)) result.activation_code = code->valuestring;
    } else {
        cJSON* dev_id = cJSON_GetObjectItem(root, "device_id");
        if (cJSON_IsString(dev_id)) result.device_id = dev_id->valuestring;

        cJSON* ws = cJSON_GetObjectItem(root, "websocket");
        if (ws) {
            cJSON* ws_url = cJSON_GetObjectItem(ws, "url");
            cJSON* ws_tok = cJSON_GetObjectItem(ws, "token");
            if (cJSON_IsString(ws_url)) result.ws_url = ws_url->valuestring;
            if (cJSON_IsString(ws_tok)) result.ws_token = ws_tok->valuestring;
        }

        cJSON* fw = cJSON_GetObjectItem(root, "firmware");
        if (fw && cJSON_IsTrue(cJSON_GetObjectItem(fw, "has_update"))) {
            result.has_firmware_update = true;
            cJSON* ver = cJSON_GetObjectItem(fw, "version");
            cJSON* fw_url = cJSON_GetObjectItem(fw, "url");
            cJSON* sha = cJSON_GetObjectItem(fw, "checksum_sha256");
            cJSON* sz = cJSON_GetObjectItem(fw, "size_bytes");
            if (cJSON_IsString(ver)) result.latest_version = ver->valuestring;
            if (cJSON_IsString(fw_url)) result.firmware_url = fw_url->valuestring;
            if (cJSON_IsString(sha)) result.expected_sha256 = sha->valuestring;
            if (cJSON_IsNumber(sz)) result.firmware_size_bytes = sz->valueint;
        }
    }

    cJSON_Delete(root);
    return result;
}

esp_err_t OtaClient::PerformOtaUpdate(const OtaCheckResult& info, ProgressCallback on_progress) {
    if (!info.has_firmware_update || info.firmware_url.empty()) return ESP_ERR_INVALID_ARG;

    const esp_partition_t* update_part = esp_ota_get_next_update_partition(nullptr);
    if (!update_part) return ESP_ERR_NOT_FOUND;

    esp_http_client_config_t cfg = {};
    cfg.url = info.firmware_url.c_str();
    cfg.timeout_ms = static_cast<int>(config::kOtaDownloadTimeoutMs);
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (esp_http_client_open(client, 0) != ESP_OK) {
        esp_http_client_cleanup(client);
        return ESP_FAIL;
    }

    int content_len = esp_http_client_fetch_headers(client);
    const int status_code = esp_http_client_get_status_code(client);
    if (status_code != 200) {
        ESP_LOGE(kTag, "OTA download failed with HTTP status %d (url=%s)", status_code, info.firmware_url.c_str());
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
        return ESP_FAIL;
    }
    if (content_len <= 0) content_len = info.firmware_size_bytes;

    esp_ota_handle_t ota_handle = 0;
    esp_err_t err = esp_ota_begin(update_part, OTA_WITH_SEQUENTIAL_WRITES, &ota_handle);
    if (err != ESP_OK) {
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
        return err;
    }

    mbedtls_sha256_context sha_ctx;
    mbedtls_sha256_init(&sha_ctx);
    mbedtls_sha256_starts(&sha_ctx, 0);

    std::vector<uint8_t> buf(4096);
    int total_read = 0;
    int last_pct = -1;

    while (true) {
        int n = esp_http_client_read(client, reinterpret_cast<char*>(buf.data()), static_cast<int>(buf.size()));
        if (n < 0) {
            err = ESP_FAIL;
            break;
        }
        if (n == 0) break;

        mbedtls_sha256_update(&sha_ctx, buf.data(), static_cast<size_t>(n));
        err = esp_ota_write(ota_handle, buf.data(), static_cast<size_t>(n));
        if (err != ESP_OK) break;

        total_read += n;
        if (content_len > 0 && on_progress) {
            int pct = (total_read * 100) / content_len;
            if (pct != last_pct) {
                last_pct = pct;
                on_progress(pct, info.latest_version);
            }
        }
    }

    uint8_t digest[32] = {0};
    mbedtls_sha256_finish(&sha_ctx, digest);
    mbedtls_sha256_free(&sha_ctx);
    esp_http_client_close(client);
    esp_http_client_cleanup(client);

    char actual_hex[65] = {0};
    for (int i = 0; i < 32; ++i) std::snprintf(actual_hex + i * 2, 3, "%02x", digest[i]);

    if (err != ESP_OK || (!info.expected_sha256.empty() && info.expected_sha256 != std::string(actual_hex))) {
        ESP_LOGE(kTag, "OTA checksum mismatch! expected=%s actual=%s", info.expected_sha256.c_str(), actual_hex);
        esp_ota_abort(ota_handle);
        return ESP_ERR_INVALID_CRC;
    }

    err = esp_ota_end(ota_handle);
    if (err != ESP_OK) return err;

    err = esp_ota_set_boot_partition(update_part);
    if (err != ESP_OK) return err;

    ESP_LOGI(kTag, "OTA v%s verified (SHA-256 OK). Rebooting...", info.latest_version.c_str());
    if (on_progress) on_progress(100, info.latest_version);
    vTaskDelay(pdMS_TO_TICKS(1000));
    esp_restart();
    return ESP_OK;
}

}  // namespace edubot::protocol
