# EduBot AI — Kiến trúc Hệ thống (System Architecture)

## 1. Tổng quan Dự án

**EduBot AI** là nền tảng Robot Chatbot AI giáo dục dành cho trẻ nhỏ từ **2 đến 7 tuổi**, kế thừa kiến trúc giao tiếp thời gian thực, quy trình nạp firmware và kích hoạt mã 6 chữ số của hệ sinh thái **Xiaozhi AI** (`xiaozhi-esp32` & `xiaozhi-esp32-server`), kết hợp với Cloud AI API và hệ sinh thái quản trị gia đình đa người dùng.

### Nguyên tắc Kiến trúc Cốt lõi
| Tầng | Mẫu kiến trúc | Công nghệ chính |
| :--- | :--- | :--- |
| **Configuration** | Single Source of Truth | `config/system.config.yaml` + `.env` + `/api/v1/system/public-config` |
| **Backend** | Modular Layered (`API/Gateway → Middleware → Service → Repository → DB`) + Strategy/Plugin Pattern | Python 3.11+, FastAPI, AsyncIO, SQLAlchemy 2.0, Alembic, PostgreSQL 16, Redis 7 |
| **Frontend** | Feature-Based Modular (`features/` + `shared/` + `middleware/`) | React 18+, TypeScript (strict), Vite, TailwindCSS, Zustand, `esptool-js` |
| **Firmware** | Component-Based HAL + FreeRTOS Event-Driven State Machine | ESP-IDF v5.3+, C/C++, ESP-SR (WakeNet + AFE), Opus 60ms, LVGL |

---

## 2. Sơ đồ Kiến trúc Tổng thể

```mermaid
flowchart LR
    subgraph Hardware["ESP32-S3 N16R8 Robot (Firmware)"]
        MIC["INMP441 Mic\nI2S_NUM_0"] --> SR["ESP-SR\nWakeNet + AEC/NS"]
        SR --> OPUS_ENC["Opus Encoder\n16kHz Mono 60ms"]
        OPUS_DEC["Opus Decoder\n+ Chime SFX"] --> AMP["MAX98357A Amp\nI2S_NUM_1"]
        SM["FreeRTOS Event-Driven\nState Machine"] --> LVGL["TFT ST7789/GC9A01\nLVGL Faces & OTA %"]
        SM --> LED["WS2812 RGB\nGPIO 48"]
        BTN["PTT / Vol / TTP223"] --> SM
        MCP_DEV["MCP Device Server"] --> SM
    end

    subgraph Backend["FastAPI Backend (Modular Layered)"]
        HTTP_MW["HTTP Middleware Stack\nRequestID -> CORS -> Headers -> RateLimit -> Auth -> Audit -> Error"]
        WS_MW["WS Pipeline Middleware\nWSAuth -> WSRateLimit -> DailyQuota -> Guardrail -> Telemetry"]
        DEV_GW["Device Gateway\n/ws/device"]
        PAR_GW["Parent Monitor Gateway\n/ws/parent"]
        EDU["Education Engine\nPedagogy (2-7y) + 5 Modes + Guardrails + Memory"]
        PROV["AI Strategy Plugins\nSilero VAD | Gemini Direct Audio | Deepgram | OpenAI | Edge-TTS | ElevenLabs"]
        MCP_R["MCP Router & Edu Tools"]
        SVC["Services Layer"]
        REPO["User-Scoped Repositories\n(WHERE user_id = :uid)"]
    end

    subgraph Data["Persistence & Storage"]
        PG[("PostgreSQL 16\n10 Tables, UUID v4")]
        RD[("Redis 7\nRateLimit, PubSub, Pairing, Quota")]
        OTA[("Volume: storage/ota_bins\n.bin Firmware Releases")]
    end

    subgraph Frontend["Parent Portal & Web Flasher (React + TS)"]
        MON["Parent Live Monitor\n/monitor"]
        FL["Web Flasher\nesptool-js USB"]
        SIM["Web Voice Simulator\n/simulator"]
        CRUD["Dashboard / Children /\nSafety / Reports / Devices"]
    end

    Hardware <-->|"HTTPS OTA & WSS\nJSON + Binary Opus"| DEV_GW
    DEV_GW --> WS_MW --> EDU --> PROV
    EDU --> MCP_R
    PAR_GW <-->|"WSS Live Stream &\nRemote Commands"| MON
    DEV_GW <-->|"Redis PubSub /\nLive Hub"| PAR_GW
    Frontend <-->|"REST HTTPS + JWT"| HTTP_MW --> SVC --> REPO
    REPO --> PG
    SVC --> RD
    SVC --> OTA
    FL -.->|"Web Serial API\nUSB 921600bps"| Hardware
    SIM <-->|"WSS Simulator"| DEV_GW
```

---

