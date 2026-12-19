#include "wifi_manager.h"

#include <cstdio>
#include <cstring>
#include "esp_event.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "config/firmware_config.h"

namespace edubot::wifi {

static constexpr const char* kTag = "WIFI_MGR";
static constexpr EventBits_t kWifiConnectedBit = BIT0;
static constexpr EventBits_t kWifiFailBit = BIT1;

static EventGroupHandle_t s_wifi_events = nullptr;
static int s_retry_count = 0;

static void WifiEventHandler(void*, esp_event_base_t base, int32_t id, void*) {
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        if (s_retry_count < config::kWifiStaMaxRetries) {
            s_retry_count++;
            esp_wifi_connect();
        } else if (s_wifi_events) {
            xEventGroupSetBits(s_wifi_events, kWifiFailBit);
        }
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        s_retry_count = 0;
        if (s_wifi_events) {
            xEventGroupSetBits(s_wifi_events, kWifiConnectedBit);
        }
    }
}

esp_err_t WifiManager::Init() {
    ESP_ERROR_CHECK(esp_netif_init());
    esp_err_t loop_err = esp_event_loop_create_default();
    if (loop_err != ESP_OK && loop_err != ESP_ERR_INVALID_STATE) {
        return loop_err;
    }
    esp_netif_create_default_wifi_sta();
    esp_netif_create_default_wifi_ap();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    s_wifi_events = xEventGroupCreate();

    ESP_ERROR_CHECK(esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &WifiEventHandler, nullptr, nullptr));
    ESP_ERROR_CHECK(esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &WifiEventHandler, nullptr, nullptr));
    return ESP_OK;
}

static std::string ReadNvsString(nvs_handle_t handle, const char* key, const std::string& fallback = "") {
    size_t len = 0;
    if (nvs_get_str(handle, key, nullptr, &len) != ESP_OK || len <= 1) return fallback;
    std::string out(len - 1, '\0');
    if (nvs_get_str(handle, key, out.data(), &len) != ESP_OK) return fallback;
    return out;
}

bool WifiManager::LoadConfig(WifiConfig& out_cfg) const {
    nvs_handle_t handle;
    if (nvs_open(config::kNvsNamespace, NVS_READONLY, &handle) != ESP_OK) {
        out_cfg.server_url = config::kDefaultOtaServerUrl;
        return false;
    }
    out_cfg.ssid = ReadNvsString(handle, "wifi_ssid");
    out_cfg.password = ReadNvsString(handle, "wifi_pass");
    out_cfg.server_url = ReadNvsString(handle, "server_url", config::kDefaultOtaServerUrl);
    nvs_close(handle);
    return !out_cfg.ssid.empty();
}

esp_err_t WifiManager::SaveConfig(const WifiConfig& cfg) {
    nvs_handle_t handle;
    ESP_ERROR_CHECK(nvs_open(config::kNvsNamespace, NVS_READWRITE, &handle));
    ESP_ERROR_CHECK(nvs_set_str(handle, "wifi_ssid", cfg.ssid.c_str()));
    ESP_ERROR_CHECK(nvs_set_str(handle, "wifi_pass", cfg.password.c_str()));
    std::string url = cfg.server_url.empty() ? std::string(config::kDefaultOtaServerUrl) : cfg.server_url;
    ESP_ERROR_CHECK(nvs_set_str(handle, "server_url", url.c_str()));
    ESP_ERROR_CHECK(nvs_commit(handle));
    nvs_close(handle);
    return ESP_OK;
}

esp_err_t WifiManager::ClearConfig() {
    nvs_handle_t handle;
    if (nvs_open(config::kNvsNamespace, NVS_READWRITE, &handle) == ESP_OK) {
        nvs_erase_all(handle);
        nvs_commit(handle);
        nvs_close(handle);
    }
    ESP_LOGW(kTag, "Cleared Wi-Fi & Server URL from NVS");
    return ESP_OK;
}

bool WifiManager::ConnectStation(const WifiConfig& cfg, uint32_t timeout_ms) {
    s_retry_count = 0;
    xEventGroupClearBits(s_wifi_events, kWifiConnectedBit | kWifiFailBit);

    wifi_config_t wifi_cfg = {};
    std::strncpy(reinterpret_cast<char*>(wifi_cfg.sta.ssid), cfg.ssid.c_str(), sizeof(wifi_cfg.sta.ssid) - 1);
    std::strncpy(reinterpret_cast<char*>(wifi_cfg.sta.password), cfg.password.c_str(), sizeof(wifi_cfg.sta.password) - 1);
    wifi_cfg.sta.threshold.authmode = cfg.password.empty() ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());

    EventBits_t bits = xEventGroupWaitBits(
        s_wifi_events, kWifiConnectedBit | kWifiFailBit, pdFALSE, pdFALSE, pdMS_TO_TICKS(timeout_ms));
    const bool ok = (bits & kWifiConnectedBit) != 0;
    ESP_LOGI(kTag, "Wi-Fi STA connect to '%s': %s", cfg.ssid.c_str(), ok ? "OK" : "FAILED");
    return ok;
}

