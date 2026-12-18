# EduBot AI — Hướng dẫn Build, Nạp Firmware (Web Flasher & ESP-IDF) và Kích hoạt Robot

Tài liệu này hướng dẫn đầy đủ quy trình từ biên dịch mã nguồn firmware ESP-IDF v5.3+, đóng gói file `.bin` gộp duy nhất (chuẩn Xiaozhi), nạp trực tiếp qua trình duyệt (**Web Flasher**), ghép nối **mã 6 chữ số** cho đến cập nhật **OTA không dây**.

---

## 1. Cách 1 — Nạp Nhanh qua Trình duyệt bằng Web Flasher (Khuyên dùng cho Phụ huynh)

Không cần cài đặt ESP-IDF, Python hay công cụ dòng lệnh. Chỉ cần **Chrome** hoặc **Microsoft Edge** (hỗ trợ **Web Serial API**) và cáp USB-C truyền dữ liệu.

### Các bước thực hiện
1. Cắm cáp USB-C vào cổng **UART** hoặc **USB (Native)** trên bo mạch **ESP32-S3 N16R8**.
   - Nếu máy tính Windows chưa nhận cổng COM, cài driver **CP210x** hoặc **CH343** (với cổng UART); cổng USB Native (GPIO 19/20) tự nhận trên Windows 10/11 không cần driver.
2. Đăng nhập vào cổng quản trị EduBot AI → mở mục **Thiết bị → Tab Web Flasher (`/devices/flasher`)**.
3. Chọn nguồn Firmware:
   - **Từ Server (Khuyên dùng):** Chọn phiên bản `edubot-esp32s3-n16r8-vX.Y.Z-merged.bin` đã lưu trong volume `storage/ota_bins`.
   - **Hoặc File Local:** Tải lên tệp `*-merged.bin` đã biên dịch từ máy tính.
4. Chọn Baudrate nạp: **`921600`** (nếu cáp dài hoặc chập chờn, hạ xuống **`460800`**).
5. Bấm **"Kết nối USB & Nạp Firmware"** → Chọn cổng Serial của ESP32-S3 trong hộp thoại trình duyệt.
   - *(Lưu ý: Nếu dùng cổng USB Native và board không tự vào Bootloader, hãy giữ nút **BOOT (GPIO 0)**, bấm nhả nút **RESET (EN)** rồi thả nút BOOT.)*
6. Chờ thanh tiến trình đạt **100%** (tự động ghi từ địa chỉ **`0x0`** với file merged binary), nhấn **RESET** trên mạch và theo dõi log trực tiếp trên **Serial Monitor** tích hợp ngay trên trang Web Flasher.

---

## 2. Cách 2 — Build & Nạp từ Mã nguồn (ESP-IDF v5.3+ cho Kỹ sư)

### 2.1. Yêu cầu môi trường
- **ESP-IDF v5.3 trở lên** (khuyến nghị v5.3.2 hoặc v5.4).
- Python 3.10+ có sẵn `esptool` (đi kèm môi trường ESP-IDF).

### 2.2. Cấu hình & Biên dịch
Mở **ESP-IDF PowerShell / Terminal** tại thư mục `firmware/`:

```bash
cd firmware

# 1. Chọn đúng chip mục tiêu ESP32-S3 (tự động nạp sdkconfig.defaults cho N16R8)
idf.py set-target esp32s3

# 2. Mở menu cấu hình trực quan (chuẩn menu Xiaozhi)
idf.py menuconfig
```

Trong menu **`EduBot AI Configuration`** (`Kconfig.projbuild`), bạn có thể tùy chỉnh:
- **Display Controller:** `ST7789 (240x240 / 240x320)` hoặc `GC9A01 (240x240 Round)`.
- **Default OTA / Backend Server URL:** ví dụ `http://192.168.1.100:8000` (có thể đổi sau qua Captive Portal).
- **Wake Word Engine:** Bật/tắt ESP-SR WakeNet + AFE AEC/NS.
- **Default Language:** Tiếng Việt (`vi`) hoặc Tiếng Anh (`en`).
- **Max Speaker Volume (%):** Mặc định & trần an toàn `75`.

Sau đó biên dịch và nạp trực tiếp qua USB:

```bash
# 3. Biên dịch toàn bộ project (App + Bootloader + Partition Table 16MB Dual OTA)
idf.py build

# 4. Nạp và mở Serial Monitor (thay COMx bằng cổng thực tế, vd COM5 hoặc /dev/ttyACM0)
idf.py -p COM5 -b 921600 flash monitor
```

---

## 3. Đóng gói 1 File `merged-binary.bin` duy nhất (Dùng cho Web Flasher & Phân phối)

Sau khi `idf.py build` thành công, chạy script tự động gộp `bootloader.bin`, `partition-table.bin`, `ota_data_initial.bin` và `edubot_firmware.bin` thành một tệp duy nhất nạp tại địa chỉ `0x0`:

```bash
python firmware/scripts/build_merged_bin.py \
  --build-dir firmware/build \
  --version 1.0.0 \
  --output-dir storage/ota_bins
```

Kết quả tạo ra:
- **`storage/ota_bins/edubot-esp32s3-n16r8-v1.0.0-merged.bin`**: Dùng nạp USB bằng **Web Flasher** hoặc `esptool.py` ở địa chỉ **`0x0`**.
- **`storage/ota_bins/edubot-esp32s3-n16r8-v1.0.0-app.bin`**: File ứng dụng thuần dùng cho cập nhật **OTA không dây** (Dual OTA `ota_0`/`ota_1`).
- In kèm mã **`SHA-256 checksum`** và kích thước byte để Admin upload trong tab **Quản lý OTA (`/devices`)**.

Nạp nhanh bằng dòng lệnh với file merged (tùy chọn):
```bash
esptool.py --chip esp32s3 --port COM5 --baud 921600 write_flash 0x0 \
  storage/ota_bins/edubot-esp32s3-n16r8-v1.0.0-merged.bin
```

---

## 4. Bố cục Phân vùng 16MB Dual OTA (`firmware/partitions.csv`)

| Tên phân vùng | Type | SubType | Offset | Kích thước | Mục đích |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `nvs` | data | nvs | `0x9000` | `24 KB` | Lưu Wi-Fi, Server URL, Device Token, âm lượng |
| `otadata` | data | ota | `0xf000` | `8 KB` | Theo dõi phân vùng OTA đang chạy & rollback |
| `phy_init` | data | phy | `0x11000` | `4 KB` | Dữ liệu hiệu chuẩn RF Wi-Fi |
| `ota_0` | app | ota_0 | `0x20000` | `6 MB` | Firmware chính khe A (đủ lớn cho ESP-SR + LVGL + Opus) |
| `ota_1` | app | ota_1 | `0x620000` | `6 MB` | Firmware chính khe B cho cập nhật không dây an toàn |
| `model` | data | spiffs | `0xC20000` | `2 MB` | Mô hình WakeNet / âm thanh Chime SFX |
| `storage` | data | spiffs | `0xE20000` | `~1.8 MB` | Tài nguyên biểu cảm, font tiếng Việt LVGL |

---

## 5. Quy trình Kích hoạt Robot lần đầu (Chuẩn Xiaozhi)

### Bước 1 — Cấu hình Wi-Fi (Captive Portal)
1. Bật nguồn Robot lần đầu. Màn hình hiển thị trạng thái **Cấu hình Wi-Fi** và tên điểm phát **`EduBot-XXXX`**.
2. Dùng điện thoại kết nối vào Wi-Fi **`EduBot-XXXX`** (mạng mở, không mật khẩu).
3. Trang cấu hình tự động mở ra (hoặc truy cập `http://192.168.4.1`).
4. Chọn mạng Wi-Fi gia đình, nhập mật khẩu và kiểm tra địa chỉ **Server URL** (ví dụ `http://192.168.1.100:8000`), sau đó bấm **Lưu & Khởi động lại**.

> **Mẹo Reset Wi-Fi:** Giữ nút **PTT (`GPIO 0`)** trong **5 giây** khi bật nguồn để xóa cấu hình Wi-Fi cũ và mở lại Captive Portal.

### Bước 2 — Ghép nối Mã 6 Chữ số (Activation)
1. Khi có Wi-Fi, Robot tự động gọi `POST /api/v1/ota/check` và hiển thị **mã xác thực 6 chữ số** cỡ lớn trên màn hình TFT (ví dụ: `482 915`).
2. Phụ huynh đăng nhập ứng dụng Web EduBot AI → **Thiết bị → Robot của tôi → Thêm / Kích hoạt Robot**.
3. Nhập mã **6 chữ số**, đặt tên cho Robot (ví dụ *"Bạn Gấu Bông"*) và gán vào **Hồ sơ bé** (2–7 tuổi).
4. Trong vòng 5 giây, Robot nhận được token kích hoạt, phát tiếng *"tinh"* vui tai, hiển thị khuôn mặt cười và sẵn sàng trò chuyện!

### Bước 3 — Cập nhật Firmware OTA Không dây
1. Tài khoản `ADMIN` vào **Thiết bị → Quản lý OTA**, upload file `*-app.bin` mới cùng số phiên bản (`1.1.0`) và ghi chú phát hành; hệ thống tự lưu vào volume `storage/ota_bins` và tính `SHA-256`.
2. Ở lần khởi động tiếp theo của Robot, `POST /api/v1/ota/check` phát hiện bản mới → Robot tự tải xuống phân vùng dự phòng, hiển thị phần trăm `OTA 0% → 100%`, xác minh `SHA-256` khớp tuyệt đối rồi tự khởi động lại. Nếu bản mới lỗi boot, **ESP-IDF Rollback** tự động quay về phiên bản ổn định trước đó.