## 3. Kiến trúc Cấu hình Thống nhất (Unified Config)

Mọi thông số giao thức, VAD theo độ tuổi, giới hạn giáo dục, rate limit và danh mục Cloud AI được định nghĩa duy nhất tại [`config/system.config.yaml`](../config/system.config.yaml):

1. **Backend (`app/core/config.py`)**:
   - Đọc `config/system.config.yaml` bằng PyYAML và ánh xạ vào mô hình Pydantic Settings có kiểm kiểu chặt chẽ.
   - Biến môi trường trong `.env` chỉ chứa secrets & endpoint triển khai (`DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `FERNET_KEY`, `INITIAL_ADMIN_*`, API keys) và ghi đè khi cần.
   - Backend khởi động thành công **ngay cả khi `GEMINI_API_KEY` để trống**; hệ thống chỉ phát thông báo hướng dẫn cấu hình khi bắt đầu phiên thoại mà chưa có khóa hợp lệ (cả mức hệ thống lẫn mức người dùng).
   - Cung cấp endpoint công khai `GET /api/v1/system/public-config` (không lộ secrets).
2. **Frontend (`src/config/app.config.ts`)**:
   - Đọc `VITE_API_BASE_URL`, `VITE_WS_BASE_URL` lúc build/runtime, sau đó gọi `GET /api/v1/system/public-config` để đồng bộ danh sách chế độ học, giới hạn âm lượng tối đa (`75%`), danh mục nhà cung cấp AI và cấu hình Web Flasher.
3. **Firmware (`firmware/main/config/`)**:
   - `board_config.h`: Định nghĩa pinout cứng chuẩn **ESP32-S3-WROOM-1-N16R8** (tuyệt đối tránh chân Octal PSRAM GPIO 35–37).
   - `audio_config.h`: Khớp thông số Opus (`16000 Hz`, mono, `60 ms`) với `config/system.config.yaml`.
   - `Kconfig.projbuild`: Tùy biến qua `idf.py menuconfig` (loại màn hình ST7789/GC9A01, OTA Server URL, ngôn ngữ, wake word).

---

## 4. Kiến trúc Backend & Tầng Middleware

### 4.1. Luồng phân lớp (Modular Layered Architecture)
```text
API Router / WS Gateway  ──►  Middleware  ──►  Service Layer  ──►  Repository Layer  ──►  PostgreSQL / Redis
                                                    │
                                                    ├──► Education Engine (Pedagogy, Modes, Guardrails)
                                                    ├──► Cloud AI Providers (Strategy Pattern)
                                                    └──► MCP Router (Device & Edu Tools)
```

- **Routers (`app/api/v1/`)** không truy cập trực tiếp `AsyncSession` để viết SQL; mọi nghiệp vụ đi qua `services/`.
- **Repositories (`app/repositories/`)** kế thừa `UserScopedRepository`, bắt buộc nhận `user_id: UUID` cho mọi thao tác `get`, `list`, `update`, `delete` trên tài nguyên gia đình để đảm bảo **cô lập dữ liệu tuyệt đối giữa các phụ huynh**.

### 4.2. Thứ tự HTTP Middleware Stack (Bắt buộc)
Mọi HTTP request đi qua đúng 7 lớp theo thứ tự từ ngoài vào trong:
1. `RequestIDMiddleware`: Sinh/lan truyền `X-Request-ID` (UUID v4) vào context logging & header trả về.
2. `CORSMiddleware`: Kiểm soát nguồn gốc theo `CORS_ORIGINS`.
3. `SecurityHeadersMiddleware`: Gắn `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `X-XSS-Protection`.
4. `RateLimitMiddleware`: Redis Sliding Window theo IP và `user_id` (`120 req/min` cho API, `10 req/min` cho Auth, `30 req/min` cho OTA check).
5. `AuthContextMiddleware`: Giải mã JWT Bearer Token (nếu có) và gắn `request.state.user_id`, `request.state.role` vào ngữ cảnh.
6. `AuditAndLatencyMiddleware`: Đo thời gian xử lý (`X-Process-Time-Ms`) và ghi structured audit log cho các hành động nhạy cảm.
7. `GlobalExceptionMiddleware`: Chuẩn hóa mọi ngoại lệ thành JSON thống nhất:
   ```json
   {
     "success": false,
     "error": {
       "code": "ERROR_CODE",
       "message": "Thông báo dễ hiểu",
       "request_id": "uuid"
     }
   }
   ```

### 4.3. WebSocket Pipeline Middleware (`/ws/device`)
```mermaid
flowchart LR
    A["1. WSAuthMiddleware\nXác thực Device Token / JWT"] --> B["2. WSRateLimitMiddleware\nGiới hạn lượt nói/phút & khung binary"]
    B --> C["3. DailyQuotaMiddleware\nKiểm tra phút/ngày & Quiet Hours"]
    C --> D["4. GuardrailMiddleware\nLọc nội dung 2 chiều & che PII"]
    D --> E["5. TelemetryMiddleware\nGhi latency ms, mood, phát sang /ws/parent"]
```

---

## 5. Mô hình Dữ liệu & Cô lập Đa người dùng (PostgreSQL 16)

Tất cả khóa chính đều dùng `UUID v4`. Các bảng tài nguyên đều có `user_id FK -> users.id` kèm index.

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has"
    users ||--o{ children : "owns"
    users ||--o{ devices : "owns"
    users ||--o{ provider_configs : "configures"
    users ||--o{ conversations : "owns"
    users ||--o{ parent_alerts : "receives"
    children ||--o{ devices : "assigned_to"
    children ||--o{ conversations : "participates"
    children ||--o{ learning_progress : "tracks"
    devices ||--o{ conversations : "hosts"
    conversations ||--o{ messages : "contains"
    users ||--o{ ota_releases : "uploads (ADMIN)"

    users {
        uuid id PK
        string email UK
        string password_hash
        string full_name
        string role "PARENT | ADMIN"
        bool is_active
        datetime created_at
    }
    children {
        uuid id PK
        uuid user_id FK
        string name
        int age "2..7"
        string age_group "2-3 | 4-5 | 6-7"
        json interests
        string default_mode
        int daily_limit_minutes
        json quiet_hours
        json blocked_keywords
    }
    devices {
        uuid id PK
        uuid user_id FK
        uuid child_id FK
        string mac_address UK
        string name
        string chip_model "esp32s3"
        string firmware_version
        string activation_code
        bool is_activated
        int volume_percent "0..75"
        string current_mode
        string status "offline|idle|listening|thinking|speaking|sleeping"
        int battery_percent
    }
    provider_configs {
        uuid id PK
        uuid user_id FK
        string asr_provider
        string llm_provider
        string llm_model
        string tts_provider
        string tts_voice
        string speech_rate
        text api_key_encrypted "Fernet"
    }
    conversations {
        uuid id PK
        uuid user_id FK
        uuid child_id FK
        uuid device_id FK
        string mode
        int duration_seconds
        datetime started_at
        datetime ended_at
    }
    messages {
        uuid id PK
        uuid user_id FK
        uuid conversation_id FK
        string role "child | assistant | parent_broadcast"
        text content_masked
        bool safety_flag
        string safety_reason
        string mood_tag "happy|curious|calm|sad|scared|angry"
        int latency_ms
    }
    learning_progress {
        uuid id PK
        uuid user_id FK
        uuid child_id FK
        string mode
        int stars_earned
        json vocabulary_words
        int sessions_count
    }
    parent_alerts {
        uuid id PK
        uuid user_id FK
        uuid child_id FK
        uuid device_id FK
        string alert_type "safety_flag|quota_reached|negative_mood|offline"
        string severity "info|warning|critical"
        text message
        bool is_read
    }
    ota_releases {
        uuid id PK
        uuid uploaded_by FK
        string version UK
        string board_profile "esp32s3-n16r8"
        string chip_model "esp32s3"
        string file_path
        int file_size_bytes
        string checksum_sha256
        bool is_active
        text release_notes
    }
```

---

## 6. Voice AI Pipeline & Động cơ Giáo dục (2–7 tuổi)

### 6.1. Chiến lược "1 API Key Chạy Ngay"
- **Mặc định**: `Gemini Direct Audio` (`gemini-2.5-flash`) tiếp nhận trực tiếp đoạn audio đầu vào (đã cắt bằng **Silero VAD ONNX**), sinh văn bản trả lời ngắn gọn (`<= 180 tokens`) kèm gọi công cụ MCP và chuyển giọng nói qua **Edge-TTS** (`vi-VN-HoaiMyNeural`, tốc độ `-10%`, miễn phí không cần key).
- **Mở rộng Plugin**: Kiến trúc Strategy (`ASRProvider`, `LLMProvider`, `TTSProvider`) cho phép người dùng chuyển sang Deepgram Nova-2, OpenAI Whisper, OpenAI GPT, ElevenLabs, OpenAI TTS trên giao diện cấu hình mà không cần sửa code.

### 6.2. Sư phạm & An toàn theo Nhóm tuổi
| Nhóm tuổi | VAD Silence Timeout | Đặc trưng Sư phạm |
| :--- | :---: | :--- |
| **2–3 tuổi** | `1800 ms` | Câu cực ngắn (1–2 câu), từ tượng thanh vui nhộn, lặp lại dịu dàng, gọi tên bé thường xuyên |
| **4–5 tuổi** | `1400 ms` | Câu đơn giản sinh động (2–3 câu), đặt câu hỏi gợi mở, khuyến khích kể tiếp và tưởng tượng |
| **6–7 tuổi** | `1000 ms` | Giải thích logic bước nhỏ, mở rộng vốn từ Việt–Anh, toán phạm vi 20 và câu đố tư duy |

- **Guardrail 2 chiều**:
  - *Đầu vào*: Phát hiện từ khóa cấm của gia đình + bộ lọc nội dung bạo lực, 18+, kinh dị/ma quái, ngôn từ xấu; che thông tin cá nhân (SĐT, địa chỉ, tên trường) trước khi lưu DB; gắn nhãn cảm xúc (`mood_tag`) và sinh `parent_alerts` khi bé buồn/sợ hãi.
  - *Đầu ra*: Kiểm tra lại câu trả lời của LLM, cắt gọn vượt ngưỡng token, đảm bảo giọng điệu tích cực, an toàn tuyệt đối.

---

## 7. Trung tâm Phụ huynh & Điều khiển Từ xa

Kênh WebSocket `/ws/parent` liên kết trực tiếp với `DeviceSessionManager` trong Backend:
- **Live Check-in**: Đẩy tức thời trạng thái robot (`listening`, `speaking`, `sleeping`), biểu cảm, thời lượng chơi hôm nay (`used / limit`), và dòng hội thoại thời gian thực (**Live Transcript**).
- **Parent Broadcast**: Phụ huynh nhập câu nhắn → Backend tổng hợp giọng TTS ấm áp → gửi tín hiệu `abort` (nếu robot đang nói) và đẩy luồng âm thanh trực tiếp xuống loa robot đang kết nối.
- **Điều khiển từ xa**: Đổi chế độ học, chỉnh âm lượng (cứng trần `<= 75%` bảo vệ thính giác trẻ nhỏ), và **Cho robot đi ngủ ngay (Instant Sleep)** thông qua MCP `self.sleep`.

---

## 8. Kiến trúc Frontend (Feature-Based Modular)

```text
frontend/src/
├── config/app.config.ts          # VITE_* + đồng bộ /api/v1/system/public-config
├── middleware/                   # Axios Auth/Refresh Queue, Error Toast, AuthGuard, RoleGuard
├── shared/                       # UI Kit, AppLayout, RobotFaceCanvas, AudioEngine, Charts
└── features/
    ├── auth/                     # /login, /register
    ├── dashboard/                # /dashboard (KPI gia đình & trạng thái robot)
    ├── parent-monitor/           # /monitor (Live Check-in, Transcript, Broadcast, Remote Control)
    ├── children/                 # /children (Hồ sơ bé 2-7 tuổi)
    ├── safety/                   # /safety (Hạn mức phút, Quiet Hours, Từ khóa cấm, Nhật ký)
    ├── reports/                  # /reports (Biểu đồ kỹ năng 5 chế độ, Từ vựng, Sao thưởng)
    ├── devices/                  # /devices (Mã 6 số, Web Flasher esptool-js, Cloud AI, Admin OTA)
    └── simulator/                # /simulator (Web Voice Simulator End-to-End)
```

---

## 9. Kiến trúc Firmware ESP32-S3 N16R8

- **Component HAL (`main/hal/`)**: Đóng gói phần cứng độc lập (`hal_i2s`, `hal_display`, `hal_led`, `hal_button`, `hal_battery`), đọc 100% chân từ `main/config/board_config.h`.
- **Event-Driven State Machine (`main/app_state.cc`)**:
  ```mermaid
  stateDiagram-v2
      [*] --> WIFI_CONFIG: Chưa có Wi-Fi
      [*] --> ACTIVATING: Có Wi-Fi, chưa ghép nối
      [*] --> IDLE: Đã kích hoạt
      WIFI_CONFIG --> ACTIVATING: Lưu NVS thành công
      ACTIVATING --> IDLE: Phụ huynh xác nhận mã 6 số
      IDLE --> OTA_UPDATING: Có bản firmware mới
      OTA_UPDATING --> [*]: Verify SHA-256 & Reboot
      IDLE --> LISTENING: WakeNet / PTT / Touch
      LISTENING --> THINKING: VAD im lặng / Nhả PTT
      THINKING --> SPEAKING: Nhận luồng TTS từ Server
      SPEAKING --> LISTENING: Barge-in (PTT / WakeWord)
      SPEAKING --> IDLE: Kết thúc phát loa
      IDLE --> SLEEPING: Hết giờ / Lệnh MCP sleep
      SLEEPING --> IDLE: Phụ huynh mở khóa / Nhấn nút
  ```
- **Quản lý bộ nhớ N16R8**: RingBuffer audio, bộ đệm LVGL và bộ giải mã/mã hóa Opus được cấp phát vào **8MB Octal PSRAM** (`MALLOC_CAP_SPIRAM`) để giữ Internal SRAM trống cho Wi-Fi/TLS và ESP-SR DMA.
