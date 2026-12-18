# EduBot AI — Robot Chatbot AI Giáo Dục Trẻ Nhỏ (2–7 tuổi)

**EduBot AI** là dự án monorepo hoàn chỉnh (Firmware ESP32-S3 N16R8 + Backend FastAPI + Frontend React/TypeScript) xây dựng nền tảng **Robot bạn học AI dành cho trẻ từ 2 đến 7 tuổi**, kế thừa trọn vẹn kiến trúc giao tiếp thời gian thực và quy trình nạp/kích hoạt mã 6 số chuẩn **Xiaozhi AI** (`xiaozhi-esp32` & `xiaozhi-esp32-server`), kết hợp Cloud AI API và **Trung tâm Phụ huynh Theo dõi Trực tiếp**.

---

## Tính năng Nổi bật

- **Cấu hình Thống nhất (Single Source of Truth):** Tập trung toàn bộ thông số giao thức Opus 16kHz 60ms, VAD theo tuổi (`1800ms / 1400ms / 1000ms`), hạn mức giáo dục (`30 phút/ngày`, trần loa `<= 75%`), rate limits và danh mục Cloud AI tại [`config/system.config.yaml`](config/system.config.yaml).
- **"1 API Key chạy ngay":** Mặc định sử dụng **Gemini Direct Audio (`gemini-2.5-flash`)** xử lý thẳng audio đầu vào + Function Calling MCP, kết hợp **Edge-TTS (`vi-VN-HoaiMyNeural`, `-10%`)** hoàn toàn miễn phí. Backend khởi động thành công ngay cả khi chưa nhập `GEMINI_API_KEY` (cho phép nhập sau ngay trên giao diện Web và mã hóa bằng **Fernet**). Hỗ trợ cắm thêm plugin Deepgram, OpenAI Whisper/GPT/TTS, ElevenLabs.
- **Giáo dục & Bảo vệ Trẻ nhỏ (2–7 tuổi):**
  - 5 chế độ chơi-mà-học: **Kể chuyện (`Storyteller`)**, **Học từ vựng Việt–Anh (`WordPlay`)**, **Vì sao thế nhỉ? (`Curiosity`)**, **Đố vui & Tập đếm (`MiniQuiz`)**, **Thói quen tốt (`GoodHabits`)**.
  - **Guardrails 2 chiều:** Chặn tuyệt đối nội dung bạo lực, 18+, kinh dị/ma quái, ngôn từ xấu và từ khóa cấm của gia đình; tự động che thông tin cá nhân (**PII Masking**: SĐT, email, địa chỉ, tên trường); phát hiện cảm xúc tiêu cực (`sad`/`scared`) để cảnh báo phụ huynh; tự động chuyển chế độ ngủ (`sleepy` + MCP `self.sleep`) khi hết giờ chơi hoặc vào khung giờ ngủ (`Quiet Hours`).
- **Trung tâm Phụ huynh Trực tiếp (`/monitor`):**
  - Xem trực tiếp trạng thái, biểu cảm, hạn mức thời gian và **Live Transcript** qua WebSocket `/ws/parent`.
  - **Parent Broadcast:** Gửi lời nhắn từ Ba/Mẹ phát tức thì ra loa robot (tự ngắt câu robot đang nói để không chồng giọng).
  - Chuyển chế độ học tức thì, chỉnh âm lượng khóa an toàn `<= 75%`, và **Cho robot đi ngủ ngay (Instant Sleep)**.
