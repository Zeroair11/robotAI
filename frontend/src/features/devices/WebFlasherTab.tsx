import { useCallback, useEffect, useRef, useState } from "react";
import { ESPLoader, Transport } from "esptool-js";
import { AlertTriangle, Cpu, Download, Info, RefreshCw, Terminal, Upload, Usb, Zap } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import { useConfigStore } from "@/shared/stores/useConfigStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { OTAReleaseItem } from "@/shared/types/api";

function uint8ArrayToBinaryString(bytes: Uint8Array): string {
  const chunkSize = 0x8000;
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += chunkSize) {
    parts.push(String.fromCharCode(...bytes.subarray(i, i + chunkSize)));
  }
  return parts.join("");
}

export function WebFlasherTab() {
  const hardwareCfg = useConfigStore((s) => s.config.hardware);
  const pushToast = useToastStore((s) => s.push);

  const webSerialSupported = typeof navigator !== "undefined" && "serial" in navigator;

  const [releases, setReleases] = useState<OTAReleaseItem[]>([]);
  const [loadingReleases, setLoadingReleases] = useState(true);
  const [sourceMode, setSourceMode] = useState<"server" | "local">("server");
  const [selectedReleaseId, setSelectedReleaseId] = useState("");
  const [localFile, setLocalFile] = useState<File | null>(null);
  const [baudrate, setBaudrate] = useState<number>(hardwareCfg.flasher_baudrates[0] || 921600);
  const [flashAddress, setFlashAddress] = useState<string>(hardwareCfg.merged_flash_offset || "0x0");

  const [flashing, setFlashing] = useState(false);
  const [progress, setProgress] = useState(0);
  const [monitoring, setMonitoring] = useState(false);
  const [logs, setLogs] = useState<string[]>([
    "[EduBot Web Flasher] Sẵn sàng nạp ESP32-S3 N16R8 (16MB Flash, 8MB Octal PSRAM).",
  ]);

  const monitorPortRef = useRef<SerialPort | null>(null);
  const monitorReaderRef = useRef<ReadableStreamDefaultReader<Uint8Array> | null>(null);

  const appendLog = (line: string) => {
    setLogs((prev) => [...prev.slice(-200), line]);
  };

  const applyReleaseSelection = useCallback((rel: OTAReleaseItem | undefined) => {
    if (!rel) return;
    setSelectedReleaseId(rel.id);
    setFlashAddress(rel.release_type === "merged" ? "0x0" : "0x20000");
  }, []);

  const loadReleases = useCallback(async () => {
    setLoadingReleases(true);
    try {
      const res = await apiClient.get<OTAReleaseItem[]>("/ota/releases");
      setReleases(res.data);
      const preferred = res.data.find((r) => r.release_type === "merged") || res.data[0];
      if (preferred) {
        applyReleaseSelection(preferred);
      } else {
        setSelectedReleaseId("");
      }
    } catch {
      // handled by apiClient
    } finally {
      setLoadingReleases(false);
    }
  }, [applyReleaseSelection]);

  const stopSerialMonitor = useCallback(async () => {
    setMonitoring(false);
    try {
      await monitorReaderRef.current?.cancel();
      monitorReaderRef.current?.releaseLock();
      monitorReaderRef.current = null;
      await monitorPortRef.current?.close();
      monitorPortRef.current = null;
    } catch {
      // ignore close errors
    }
  }, []);

  useEffect(() => {
    void loadReleases();
    return () => {
      void stopSerialMonitor();
    };
  }, [loadReleases, stopSerialMonitor]);

  const startSerialMonitor = async () => {
    if (!webSerialSupported || !navigator.serial) return;
    try {
      const port = await navigator.serial.requestPort();
      await port.open({ baudRate: 115200 });
      monitorPortRef.current = port;
      setMonitoring(true);
      appendLog("[Serial Monitor] Đã mở cổng ở 115200 bps...");

      const decoder = new TextDecoder();
      if (port.readable) {
        const reader = port.readable.getReader();
        monitorReaderRef.current = reader;
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          if (value) {
            const text = decoder.decode(value, { stream: true });
            text.split(/\r?\n/).forEach((l) => {
              if (l.trim()) appendLog(l);
            });
          }
        }
      }
    } catch (err) {
      appendLog(`[Serial Monitor] Dừng: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setMonitoring(false);
    }
  };

  const handleFlash = async () => {
    if (!webSerialSupported || !navigator.serial) {
      pushToast("error", "Trình duyệt hiện tại không hỗ trợ Web Serial API. Vui lòng dùng Chrome hoặc Edge.");
      return;
    }

    let binaryBytes: Uint8Array;
    if (sourceMode === "local") {
      if (!localFile) {
        pushToast("warning", "Vui lòng chọn tệp firmware .bin từ máy tính.");
        return;
      }
      binaryBytes = new Uint8Array(await localFile.arrayBuffer());
      appendLog(`[Firmware] Đã nạp file local: ${localFile.name} (${binaryBytes.length.toLocaleString()} bytes)`);
    } else {
      const rel = releases.find((r) => r.id === selectedReleaseId);
      if (!rel) {
        pushToast(
          "warning",
          "Chưa có bản firmware nào trên Server. Bạn có thể đăng nhập ADMIN để upload ở tab Quản lý OTA hoặc chọn nạp File Local (.bin)."
        );
        return;
      }
      appendLog(`[Firmware] Đang tải ${rel.filename} từ Server...`);
      const dlResp = await apiClient.get<ArrayBuffer>(`/ota/download/${encodeURIComponent(rel.filename)}`, {
        responseType: "arraybuffer",
        timeout: 120000,
      });
      binaryBytes = new Uint8Array(dlResp.data);
      appendLog(
        `[Firmware] Đã tải ${rel.filename} (${binaryBytes.length.toLocaleString()} bytes, SHA-256: ${rel.checksum_sha256.slice(0, 12)}...)`
      );
    }

    await stopSerialMonitor();
    setFlashing(true);
    setProgress(0);

    let transport: Transport | null = null;
    try {
      const port = await navigator.serial.requestPort();
      transport = new Transport(port, true);
      const loader = new ESPLoader({
        transport,
        baudrate,
        romBaudrate: 115200,
        terminal: {
          clean: () => setLogs([]),
          writeLine: (data: string) => appendLog(data),
          write: (data: string) => {
            if (data.trim()) appendLog(data.trim());
          },
        },
      });

      appendLog("[Web Flasher] Đang kết nối Bootloader ESP32-S3...");
      const chip = await loader.main();
      appendLog(`[Web Flasher] Phát hiện chip: ${chip}`);

      const parsedAddress = Number.parseInt(flashAddress, 16) || 0;
      const binaryString = uint8ArrayToBinaryString(binaryBytes);

      await loader.writeFlash({
        fileArray: [{ data: binaryString, address: parsedAddress }],
        flashSize: "keep",
        flashMode: "keep",
        flashFreq: "keep",
        eraseAll: false,
        compress: true,
        reportProgress: (_fileIndex: number, written: number, total: number) => {
          const pct = Math.min(100, Math.round((written / Math.max(1, total)) * 100));
          setProgress(pct);
        },
      });

      appendLog("[Web Flasher] Nạp hoàn tất 100%! Đang khởi động lại ESP32-S3...");
      await loader.after("hard_reset");
      pushToast(
        "success",
        "Nạp Firmware ESP32-S3 N16R8 thành công! Hãy mở Serial Monitor hoặc kết nối Wi-Fi EduBot-XXXX."
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      appendLog(`[LỖI NẠP] ${msg}`);
      pushToast("error", `Nạp firmware thất bại: ${msg}`);
    } finally {
      try {
        await transport?.disconnect();
      } catch {
        // ignore
      }
      setFlashing(false);
    }
  };

  return (
    <div className="space-y-5">
      {!webSerialSupported && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div>
            <p className="font-bold">Trình duyệt của bạn chưa hỗ trợ Web Serial API</p>
            <p className="mt-0.5 text-xs">
              Để nạp firmware ESP32-S3 trực tiếp qua cáp USB mà không cần cài ESP-IDF, vui lòng mở trang này bằng{" "}
              <strong>Google Chrome</strong> hoặc <strong>Microsoft Edge</strong> (Desktop) qua HTTPS hoặc{" "}
              <code>localhost</code>.
            </p>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Flash Settings */}
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-slate-900">
              <Usb className="h-5 w-5 text-indigo-600" />
              Nạp Firmware ESP32-S3 N16R8 qua USB (esptool-js)
            </div>
            <button
              type="button"
              onClick={() => void loadReleases()}
              disabled={loadingReleases}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              title="Quét lại thư mục storage/ota_bins trên Server"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingReleases ? "animate-spin" : ""}`} />
              Làm mới
            </button>
          </div>

          <div className="flex gap-2 rounded-xl bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => setSourceMode("server")}
              className={`flex-1 rounded-lg py-2 text-xs font-semibold ${
                sourceMode === "server" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"
              }`}
            >
              <Download className="mr-1 inline h-3.5 w-3.5" />
              Chọn bản từ Server ({releases.length})
            </button>
            <button
              type="button"
              onClick={() => setSourceMode("local")}
              className={`flex-1 rounded-lg py-2 text-xs font-semibold ${
                sourceMode === "local" ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"
              }`}
            >
              <Upload className="mr-1 inline h-3.5 w-3.5" />
              Nạp file Local (.bin)
            </button>
          </div>

          {sourceMode === "server" ? (
            <div className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">
                  Bản phát hành trên Server (storage/ota_bins)
                </label>
                <select
                  value={selectedReleaseId}
                  onChange={(e) => {
                    const found = releases.find((r) => r.id === e.target.value);
                    applyReleaseSelection(found);
                  }}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                >
                  {releases.length === 0 ? (
                    <option value="">(Chưa có firmware .bin nào trên Server)</option>
                  ) : (
                    releases.map((r) => (
                      <option key={r.id} value={r.id}>
                        v{r.version} [{r.release_type}] — {r.filename} ({(r.file_size_bytes / 1024 / 1024).toFixed(2)} MB)
                      </option>
                    ))
                  )}
                </select>
              </div>

              {!loadingReleases && releases.length === 0 && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3.5 text-xs text-indigo-950">
                  <div className="mb-1 flex items-center gap-1.5 font-bold">
                    <Info className="h-4 w-4 text-indigo-600" />
                    Chưa có file firmware .bin nào trong danh sách Server
                  </div>
                  <ol className="ml-4 list-decimal space-y-1 text-indigo-900">
                    <li>
                      Đăng nhập bằng tài khoản <strong>ADMIN</strong> (<code>admin@edubot.local</code>) → mở tab{" "}
                      <strong>Quản lý OTA (ADMIN)</strong> để upload file <code>*-merged.bin</code> (hoặc copy trực tiếp
                      vào thư mục <code>storage/ota_bins/</code> rồi bấm <strong>Làm mới</strong>).
                    </li>
                    <li>
                      Hoặc chọn ngay tệp <code>.bin</code> có sẵn trên máy tính của bạn bằng nút dưới đây:
                    </li>
                  </ol>
                  <button
                    type="button"
                    onClick={() => setSourceMode("local")}
                    className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    Chuyển sang Nạp file Local (.bin)
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">
                Chọn file merged-binary (.bin nạp ở 0x0)
              </label>
              <input
                type="file"
                accept=".bin"
                onChange={(e) => {
                  const file = e.target.files?.[0] ?? null;
                  setLocalFile(file);
                  if (file && file.name.toLowerCase().includes("app") && !file.name.toLowerCase().includes("merged")) {
                    setFlashAddress("0x20000");
                  } else {
                    setFlashAddress("0x0");
                  }
                }}
                className="w-full rounded-xl border border-slate-300 p-2 text-sm"
              />
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">Baudrate</label>
              <select
                value={baudrate}
                onChange={(e) => setBaudrate(Number(e.target.value))}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {hardwareCfg.flasher_baudrates.map((b) => (
                  <option key={b} value={b}>
                    {b} bps
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-600">
                Địa chỉ nạp (0x0 = merged, 0x20000 = app)
              </label>
              <input
                type="text"
                value={flashAddress}
                onChange={(e) => setFlashAddress(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
          </div>

          {flashing && (
            <div>
              <div className="mb-1 flex justify-between text-xs font-semibold text-indigo-700">
                <span>Đang ghi Flash ESP32-S3...</span>
                <span>{progress}%</span>
              </div>
              <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100">
                <div className="h-full bg-indigo-600 transition-all" style={{ width: `${progress}%` }} />
              </div>
            </div>
          )}

          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              disabled={flashing || !webSerialSupported}
              onClick={() => void handleFlash()}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Zap className="h-4 w-4" />
              {flashing ? `Đang nạp (${progress}%)...` : "Nạp Firmware qua USB"}
            </button>

            <button
              type="button"
              disabled={flashing || !webSerialSupported}
              onClick={() => (monitoring ? void stopSerialMonitor() : void startSerialMonitor())}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-4 py-2.5 text-sm font-semibold ${
                monitoring
                  ? "border-rose-300 bg-rose-50 text-rose-700"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Terminal className="h-4 w-4" />
              {monitoring ? "Dừng Monitor" : "Serial Monitor"}
            </button>
          </div>

          <div className="rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
            <Cpu className="mr-1 inline h-3.5 w-3.5 text-indigo-600" />
            <strong>Mẹo vào Bootloader ESP32-S3:</strong> Nếu mạch không tự nhận, giữ nút <code>BOOT (GPIO 0)</code>,
            bấm nhả nút <code>RST</code>, rồi thả <code>BOOT</code>.
          </div>
        </div>

        {/* Serial Monitor Console */}
        <div className="flex flex-col rounded-2xl border border-slate-800 bg-slate-950 p-4 text-slate-100 shadow-sm">
          <div className="mb-2 flex items-center justify-between border-b border-slate-800 pb-2 text-xs">
            <span className="flex items-center gap-1.5 font-mono font-semibold text-emerald-400">
              <Terminal className="h-4 w-4" />
              ESP32-S3 Serial Output
            </span>
            <button
              type="button"
              onClick={() => setLogs([])}
              className="rounded bg-slate-800 px-2 py-0.5 text-slate-300 hover:bg-slate-700"
            >
              Xóa log
            </button>
          </div>
          <pre className="h-80 flex-1 overflow-y-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-slate-200">
            {logs.join("\n")}
          </pre>
        </div>
      </div>
    </div>
  );
}