std::string WifiManager::GetMacAddress() const {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    char buf[24];
    std::snprintf(buf, sizeof(buf), "%02X:%02X:%02X:%02X:%02X:%02X",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    return std::string(buf);
}

std::string WifiManager::GetApSsid() const {
    uint8_t mac[6] = {0};
    esp_read_mac(mac, ESP_MAC_WIFI_STA);
    char suffix[8];
    std::snprintf(suffix, sizeof(suffix), "%02X%02X", mac[4], mac[5]);
    return std::string(config::kWifiApPrefix) + suffix;
}

int WifiManager::GetRssi() const {
    wifi_ap_record_t info = {};
    if (esp_wifi_sta_get_ap_info(&info) == ESP_OK) return info.rssi;
    return -100;
}

static int HexVal(char ch) {
    if (ch >= '0' && ch <= '9') return ch - '0';
    if (ch >= 'a' && ch <= 'f') return 10 + (ch - 'a');
    if (ch >= 'A' && ch <= 'F') return 10 + (ch - 'A');
    return -1;
}

static std::string UrlDecode(const std::string& in) {
    std::string out;
    out.reserve(in.size());
    for (size_t i = 0; i < in.size(); ++i) {
        if (in[i] == '+') {
            out.push_back(' ');
        } else if (in[i] == '%' && i + 2 < in.size()) {
            const int hi = HexVal(in[i + 1]);
            const int lo = HexVal(in[i + 2]);
            if (hi >= 0 && lo >= 0) {
                out.push_back(static_cast<char>((hi << 4) | lo));
                i += 2;
            } else {
                out.push_back(in[i]);
            }
        } else {
            out.push_back(in[i]);
        }
    }
    return out;
}

std::string WifiManager::ParseFormField(const std::string& body, const std::string& key) {
    // Strictly split `application/x-www-form-urlencoded` body on '&', then on the first '='
    // so values containing special characters (e.g. passwords with `url=`, `&`, `%`, `+`) never collide.
    size_t pos = 0;
    while (pos <= body.size()) {
        size_t amp = body.find('&', pos);
        const size_t seg_len = (amp == std::string::npos) ? (body.size() - pos) : (amp - pos);
        const std::string segment = body.substr(pos, seg_len);
        const size_t eq = segment.find('=');
        if (eq != std::string::npos) {
            const std::string field_name = UrlDecode(segment.substr(0, eq));
            if (field_name == key) {
                return UrlDecode(segment.substr(eq + 1));
            }
        }
        if (amp == std::string::npos) break;
        pos = amp + 1;
    }
    return "";
}

void WifiManager::DelayedRestartTask(void*) {
    vTaskDelay(pdMS_TO_TICKS(800));
    esp_restart();
}

void WifiManager::DnsHijackTask(void* arg) {
    auto* self = static_cast<WifiManager*>(arg);
    const int sock = lwip_socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sock < 0) {
        ESP_LOGE(kTag, "Failed to create Captive Portal UDP DNS socket");
        vTaskDelete(nullptr);
        return;
    }

    int opt = 1;
    lwip_setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct timeval tv = {};
    tv.tv_sec = 1;
    tv.tv_usec = 0;
    lwip_setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    struct sockaddr_in addr = {};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(config::kCaptiveDnsPort);
    addr.sin_addr.s_addr = htonl(INADDR_ANY);

    if (lwip_bind(sock, reinterpret_cast<struct sockaddr*>(&addr), sizeof(addr)) < 0) {
        ESP_LOGE(kTag, "Failed to bind UDP port 53 for Captive Portal DNS");
        lwip_close(sock);
        vTaskDelete(nullptr);
        return;
    }

    ESP_LOGI(kTag, "Captive Portal UDP DNS Hijack Server listening on port 53 -> 192.168.4.1");

    uint8_t rx_buf[512];
    uint8_t tx_buf[512];

    while (self->dns_running_.load()) {
        struct sockaddr_in client_addr = {};
        socklen_t client_len = sizeof(client_addr);
        const int len = lwip_recvfrom(
            sock, rx_buf, sizeof(rx_buf), 0, reinterpret_cast<struct sockaddr*>(&client_addr), &client_len);
        if (len < 12) {
            continue;
        }
        // Only answer standard DNS queries (QR bit == 0) with room for 16-byte A-record answer
        if ((rx_buf[2] & 0x80) != 0 || static_cast<size_t>(len + 16) > sizeof(tx_buf)) {
            continue;
        }

        // Locate end of first DNS Question (QNAME labels terminated by 0x00 + 4 bytes QTYPE/QCLASS)
        int q_end = 12;
        while (q_end < len && rx_buf[q_end] != 0) {
            const uint8_t label_len = rx_buf[q_end];
            if (label_len > 63 || q_end + 1 + label_len >= len) {
                q_end = -1;
                break;
            }
            q_end += 1 + label_len;
        }
        if (q_end < 0 || q_end + 5 > len) {
            continue;
        }
        const int question_end = q_end + 5;  // includes trailing 0x00 + QTYPE(2) + QCLASS(2)

        std::memcpy(tx_buf, rx_buf, static_cast<size_t>(question_end));
        // DNS Header flags: QR=1 (Response), AA=1 (Authoritative), RCODE=0 (No error)
        tx_buf[2] = 0x84;
        tx_buf[3] = 0x00;
        // QDCOUNT = 1, ANCOUNT = 1, NSCOUNT = 0, ARCOUNT = 0
        tx_buf[4] = 0x00; tx_buf[5] = 0x01;
        tx_buf[6] = 0x00; tx_buf[7] = 0x01;
        tx_buf[8] = 0x00; tx_buf[9] = 0x00;
        tx_buf[10] = 0x00; tx_buf[11] = 0x00;

        // Append Answer RR: Name pointer to offset 12 (0xC00C), Type A (1), Class IN (1), TTL 60s, SoftAP IP
        const uint8_t answer_rr[16] = {
            0xC0, 0x0C,              // Pointer to QNAME at offset 12
            0x00, 0x01,              // TYPE = A
            0x00, 0x01,              // CLASS = IN
            0x00, 0x00, 0x00, 0x3C,  // TTL = 60 seconds
            0x00, 0x04,              // RDLENGTH = 4
            config::kCaptivePortalIp[0],
            config::kCaptivePortalIp[1],
            config::kCaptivePortalIp[2],
            config::kCaptivePortalIp[3],
        };
        std::memcpy(tx_buf + question_end, answer_rr, sizeof(answer_rr));

        lwip_sendto(
            sock,
            tx_buf,
            static_cast<size_t>(question_end + sizeof(answer_rr)),
            0,
            reinterpret_cast<struct sockaddr*>(&client_addr),
            client_len);
    }

    lwip_close(sock);
    vTaskDelete(nullptr);
}

