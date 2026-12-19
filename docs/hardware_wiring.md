# EduBot AI — Hướng dẫn Đấu nối Phần cứng (ESP32-S3 N16R8)

Tài liệu này định nghĩa sơ đồ chân chuẩn (Pinout) và các nguyên tắc thiết kế điện tử an toàn cho bo mạch **ESP32-S3-WROOM-1-N16R8** (16MB Quad/Octal Flash, **8MB Octal SPI PSRAM**). Mọi định nghĩa trong tài liệu này khớp 100% với tệp cấu hình trung tâm duy nhất [`firmware/main/config/firmware_config.h`](../firmware/main/config/firmware_config.h) (và được kiểm chứng tự động qua `python firmware/scripts/sync_config.py --check`).

---

## 1. Quy tắc Phần cứng BẮT BUỘC với ESP32-S3 N16R8

> **CẢNH BÁO QUAN TRỌNG:** Vi phạm bất kỳ chân cấm nào dưới đây sẽ gây lỗi treo máy, `PSRAM ID read error`, bootloop hoặc mất cổng nạp USB!

| Nhóm chân CẤM | Lý do kỹ thuật |
| :--- | :--- |
| **`GPIO 35, 36, 37`** | **Dành riêng cho Octal SPI PSRAM 8MB (R8).** Tuyệt đối không đấu ngoại vi vào 3 chân này. |
| **`GPIO 26 – 32`** | Kết nối nội bộ với bộ nhớ SPI Flash 16MB (N16). |
| **`GPIO 19, 20`** | Đường truyền USB Native (`USB_D-`, `USB_D+`) — giữ nguyên để nạp firmware Web Flasher và debug JTAG/CDC. |
| **`GPIO 43, 44`** | `UART0` (`TXD0`, `RXD0`) — dùng cho Serial Monitor & chip nạp USB-UART. |
| **`GPIO 45, 46`** | Strapping pins quyết định điện áp Flash (`VDD_SPI`) và chế độ boot ROM. |

---

## 2. Bảng Đấu nối Chân (Master Pinout Table)

| Linh kiện | Giao tiếp | Chân linh kiện | GPIO ESP32-S3 N16R8 | Nguồn / Ghi chú kỹ thuật |
| :--- | :--- | :--- | :---: | :--- |
| **Mic INMP441** | `I2S_NUM_0` (RX) | `SCK` (BCLK) | **`GPIO 4`** | `VDD: 3.3V`, `GND: GND` |
| | | `WS` (LRCLK) | **`GPIO 5`** | |
| | | `SD` (DOUT) | **`GPIO 6`** | Chân `L/R` của INMP441 **nối GND** (Kênh trái / Mono) |
| **Loa + Amp MAX98357A** | `I2S_NUM_1` (TX) | `BCLK` | **`GPIO 15`** | **`VIN: 5V`** (tuyệt đối lấy từ đường 5V, tránh sụt áp 3.3V) |
| | | `LRC` (WS) | **`GPIO 16`** | Loa **4Ω 3W** đấu vào `+/-` đầu ra của MAX98357A |
| | | `DIN` | **`GPIO 7`** | |
| | GPIO (Output) | `SD` (Shutdown / Enable) | **`GPIO 17`** | Mức CAO bật Amp, mức THẤP tắt Amp khi ngủ & chống nổ loa lúc boot |
| **Màn hình TFT** *(ST7789 240×240/240×320 hoặc GC9A01 240×240 tròn)* | `SPI2_HOST` | `SCLK` (SCL) | **`GPIO 12`** | `VCC: 3.3V`, `GND: GND` |
| | | `MOSI` (SDA) | **`GPIO 11`** | |
| | | `CS` | **`GPIO 10`** | |
| | GPIO / LEDC PWM | `DC` (RS) | **`GPIO 9`** | Chọn Data/Command |
| | | `RST` (RES) | **`GPIO 14`** | Reset phần cứng |
| | | `BLK` (BL) | **`GPIO 13`** | Điều khiển PWM 5kHz giảm sáng ban đêm / tắt khi ngủ |
| **Nút nhấn & Cảm biến Chạm** | GPIO (Internal Pull-up) | `PTT / Wake Button` | **`GPIO 0`** | Active Low (nhấn giữ nói / nhấn ngắn ngắt lời; giữ 5s lúc boot để reset Wi-Fi) |
| | GPIO (Internal Pull-up) | `Vol+` | **`GPIO 18`** | Tùy chọn — tăng âm lượng (giới hạn cứng `<= 75%`, digital pull-up) |
| | GPIO (Internal Pull-up) | `Vol-` | **`GPIO 2`** | Tùy chọn — giảm âm lượng |
| | GPIO (Input) | `Touch TTP223` | **`GPIO 8`** | Active High — đặt dưới đỉnh đầu robot để bé xoa đầu |
| **LED RGB WS2812** | RMT Peripheral | `DATA IN` | **`GPIO 48`** | Tương thích sẵn LED RGB onboard của DevKitC-1 N16R8 hoặc nối LED ngoài |
| **Mở rộng I2C & Pin** | `I2C_NUM_0` | `SDA` / `SCL` | **`GPIO 41`** / **`GPIO 42`** | Mở rộng cảm biến ánh sáng / NFC PN532 / IMU |
| | `ADC1_CHANNEL_0` | `BAT_ADC` | **`GPIO 1`** | **ADC1 (không xung đột Wi-Fi!)** — điểm giữa cầu chia áp `100kΩ + 100kΩ` từ `VBAT` |

