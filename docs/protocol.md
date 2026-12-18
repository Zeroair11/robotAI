# EduBot AI — Đặc tả Giao thức Giao tiếp (Protocol Specification v1)

Tài liệu này mô tả đầy đủ giao thức HTTPS, WebSocket và MCP giữa **Robot ESP32-S3 N16R8** (hoặc **Web Voice Simulator**), **Backend FastAPI** và **Cổng Phụ huynh (Parent Live Monitor)**. Giao thức kế thừa trực tiếp thiết kế **Xiaozhi AI v1** và mở rộng các bản tin phục vụ giáo dục trẻ nhỏ & kiểm soát phụ huynh.

---

## 1. Thông số Âm thanh & Giao thức Chuẩn

Nguồn chân lý tại `config/system.config.yaml`:
- **Protocol Version:** `1`
- **Audio Codec (Hardware ESP32-S3):** `opus` (Raw Opus packets over WebSocket Binary frames)
- **Audio Codec (Web Simulator tùy chọn):** `pcm16` (16-bit Little-Endian PCM) hoặc `opus`, thương lượng trong gói `hello`
- **Sample Rate:** `16000 Hz`
- **Channels:** `1` (Mono)
- **Frame Duration:** `60 ms` (= `960` mẫu PCM / khung; `1920` byte PCM16 / khung)
- **Opus Bitrate khuyến nghị:** `24 kbps` (VBR, tối ưu giọng nói + tiết kiệm băng thông)

---

## 2. Giai đoạn 1 — Wi-Fi Provisioning (Captive Portal)

Khi thiết bị khởi động và không tìm thấy thông tin Wi-Fi trong NVS (`namespace: "edubot_cfg"`), hoặc người dùng giữ nút `PTT (GPIO 0)` trong 5 giây lúc khởi động:
1. ESP32-S3 phát Wi-Fi AP mở: `EduBot-XXXX` (4 ký tự cuối của MAC).
2. Khởi chạy DNS Captive Portal chuyển hướng mọi domain về `192.168.4.1`.
3. Trang cấu hình nội bộ cho phép nhập:
   - `wifi_ssid` (bắt buộc)
   - `wifi_password` (tùy chọn với mạng mở)
   - `server_url` (tùy chọn — mặc định lấy từ `CONFIG_EDUBOT_OTA_URL` trong `Kconfig.projbuild`, ví dụ `http://192.168.1.100:8000`)
4. Thiết bị lưu vào NVS và tự khởi động lại ở chế độ Station (`STA`).

---

## 3. Giai đoạn 2 — OTA Check & Kích hoạt Mã 6 Số (Chuẩn Xiaozhi)

Sau khi kết nối Wi-Fi, Robot gửi yêu cầu HTTP kiểm tra trạng thái kích hoạt và phiên bản firmware.

### 3.1. Request
`POST /api/v1/ota/check`

Headers:
```http
Content-Type: application/json
Device-Id: AA:BB:CC:DD:EE:FF
Client-Id: edubot-esp32s3-aabbccddeeff
User-Agent: EduBot-ESP32S3/1.0.0
```

Body:
```json
{
  "mac_address": "AA:BB:CC:DD:EE:FF",
  "chip_model": "esp32s3",
  "board_profile": "esp32s3-n16r8",
  "firmware_version": "1.0.0",
  "flash_size_mb": 16,
  "psram_size_mb": 8
}
```

### 3.2. Response A — Thiết bị CHƯA kích hoạt (Chờ ghép nối)
Server sinh mã xác thực **6 chữ số** (lưu Redis TTL `600s` + đồng bộ bảng `devices`). Robot hiển thị mã to rõ trên màn hình TFT và định kỳ gọi lại mỗi 5 giây đến khi được phụ huynh kích hoạt.

```json
{
  "success": true,
  "activated": false,
  "activation": {
    "code": "482915",
    "message": "Nhập mã 482915 trên ứng dụng EduBot AI của Ba Mẹ",
    "expires_in_seconds": 600
  },
  "server_time": {
    "timestamp_ms": 1765267200000,
    "timezone_offset_minutes": 420
  },
  "firmware": {
    "has_update": false,
    "version": "1.0.0"
  }
}
```

### 3.3. Response B — Thiết bị ĐÃ kích hoạt (Sẵn sàng kết nối WebSocket & kiểm tra OTA)
Khi phụ huynh gọi `POST /api/v1/devices/activate` với mã `482915` và chọn hồ sơ bé (`child_id`), lần gọi `/api/v1/ota/check` tiếp theo trả về:

```json
{
  "success": true,
  "activated": true,
  "device_id": "550e8400-e29b-41d4-a716-446655440000",
  "websocket": {
    "url": "ws://192.168.1.100:8000/ws/device",
    "token": "<device_jwt_token>",
    "protocol_version": 1
  },
  "firmware": {
    "has_update": true,
    "version": "1.1.0",
    "url": "http://192.168.1.100:8000/api/v1/ota/download/edubot-esp32s3-n16r8-v1.1.0.bin",
    "size_bytes": 1842688,
    "checksum_sha256": "a1b2c3d4...",
    "release_notes": "Cải thiện độ nhạy WakeNet và thêm biểu cảm mới"
  },
  "server_time": {
    "timestamp_ms": 1765267200000,
    "timezone_offset_minutes": 420
  }
}
```

> **Quy tắc OTA phía Firmware:** Nếu `firmware.has_update == true`, thiết bị chuyển sang trạng thái `OTA_UPDATING`, tải luồng HTTP vào phân vùng OTA không hoạt động (`ota_0` ↔ `ota_1`), hiển thị `%` trên LVGL, kiểm tra `SHA-256` khớp `checksum_sha256` trước khi gọi `esp_ota_set_boot_partition()` và reboot.

---

## 4. Giai đoạn 3 — Giao thức WebSocket Robot (`/ws/device`)

### 4.1. Kết nối & Xác thực
URL: `ws://<host>:8000/ws/device` (hoặc truyền `?token=<device_jwt_token>` cho Web Voice Simulator vì Browser WebSocket API không cho phép tùy biến header `Authorization`).

Headers (cho Firmware ESP32-S3):
```http
Authorization: Bearer <device_jwt_token>
Protocol-Version: 1
Device-Id: AA:BB:CC:DD:EE:FF
Client-Id: edubot-esp32s3-aabbccddeeff
```

### 4.2. Bản tin Handshake (`hello`)
**Client → Server:**
```json
{
  "type": "hello",
  "version": 1,
  "transport": "websocket",
  "client_type": "esp32s3",
  "features": {
    "mcp": true,
    "chime": true,
    "barge_in": true
  },
  "audio_params": {
    "format": "opus",
    "sample_rate": 16000,
    "channels": 1,
    "frame_duration": 60
  }
}
```
*(Web Voice Simulator gửi `"client_type": "web_simulator"` và `"audio_params.format": "pcm16"`.)*

**Server → Client:**
```json
{
  "type": "hello",
  "transport": "websocket",
  "session_id": "sess_9f82b1c0",
  "audio_params": {
    "format": "opus",
    "sample_rate": 16000,
    "channels": 1,
    "frame_duration": 60
  },
  "child_profile": {
    "name": "Bé Bống",
    "age": 4,
    "age_group": "4-5",
    "mode": "storyteller",
    "vad_silence_timeout_ms": 1400,
    "max_volume_percent": 75,
    "chime_on_listen_start": true
  },
  "ai_ready": true
}
```
*(Nếu chưa cấu hình API Key Cloud AI, `ai_ready` là `false` và Server gửi thêm cảnh báo cấu hình thân thiện khi bắt đầu phiên thoại.)*

---

### 4.3. Luồng Trò chuyện Thoại (Voice Turn Lifecycle)

```mermaid
sequenceDiagram
    participant Robot as ESP32-S3 / Simulator
    participant Server as FastAPI /ws/device
    participant AI as Cloud AI + Education Engine
    participant Parent as Parent Monitor (/ws/parent)

    Robot->>Server: JSON {"type":"listen","state":"start","mode":"auto"}
    Server-->>Robot: JSON {"type":"chime","sound":"listen_start"}
    Robot->>Server: Binary Frames (Opus 60ms / PCM16) ...
    Note over Server: Silero VAD ONNX phát hiện im lặng (1800/1400/1000ms)
    Robot->>Server: JSON {"type":"listen","state":"stop"}
    Server->>AI: Guardrail Input -> Gemini Direct Audio / ASR+LLM
    Server-->>Robot: JSON {"type":"stt","text":"Vì sao bầu trời màu xanh?"}
    Server-->>Parent: JSON {"type":"transcript_turn","role":"child","text":"..."}
    AI-->>Server: Trả lời ngắn gọn + Emotion + MCP Tools
    Server-->>Robot: JSON {"type":"llm","emotion":"happy","mood_tag":"curious","text":"..."}
    Server-->>Robot: JSON {"type":"tts","state":"start"}
    Server-->>Robot: JSON {"type":"tts","state":"sentence_start","text":"..."}
    Server-->>Robot: Binary Audio Frames (Opus 60ms / MP3-PCM cho Simulator)
    Server-->>Robot: JSON {"type":"tts","state":"stop"}
    Server-->>Parent: JSON {"type":"transcript_turn","role":"assistant","text":"..."}
```