- **Đa người dùng Cô lập Tuyệt đối:** Mọi tài nguyên gia đình đều có `user_id` bắt buộc lọc ở tầng `repositories/` và kênh WebSocket `/ws/parent`; mật khẩu băm **Argon2**, JWT Access/Refresh rotation, 7 lớp HTTP Middleware (có Redis Sliding Window Rate Limit) + 5 lớp WebSocket Middleware.
- **Nạp Code & Kích hoạt Chuẩn Xiaozhi cho ESP32-S3 N16R8:**
  - Nạp trực tiếp qua cáp USB ngay trên Chrome/Edge bằng **Web Flasher (`esptool-js`)** tại `/devices/flasher`, không cần cài ESP-IDF.
  - Captive Portal `EduBot-XXXX`, ghép nối **mã 6 chữ số** (`POST /api/v1/ota/check`), và cập nhật **Dual OTA không dây** có xác minh **SHA-256** + tự động rollback.

---

## Cấu trúc Monorepo

```text
edubot-ai/
├── config/system.config.yaml      # Cấu hình gốc thống nhất toàn hệ thống
├── storage/ota_bins/              # Volume lưu trữ firmware .bin (bền vững khi rebuild)
├── backend/                       # FastAPI (Python 3.11), SQLAlchemy 2.0, Alembic, Redis, WS Gateways
├── frontend/                      # React 18, TypeScript (strict), TailwindCSS, Zustand, esptool-js
├── firmware/                      # ESP-IDF v5.3+ (C/C++), Component HAL N16R8, ESP-SR, Opus, LVGL
├── docs/                          # Tài liệu Kiến trúc, Giao thức, Đấu nối N16R8 & Nạp Firmware
├── .env.example
└── docker-compose.yml
```

### Tài liệu Kỹ thuật Chi tiết (`docs/`)
- [Kiến trúc Hệ thống (`docs/architecture.md`)](docs/architecture.md)
- [Đặc tả Giao thức Xiaozhi v1 & MCP (`docs/protocol.md`)](docs/protocol.md)
- [Sơ đồ Chân & Đấu nối ESP32-S3 N16R8 (`docs/hardware_wiring.md`)](docs/hardware_wiring.md)
- [Hướng dẫn Build, Web Flasher & Kích hoạt OTA (`docs/flashing_guide.md`)](docs/flashing_guide.md)

---

## 1. Chạy nhanh trong 5 phút bằng Docker Compose (Khuyên dùng)

### Bước 1 — Tạo tệp cấu hình môi trường `.env`
```bash
cp .env.example .env
```
*(Bạn có thể điền sẵn `GEMINI_API_KEY=...` vào `.env` hoặc để trống và nhập trực tiếp trên giao diện Web sau khi đăng nhập.)*

### Bước 2 — Khởi chạy toàn bộ hệ thống (PostgreSQL 16 + Redis 7 + Backend + Frontend)
```bash
docker compose up --build
```
- **Giao diện Phụ huynh & Web Simulator:** http://localhost:5173
- **Backend API & Swagger Docs:** http://localhost:8000/docs
- **Tài khoản Admin mặc định (tự động seed idempotent từ `.env`):**
  - Email: `admin@edubot.local`
  - Mật khẩu: `Admin@EduBot2026!` *(hãy đổi trong `.env` trước khi triển khai production)*

---

## 2. Chạy Phát triển Local (Không cần Docker)

### Backend (Python 3.11)
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# Dùng PostgreSQL trong .env hoặc SQLite nhanh để test local:
$env:SYSTEM_CONFIG_PATH = (Resolve-Path ..\config\system.config.yaml)
$env:DATABASE_URL = "sqlite+aiosqlite:///./dev_edubot.db"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### Frontend (Node 20+)
```powershell
cd frontend
npm install
npm run dev
# Truy cập http://localhost:5173 (Vite tự proxy /api và /ws sang localhost:8000)
```

---

## 3. Trải nghiệm ngay bằng Web Voice Simulator (Không cần phần cứng ESP32)