esp_err_t WifiManager::HandleCaptiveRedirect(void* raw_req) {
    auto* req = static_cast<httpd_req_t*>(raw_req);
    httpd_resp_set_status(req, "302 Found");
    httpd_resp_set_hdr(req, "Location", "http://192.168.4.1/");
    return httpd_resp_send(req, "Redirecting to EduBot AI Wi-Fi Setup...", HTTPD_RESP_USE_STRLEN);
}

esp_err_t WifiManager::HandleRootGet(void* raw_req) {
    auto* req = static_cast<httpd_req_t*>(raw_req);
    static const char* kHtml =
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>EduBot AI Wi-Fi Setup</title>"
        "<style>body{font-family:sans-serif;max-width:420px;margin:24px auto;padding:16px;background:#f8fafc}"
        ".card{background:#fff;padding:20px;border-radius:16px;box-shadow:0 4px 16px rgba(15,23,42,.08)}"
        "input,button{width:100%;padding:12px;margin:8px 0;box-sizing:border-box;border-radius:10px;border:1px solid #cbd5e1}"
        "button{background:#4f46e5;color:#fff;border:none;font-weight:bold;font-size:15px}</style></head><body>"
        "<div class='card'><h2>EduBot AI &mdash; Cau hinh Wi-Fi</h2>"
        "<form method='POST' action='/save'>"
        "<label>Ten Wi-Fi (SSID)</label><input name='ssid' required>"
        "<label>Mat khau Wi-Fi</label><input name='pass' type='password'>"
        "<label>Server URL (tuy chon)</label><input name='url' value='" CONFIG_EDUBOT_OTA_URL "'>"
        "<button type='submit'>Luu &amp; Khoi dong lai</button></form></div></body></html>";
    httpd_resp_set_type(req, "text/html");
    return httpd_resp_send(req, kHtml, HTTPD_RESP_USE_STRLEN);
}