### 4.4. Danh mục Bản tin JSON Điều khiển (`/ws/device`)

| Chiều | `type` | Payload chính | Ý nghĩa |
| :--- | :--- | :--- | :--- |
| C → S | `listen` | `{"state":"start"\|"stop"\|"detect","mode":"auto"\|"manual"\|"realtime","text":"..."}` | Bắt đầu/dừng thu âm; `detect` khi WakeNet phát hiện từ đánh thức |
| C → S | `abort` | `{"reason":"wake_word_detected"\|"ptt_pressed"\|"touch"}` | Ngắt lời robot (Barge-in) ngay lập tức |
| C → S | `text_input` | `{"text":"..."}` | Gửi câu văn bản trực tiếp (hữu ích cho Web Simulator & kiểm thử) |
| C → S | `touch` | `{"gesture":"pat"\|"hold"}` | Cảm biến TTP223 (GPIO 8) khi bé xoa đầu robot |
| C → S | `telemetry` | `{"battery_percent":85,"rssi":-58,"free_heap":180000,"free_psram":6200000}` | Báo cáo pin và tình trạng phần cứng định kỳ |
| C ↔ S | `ping` / `pong` | `{"ts":1765267200000}` | Giữ kết nối sống mỗi 30 giây |
| S → C | `chime` | `{"sound":"listen_start"\|"reward_star"\|"sleep"\|"pat_giggle"}` | Yêu cầu firmware phát âm thanh phản hồi nội bộ |
| S → C | `stt` | `{"text":"...","language":"vi"}` | Kết quả nhận diện giọng nói của bé |
| S → C | `llm` | `{"text":"...","emotion":"happy"\|"thinking"\|"curious"\|"loving"\|"sleepy"\|"encouraging","mood_tag":"...","mode":"..."}` | Nội dung trả lời và cảm xúc hiển thị khuôn mặt LVGL |
| S → C | `tts` | `{"state":"start"\|"sentence_start"\|"sentence_end"\|"stop","text":"...","audio_format":"opus"\|"mp3","is_broadcast":false}` | Điều phối phát loa (kể cả Parent Broadcast) |
| S → C | `system_notice` | `{"code":"QUOTA_EXCEEDED"\|"QUIET_HOURS"\|"API_KEY_MISSING","message":"..."}` | Thông báo hết giờ chơi, giờ đi ngủ, hoặc chưa nhập API key |
| C ↔ S | `mcp` | `{"payload":{...JSON-RPC 2.0...}}` | Kênh gọi công cụ MCP 2 chiều |

---

## 5. Giao thức MCP (Model Context Protocol — JSON-RPC 2.0)

Các gói MCP được bọc trong JSON WebSocket `{"type": "mcp", "session_id": "...", "payload": { ... }}`.

### 5.1. Công cụ phía Thiết bị (Server → Device `tools/call`)
| Method / Tool | Tham số | Hành vi trên ESP32-S3 |
| :--- | :--- | :--- |
| `self.set_emotion` | `{"emotion": "happy"\|"sad"\|"curious"\|"sleepy"\|"loving"\|"surprised"\|"listening"}` | Đổi biểu cảm hoạt ảnh trên màn hình LVGL |
| `self.set_led` | `{"r": 0..255, "g": 0..255, "b": 0..255, "pattern": "solid"\|"breathe"\|"rainbow"\|"off"}` | Điều khiển LED RGB WS2812 (`GPIO 48`) |
| `self.set_volume` | `{"volume": 0..75}` | Chỉnh âm lượng MAX98357A (cả Server và Firmware đều kẹp trần `<= 75%`) |
| `self.play_sfx` | `{"name": "chime"\|"applause"\|"giggle"\|"lullaby"\|"star"}` | Phát hiệu ứng âm thanh khen thưởng / tương tác |
| `self.sleep` | `{"reason": "parent_command"\|"quiet_hours"\|"quota_reached"}` | Tắt chân `SD` Amp (`GPIO 17`), giảm sáng PWM `BLK` (`GPIO 13`), chuyển trạng thái `SLEEPING` |
| `self.get_device_status` | `{}` | Trả về mức pin, âm lượng, độ sáng, trạng thái state machine |

