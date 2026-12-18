#pragma once

#include <atomic>
#include <string>
#include "esp_err.h"

namespace edubot::wifi {

struct WifiConfig {
    std::string ssid;
    std::string password;
    std::string server_url;
};

class WifiManager {
public:
    esp_err_t Init();
    bool LoadConfig(WifiConfig& out_cfg) const;
    esp_err_t SaveConfig(const WifiConfig& cfg);
    esp_err_t ClearConfig();

    bool ConnectStation(const WifiConfig& cfg, uint32_t timeout_ms = 20000);
    std::string StartCaptivePortal();
    void StopCaptivePortal();

    std::string GetMacAddress() const;
    std::string GetApSsid() const;
    int GetRssi() const;

    // Strict `&`-delimited URL-encoded form parser (safe with special chars in Wi-Fi passwords)
    static std::string ParseFormField(const std::string& body, const std::string& key);

private:
    static esp_err_t HandleRootGet(void* req);
    static esp_err_t HandleSavePost(void* req);
    static esp_err_t HandleCaptiveRedirect(void* req);
    static void DnsHijackTask(void* arg);
    static void DelayedRestartTask(void* arg);

    std::atomic<bool> dns_running_{false};
    void* httpd_server_ = nullptr;
};

}  // namespace edubot::wifi