---

## 3. Sơ đồ Khối Đấu nối

```mermaid
flowchart LR
    subgraph MCU["ESP32-S3-WROOM-1-N16R8"]
        I2S0["I2S0 RX\nGPIO 4, 5, 6"]
        I2S1["I2S1 TX + SD\nGPIO 15, 16, 7, 17"]
        SPI2["SPI2 + Ctrl\nGPIO 12,11,10,9,14,13"]
        IO["Buttons / Touch\nGPIO 0, 18, 2, 8"]
        RMT["RMT\nGPIO 48"]
        EXT["I2C & ADC1\nGPIO 41, 42, 1"]
    end

    MIC["INMP441 Mic\n(3.3V, L/R->GND)"] --> I2S0
    I2S1 --> AMP["MAX98357A Amp\n(VIN 5V)"] --> SPK["Loa 4Ω 3W"]
    SPI2 --> TFT["TFT ST7789 / GC9A01\n(3.3V, BLK PWM)"]
    BTNS["PTT / Vol+ / Vol-\n+ TTP223 Touch"] --> IO
    RMT --> LED["WS2812 RGB LED"]
    BAT["Pin Li-Ion 3.7V\nCầu chia áp 100k/100k"] --> EXT
```

---

## 4. Thiết kế Nguồn & Chống Nhiễu Âm thanh (Rất quan trọng)

1. **Tách nguồn 5V cho MAX98357A:**
   - Khi loa 4Ω 3W phát lớn, dòng đỉnh có thể đạt `600–800 mA`. Nếu lấy nguồn 3.3V từ LDO trên mạch ESP32 sẽ gây sụt áp (`Brownout Detector was triggered`).
   - Bắt buộc cấp `VIN` của MAX98357A từ nguồn **5V** (USB-C hoặc mạch sạc/tăng áp pin 5V >= 2A) và mắc thêm tụ lọc `220µF–470µF` song song gần chân `VIN–GND` của MAX98357A.
2. **Cách ly Cơ học giữa Mic và Loa (Hỗ trợ AEC):**
   - Đặt Mic **INMP441** cách xa loa (ví dụ: mic ở trán/đỉnh vỏ robot, loa hướng ra mặt sau hoặc đáy có buồng cộng hưởng kín) và lót gioăng cao su mỏng quanh mic để tránh rung vỏ làm bão hòa bộ khử vọng **ESP-SR AFE AEC**.
3. **Đo mức Pin an toàn bằng ADC1 (`GPIO 1` — không xung đột Wi-Fi):**
   - Pin Li-Ion 1S (3.0V – 4.2V) đi qua cầu chia áp 2 điện trở bằng nhau `R1 = 100kΩ`, `R2 = 100kΩ` (+ tụ lọc `100nF` nối GND tại `GPIO 1`) để đưa dải điện áp về `1.5V – 2.1V`, đọc qua **`ADC1_CHANNEL_0`** (`ADC_ATTEN_DB_12`) chính xác 100% ngay cả khi Wi-Fi đang truyền phát mạnh.
4. **An toàn cho Trẻ nhỏ (2–7 tuổi):**
   - Vỏ in 3D bo tròn góc, dùng nhựa PLA/PETG không cạnh sắc, ốc vít chìm, pin Li-Ion bắt buộc có mạch bảo vệ **BMS (DW01A + 8205A)** chống quá dòng/quá nhiệt.
   - Giới hạn âm lượng phần mềm **<= 75%** cả trên Backend lẫn Firmware để bảo vệ thính giác trẻ em.

---

## 5. Danh sách Linh kiện Đề xuất (BOM)

| STT | Linh kiện | Thông số khuyến nghị | SL |
| :---: | :--- | :--- | :---: |
| 1 | Bo mạch trung tâm | ESP32-S3-DevKitC-1 **N16R8** (16MB Flash, 8MB Octal PSRAM, Dual USB-C) | 1 |
| 2 | Microphone kỹ thuật số | Module **INMP441** MEMS I2S | 1 |
| 3 | Mạch khuếch đại âm thanh | Module **MAX98357A** I2S Class-D 3W | 1 |
| 4 | Loa | Loa toàn dải **4Ω 3W** (đường kính 40mm hoặc buồng cộng hưởng 20×30mm) | 1 |
| 5 | Màn hình hiển thị | TFT **ST7789** (1.54"/2.0" IPS 240×240) hoặc **GC9A01** (1.28" tròn 240×240) | 1 |
| 6 | Cảm biến chạm | Module chạm điện dung **TTP223** | 1 |
| 7 | Nút nhấn | Nút nhấn mềm 6×6mm (tận dụng nút BOOT GPIO 0 hoặc đấu nút ngoài) | 1–3 |
| 8 | Pin & Mạch sạc (tùy chọn) | Pin Li-Ion 18650 / LiPo 3.7V 2500mAh có BMS + mạch sạc/boost 5V 2A | 1 |
| 9 | Linh kiện phụ | Điện trở 100kΩ (×2), tụ 470µF 10V, tụ 100nF, dây nối mềm 26AWG | 1 bộ |