esp_err_t WifiManager::HandleSavePost(void* raw_req) {
    auto* req = static_cast<httpd_req_t*>(raw_req);
    auto* self = static_cast<WifiManager*>(req->user_ctx);
    if (req->content_len <= 0 || req->content_len > 1024) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Invalid form size");
        return ESP_FAIL;
    }

    std::string body(static_cast<size_t>(req->content_len), '\0');
    int total_read = 0;
    while (total_read < req->content_len) {
        const int r = httpd_req_recv(req, body.data() + total_read, req->content_len - total_read);
        if (r <= 0) return ESP_FAIL;
        total_read += r;
    }

    WifiConfig cfg;
    cfg.ssid = ParseFormField(body, "ssid");
    cfg.password = ParseFormField(body, "pass");
    cfg.server_url = ParseFormField(body, "url");
    if (cfg.ssid.empty()) {
        httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "SSID is required");
        return ESP_FAIL;
    }
    self->SaveConfig(cfg);

    httpd_resp_set_type(req, "text/html");
    httpd_resp_send(
        req,
        "<!doctype html><html><meta charset='utf-8'><body style='font-family:sans-serif;text-align:center;margin-top:40px'>"
        "<h3>Da luu cau hinh Wi-Fi thanh cong!</h3>"
        "<p>EduBot AI dang khoi dong lai va ket noi vao mang nha ban...</p></body></html>",
        HTTPD_RESP_USE_STRLEN);

    // Restart asynchronously so TCP response flushes cleanly to phone browser
    xTaskCreate(&WifiManager::DelayedRestartTask, "edubot_reboot", 2048, nullptr, 3, nullptr);
    return ESP_OK;
}

std::string WifiManager::StartCaptivePortal() {
    const std::string ap_ssid = GetApSsid();
    wifi_config_t ap_cfg = {};
    std::strncpy(reinterpret_cast<char*>(ap_cfg.ap.ssid), ap_ssid.c_str(), sizeof(ap_cfg.ap.ssid) - 1);
    ap_cfg.ap.ssid_len = static_cast<uint8_t>(ap_ssid.size());
    ap_cfg.ap.max_connection = 4;
    ap_cfg.ap.authmode = WIFI_AUTH_OPEN;

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());

    // Start UDP DNS Hijack Server (port 53 -> 192.168.4.1) for auto-popup on Android/iOS
    if (!dns_running_.exchange(true)) {
        xTaskCreate(&WifiManager::DnsHijackTask, "edubot_dns", 4096, this, 4, nullptr);
    }

    httpd_config_t server_cfg = HTTPD_DEFAULT_CONFIG();
    server_cfg.max_uri_handlers = 10;
    httpd_handle_t server = nullptr;
    if (httpd_start(&server, &server_cfg) == ESP_OK) {
        httpd_server_ = server;
        auto root_h = reinterpret_cast<esp_err_t (*)(httpd_req_t*)>(HandleRootGet);
        auto save_h = reinterpret_cast<esp_err_t (*)(httpd_req_t*)>(HandleSavePost);
        auto redir_h = reinterpret_cast<esp_err_t (*)(httpd_req_t*)>(HandleCaptiveRedirect);

        const httpd_uri_t uris[] = {
            {.uri = "/", .method = HTTP_GET, .handler = root_h, .user_ctx = this},
            {.uri = "/save", .method = HTTP_POST, .handler = save_h, .user_ctx = this},
            {.uri = "/generate_204", .method = HTTP_GET, .handler = redir_h, .user_ctx = this},
            {.uri = "/hotspot-detect.html", .method = HTTP_GET, .handler = redir_h, .user_ctx = this},
            {.uri = "/connecttest.txt", .method = HTTP_GET, .handler = redir_h, .user_ctx = this},
            {.uri = "/ncsi.txt", .method = HTTP_GET, .handler = redir_h, .user_ctx = this},
            {.uri = "/fwlink", .method = HTTP_GET, .handler = redir_h, .user_ctx = this},
        };
        for (const auto& u : uris) {
            httpd_register_uri_handler(server, &u);
        }
        httpd_register_err_handler(
            server,
            HTTPD_404_NOT_FOUND,
            [](httpd_req_t* req, httpd_err_code_t) -> esp_err_t {
                return WifiManager::HandleCaptiveRedirect(req);
            });
    }

    ESP_LOGI(kTag, "Captive Portal + UDP DNS (53) started on AP '%s' (http://192.168.4.1)", ap_ssid.c_str());
    return ap_ssid;
}

void WifiManager::StopCaptivePortal() {
    dns_running_.store(false);
    if (httpd_server_ != nullptr) {
        httpd_stop(static_cast<httpd_handle_t>(httpd_server_));
        httpd_server_ = nullptr;
    }
}

}  // namespace edubot::wifi