Ví dụ Server gọi `self.play_sfx`:
```json
{
  "type": "mcp",
  "payload": {
    "jsonrpc": "2.0",
    "id": 42,
    "method": "tools/call",
    "params": {
      "name": "self.play_sfx",
      "arguments": { "name": "applause" }
    }
  }
}
```

### 5.2. Công cụ Giáo dục phía Server (LLM Tool Calling nội bộ)
- `edu.award_star(stars: 1..3, reason: str)` — Cộng sao thưởng vào `learning_progress` và tự động gửi `self.play_sfx("applause")` + `self.set_emotion("happy")` xuống robot.
- `edu.record_vocabulary(word: str, meaning_vi: str, language: "vi"|"en")` — Lưu từ mới bé vừa học để hiển thị trong Báo cáo Học tập (`/reports`).
- `edu.switch_mode(mode: "storyteller"|"wordplay"|"curiosity"|"miniquiz"|"goodhabits")` — Chuyển chế độ chơi-mà-học.

---

## 6. Giao thức Live Monitor cho Phụ huynh (`/ws/parent`)

Kết nối: `ws://<host>:8000/ws/parent?token=<parent_access_jwt>`

Server chỉ đăng ký luồng sự kiện thuộc đúng `user_id` của phụ huynh đang đăng nhập (không bao giờ rò rỉ dữ liệu gia đình khác).

### 6.1. Sự kiện Server → Phụ huynh
| `type` | Payload mẫu | Mô tả |
| :--- | :--- | :--- |
| `snapshot` | `{"devices":[...], "unread_alerts": 2}` | Trạng thái tức thì ngay khi mở trang `/monitor` |
| `device_state` | `{"device_id":"...","status":"listening","emotion":"curious","mode":"curiosity","volume":60,"battery_percent":88,"daily_used_minutes":18,"daily_limit_minutes":30}` | Cập nhật trạng thái thực của robot & hạn mức |
| `transcript_turn` | `{"device_id":"...","conversation_id":"...","role":"child"\|"assistant"\|"parent_broadcast","text":"...","mood_tag":"happy","safety_flag":false,"latency_ms":640,"timestamp":"..."}` | Dòng hội thoại trực tiếp đã che PII |
| `safety_alert` | `{"alert_id":"...","alert_type":"safety_flag"\|"negative_mood"\|"quota_reached","severity":"warning","message":"..."}` | Cảnh báo tức thời cho phụ huynh |
| `command_ack` | `{"command":"parent_broadcast","device_id":"...","status":"delivered"\|"device_offline"}` | Xác nhận lệnh điều khiển từ xa |

### 6.2. Lệnh Phụ huynh → Server (Hỗ trợ cả WS và REST API tương ứng)
- `{"type": "parent_broadcast", "device_id": "...", "message": "Bống ơi, 5 phút nữa đi tắm nhé, mẹ yêu con!"}`
- `{"type": "switch_mode", "device_id": "...", "mode": "goodhabits"}`
- `{"type": "set_volume", "device_id": "...", "volume": 55}` *(tự động kẹp `0..75`)*
- `{"type": "instant_sleep", "device_id": "...", "reason": "parent_command"}`
- `{"type": "wake_device", "device_id": "..."}`

---

## 7. Mã lỗi Chuẩn (Standard Error Envelope)

Mọi lỗi HTTP trả về thống nhất:
```json
{
  "success": false,
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Bạn đã gửi quá nhiều yêu cầu, vui lòng thử lại sau ít giây.",
    "request_id": "d290f1ee-6c54-4b01-90e6-d701748f0851"
  }
}
```
Các mã lỗi chuẩn: `VALIDATION_ERROR` (422), `UNAUTHORIZED` (401), `FORBIDDEN` (403), `NOT_FOUND` (404), `CONFLICT` (409), `RATE_LIMIT_EXCEEDED` (429), `AI_PROVIDER_NOT_CONFIGURED` (503), `INTERNAL_SERVER_ERROR` (500).