1. Mở http://localhost:5173 → **Đăng ký** tài khoản phụ huynh mới (hoặc đăng nhập).
2. *(Nếu chưa đặt `GEMINI_API_KEY` trong `.env`)* Vào **Thiết bị & Nạp Robot → Tab Cấu hình Cloud AI**, nhập `GEMINI_API_KEY` rồi bấm **Lưu** (Edge-TTS miễn phí đã bật sẵn).
3. Vào **Hồ sơ Bé (`/children`)** → Tạo hồ sơ bé (ví dụ: *Bé Bống, 4 tuổi*, chế độ *Vì sao thế nhỉ?*).
4. Vào **Giả lập Robot (`/simulator`)** → Chọn *Bé Bống* → Bấm **"Tạo nhanh & Bật Robot Giả lập"**.
5. Mở thêm một tab trình duyệt khác vào **Theo dõi trực tiếp (`/monitor`)**:
   - Quay lại tab `/simulator`: bấm **Nhấn để Nói (PTT)** (hoặc gõ câu thoại nhanh) để nói chuyện, thử **Xoa đầu (TTP223)**, hoặc bấm **Ngắt lời (Abort)** khi robot đang nói.
   - Quan sát tab `/monitor`: thấy ngay trạng thái thực, **Live Transcript**, thử nhập **Lời nhắn từ Ba/Mẹ (Parent Broadcast)** phát thẳng sang loa Simulator và thử nút **Cho đi ngủ ngay (Instant Sleep)**!
   - Xem lại kết quả tại **Trung tâm An toàn (`/safety`)** và **Báo cáo Học tập (`/reports`)**.

---

## 4. Nạp Firmware cho ESP32-S3 N16R8 (2 Cách chuẩn Xiaozhi)

> **Lưu ý phần cứng N16R8:** Tuyệt đối không đấu ngoại vi vào `GPIO 35, 36, 37` (Octal SPI PSRAM 8MB). Xem bảng chân chuẩn 21 GPIO tại [`docs/hardware_wiring.md`](docs/hardware_wiring.md).

### Cách 1 — Web Flasher trực tiếp trên Chrome/Edge (Không cần cài ESP-IDF)
1. Cắm cáp USB-C vào mạch **ESP32-S3-DevKitC-1 N16R8**.
2. Vào **Thiết bị & Nạp Robot → Tab Web Flasher (`/devices/flasher`)**.
3. Chọn bản `edubot-esp32s3-n16r8-vX.Y.Z-merged.bin` từ Server (`storage/ota_bins`) hoặc file `.bin` trên máy tính, chọn Baudrate **`921600`** và địa chỉ **`0x0`**.
4. Bấm **"Nạp Firmware qua USB"**, chờ 100%, rồi kết nối Wi-Fi `EduBot-XXXX` (`http://192.168.4.1`) để nhập Wi-Fi gia đình và ghép nối **mã 6 chữ số**.

### Cách 2 — Build & Đóng gói bằng ESP-IDF v5.3+
```bash
cd firmware
idf.py set-target esp32s3
idf.py menuconfig          # Cấu hình màn hình ST7789/GC9A01, OTA Server URL, Wake Word
idf.py build

# Đóng gói 1 file merged-binary.bin (0x0) + file app.bin (OTA không dây) + SHA-256:
python scripts/build_merged_bin.py --build-dir build --version 1.0.0 --output-dir ../storage/ota_bins

# Hoặc nạp trực tiếp qua USB:
idf.py -p COM5 -b 921600 flash monitor
```
Chi tiết đầy đủ xem tại [`docs/flashing_guide.md`](docs/flashing_guide.md).

---

## 5. Kiểm thử Tự động (Verification Commands)

```powershell
# 1. Backend Unit, Security Isolation, Guardrails, WebSocket & Full E2E Tests
cd backend
$env:SYSTEM_CONFIG_PATH = "..\config\system.config.yaml"
.\.venv\Scripts\pytest.exe -v

# 2. Frontend Strict TypeScript & Production Build
cd frontend
npm run build

# 3. Docker Compose Config Validation
docker compose config --quiet

# 4. Firmware Merged Binary Script Dry-Run
backend\.venv\Scripts\python.exe firmware\scripts\build_merged_bin.py --dry-run --version 1.0.0
```
