import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Cloud, Cpu, CreditCard, Download, KeyRound, Plus, Trash2, Upload, Usb } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import { RoleGuard } from "@/middleware/guards";
import { NfcCardsTab } from "@/features/devices/NfcCardsTab";
import { WebFlasherTab } from "@/features/devices/WebFlasherTab";
import { useAuthStore } from "@/shared/stores/useAuthStore";
import { useConfigStore } from "@/shared/stores/useConfigStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { ChildProfile, DeviceItem, OTAReleaseItem, ProviderConfig } from "@/shared/types/api";

type DeviceTab = "my_robots" | "flasher" | "cloud_ai" | "nfc_cards" | "ota_admin";

export function DevicesPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const publicCfg = useConfigStore((s) => s.config);
  const pushToast = useToastStore((s) => s.push);

  const initialTab: DeviceTab = location.pathname.endsWith("/flasher") ? "flasher" : "my_robots";
  const [activeTab, setActiveTab] = useState<DeviceTab>(initialTab);

  // Tab 1: My Robots
  const [devices, setDevices] = useState<DeviceItem[]>([]);
  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [pairCode, setPairCode] = useState("");
  const [pairName, setPairName] = useState("EduBot của bé");
  const [pairChildId, setPairChildId] = useState("");

  // Tab 3: Cloud AI Provider Config
  const [provCfg, setProvCfg] = useState<ProviderConfig | null>(null);
  const [geminiKey, setGeminiKey] = useState("");
  const [deepgramKey, setDeepgramKey] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [elevenKey, setElevenKey] = useState("");

  // Tab 4: OTA Releases (ADMIN)
  const [releases, setReleases] = useState<OTAReleaseItem[]>([]);
  const [otaVersion, setOtaVersion] = useState("1.0.0");
  const [otaBoard, setOtaBoard] = useState("esp32s3-n16r8");
  const [otaType, setOtaType] = useState<"app" | "merged">("app");
  const [otaNotes, setOtaNotes] = useState("");
  const [otaFile, setOtaFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    if (location.pathname.endsWith("/flasher")) setActiveTab("flasher");
  }, [location.pathname]);

  const loadAll = async () => {
    const [devRes, chRes, provRes, otaRes] = await Promise.all([
      apiClient.get<DeviceItem[]>("/devices"),
      apiClient.get<ChildProfile[]>("/children"),
      apiClient.get<ProviderConfig>("/providers/config"),
      apiClient.get<OTAReleaseItem[]>("/ota/releases"),
    ]);
    setDevices(devRes.data);
    setChildren(chRes.data);
    if (!pairChildId && chRes.data[0]) setPairChildId(chRes.data[0].id);
    setProvCfg(provRes.data);
    setReleases(otaRes.data);
  };

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const switchTab = (tab: DeviceTab) => {
    setActiveTab(tab);
    if (tab === "flasher") navigate("/devices/flasher", { replace: true });
    else if (location.pathname !== "/devices") navigate("/devices", { replace: true });
  };

  const handleActivate = async (e: FormEvent) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(pairCode.trim())) {
      pushToast("warning", "Mã kích hoạt phải gồm đúng 6 chữ số hiển thị trên màn hình Robot.");
      return;
    }
    await apiClient.post("/devices/activate", {
      activation_code: pairCode.trim(),
      name: pairName.trim() || "EduBot",
      child_id: pairChildId || null,
    });
    pushToast("success", "Kích hoạt & ghép nối Robot thành công!");
    setPairCode("");
    await loadAll();
  };

  const handleAssignChild = async (deviceId: string, childId: string) => {
    await apiClient.patch(`/devices/${deviceId}`, { child_id: childId || null });
    pushToast("success", "Đã cập nhật hồ sơ bé cho Robot.");
    await loadAll();
  };

  const handleDeleteDevice = async (dev: DeviceItem) => {
    if (!window.confirm(`Xóa thiết bị "${dev.name}"?`)) return;
    await apiClient.delete(`/devices/${dev.id}`);
    pushToast("info", "Đã xóa thiết bị.");
    await loadAll();
  };

  const handleSaveProvider = async (e: FormEvent) => {
    e.preventDefault();
    if (!provCfg) return;
    const payload: Record<string, string> = {
      asr_provider: provCfg.asr_provider,
      llm_provider: provCfg.llm_provider,
      llm_model: provCfg.llm_model,
      tts_provider: provCfg.tts_provider,
      tts_voice: provCfg.tts_voice,
      speech_rate: provCfg.speech_rate,
    };
    if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
    if (deepgramKey.trim()) payload.deepgram_api_key = deepgramKey.trim();
    if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
    if (elevenKey.trim()) payload.elevenlabs_api_key = elevenKey.trim();

    const res = await apiClient.put<ProviderConfig>("/providers/config", payload);
    setProvCfg(res.data);
    setGeminiKey("");
    setDeepgramKey("");
    setOpenaiKey("");
    setElevenKey("");
    pushToast("success", "Đã mã hóa Fernet & lưu cấu hình Cloud AI!");
  };

  const handleUploadOta = async (e: FormEvent) => {
    e.preventDefault();
    if (!otaFile) {
      pushToast("warning", "Vui lòng chọn file .bin để upload.");
      return;
    }
    setUploading(true);
    try {
      const form = new FormData();
      form.append("version", otaVersion.trim());
      form.append("board_profile", otaBoard.trim());
      form.append("chip_model", "esp32s3");
      form.append("release_type", otaType);
      form.append("release_notes", otaNotes.trim());
      form.append("file", otaFile);

      await apiClient.post("/ota/releases", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      pushToast("success", `Đã tải lên firmware v${otaVersion} vào storage/ota_bins!`);
      setOtaFile(null);
      setOtaNotes("");
      await loadAll();
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteOta = async (id: string) => {
    if (!window.confirm("Xóa bản phát hành OTA này?")) return;
    await apiClient.delete(`/ota/releases/${id}`);
    pushToast("info", "Đã xóa bản phát hành OTA.");
    await loadAll();
  };

  const selectedLlmMeta = publicCfg.ai_defaults.supported_providers.llm.find(
    (x) => x.id === provCfg?.llm_provider
  );
  const selectedTtsMeta = publicCfg.ai_defaults.supported_providers.tts.find(
    (x) => x.id === provCfg?.tts_provider
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Thiết bị Robot, Cloud AI & Nạp Firmware</h1>
        <p className="text-sm text-slate-500">
          Ghép nối mã 6 số chuẩn Xiaozhi, nạp USB trực tiếp qua Web Flasher, cấu hình Cloud AI và quản lý OTA.
        </p>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        <button
          type="button"
          onClick={() => switchTab("my_robots")}
          className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${
            activeTab === "my_robots" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-100"
          }`}
        >
          <Cpu className="h-4 w-4" />
          Robot của tôi ({devices.length})
        </button>
        <button
          type="button"
          onClick={() => switchTab("flasher")}
          className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${
            activeTab === "flasher" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-100"
          }`}
        >
          <Usb className="h-4 w-4" />
          Web Flasher (USB)
        </button>
        <button
          type="button"
          onClick={() => switchTab("cloud_ai")}
          className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${
            activeTab === "cloud_ai" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-100"
          }`}
        >
          <Cloud className="h-4 w-4" />
          Cấu hình Cloud AI
        </button>
        <button
          type="button"
          onClick={() => switchTab("nfc_cards")}
          className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${
            activeTab === "nfc_cards" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-100"
          }`}
        >
          <CreditCard className="h-4 w-4" />
          Thẻ học NFC
        </button>
        {user?.role === "ADMIN" && (
          <button
            type="button"
            onClick={() => switchTab("ota_admin")}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold ${
              activeTab === "ota_admin" ? "bg-indigo-600 text-white" : "bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            <Upload className="h-4 w-4" />
            Quản lý OTA (ADMIN)
          </button>
        )}
      </div>

      {/* TAB 1: MY ROBOTS */}
      {activeTab === "my_robots" && (
        <div className="grid gap-6 lg:grid-cols-3">
          <form onSubmit={handleActivate} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="font-bold text-slate-900">Ghép nối Robot bằng Mã 6 chữ số</h2>
            <p className="text-xs text-slate-500">
              Bật nguồn ESP32-S3 N16R8 đã kết nối Wi-Fi và nhập dãy 6 số hiển thị trên màn hình TFT.
            </p>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Mã kích hoạt 6 chữ số</label>
              <input
                type="text"
                maxLength={6}
                value={pairCode}
                onChange={(e) => setPairCode(e.target.value.replace(/\D/g, ""))}
                placeholder="482915"
                className="w-full rounded-xl border border-slate-300 px-4 py-2.5 text-center font-mono text-xl tracking-widest"
                required
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Tên Robot</label>
              <input
                type="text"
                value={pairName}
                onChange={(e) => setPairName(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Gán hồ sơ bé</label>
              <select
                value={pairChildId}
                onChange={(e) => setPairChildId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm"
              >
                <option value="">-- Chọn sau --</option>
                {children.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.age} tuổi)
                  </option>
                ))}
              </select>
            </div>

            <button
              type="submit"
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-4 w-4" />
              Kích hoạt Robot
            </button>
          </form>

          <div className="space-y-3 lg:col-span-2">
            {devices.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
                Chưa có robot nào. Bạn có thể ghép nối ESP32-S3 bên trái hoặc tạo nhanh Robot Giả lập tại trang{" "}
                <strong>Giả lập Robot</strong>.
              </div>
            ) : (
              devices.map((dev) => (
                <div key={dev.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-bold text-slate-900">{dev.name}</h3>
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                          {dev.mac_address}
                        </span>
                        {dev.is_simulator && (
                          <span className="rounded-md bg-violet-100 px-2 py-0.5 text-[11px] font-semibold text-violet-700">
                            Web Simulator
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        Chip: {dev.chip_model} • FW v{dev.firmware_version} • Pin: {dev.battery_percent}% • Âm lượng:{" "}
                        {dev.volume_percent}% • Trạng thái: <strong>{dev.status}</strong>
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <select
                        value={dev.child_id || ""}
                        onChange={(e) => void handleAssignChild(dev.id, e.target.value)}
                        className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                      >
                        <option value="">Chưa gán bé</option>
                        {children.map((c) => (
                          <option key={c.id} value={c.id}>
                            Bé {c.name} ({c.age}t)
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={() => void handleDeleteDevice(dev)}
                        className="rounded-lg border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                        title="Xóa thiết bị"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* TAB 2: WEB FLASHER */}
      {activeTab === "flasher" && <WebFlasherTab />}

      {/* TAB: NFC LEARNING CARDS */}
      {activeTab === "nfc_cards" && <NfcCardsTab />}

      {/* TAB 3: CLOUD AI CONFIG */}
      {activeTab === "cloud_ai" && provCfg && (
        <form onSubmit={handleSaveProvider} className="max-w-3xl space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-bold text-slate-900">Cấu hình Cloud AI (Mặc định 1 API Key Gemini + Edge-TTS miễn phí)</h2>
              <p className="text-xs text-slate-500">
                Mọi khóa API đều được mã hóa bằng <strong>Fernet</strong> trước khi lưu vào PostgreSQL và chỉ hiển thị dạng ẩn.
              </p>
            </div>
            <span
              className={`rounded-full px-3 py-1 text-xs font-bold ${
                provCfg.ai_ready ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
              }`}
            >
              {provCfg.ai_ready ? "AI Sẵn sàng" : "Chưa có API Key"}
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Chế độ nhận diện giọng nói (ASR)</label>
              <select
                value={provCfg.asr_provider}
                onChange={(e) =>
                  setProvCfg({ ...provCfg, asr_provider: e.target.value as ProviderConfig["asr_provider"] })
                }
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {publicCfg.ai_defaults.supported_providers.asr.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Nhà cung cấp LLM</label>
              <select
                value={provCfg.llm_provider}
                onChange={(e) => {
                  const nextLlm = e.target.value as ProviderConfig["llm_provider"];
                  const defaultModel =
                    publicCfg.ai_defaults.supported_providers.llm.find((x) => x.id === nextLlm)?.models[0] ||
                    provCfg.llm_model;
                  setProvCfg({ ...provCfg, llm_provider: nextLlm, llm_model: defaultModel });
                }}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {publicCfg.ai_defaults.supported_providers.llm.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Model LLM</label>
              <select
                value={provCfg.llm_model}
                onChange={(e) => setProvCfg({ ...provCfg, llm_model: e.target.value })}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {(selectedLlmMeta?.models || [provCfg.llm_model]).map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Giọng đọc TTS</label>
              <select
                value={provCfg.tts_provider}
                onChange={(e) => {
                  const nextTts = e.target.value as ProviderConfig["tts_provider"];
                  const firstVoice =
                    publicCfg.ai_defaults.supported_providers.tts.find((x) => x.id === nextTts)?.voices[0]?.id ||
                    provCfg.tts_voice;
                  setProvCfg({ ...provCfg, tts_provider: nextTts, tts_voice: firstVoice });
                }}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {publicCfg.ai_defaults.supported_providers.tts.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Giọng đọc cụ thể</label>
              <select
                value={provCfg.tts_voice}
                onChange={(e) => setProvCfg({ ...provCfg, tts_voice: e.target.value })}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                {(selectedTtsMeta?.voices || [{ id: provCfg.tts_voice, label: provCfg.tts_voice }]).map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Tốc độ nói (cho bé 2–7t)</label>
              <select
                value={provCfg.speech_rate}
                onChange={(e) => setProvCfg({ ...provCfg, speech_rate: e.target.value })}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="-20%">-20% (Rất chậm — bé 2–3 tuổi)</option>
                <option value="-10%">-10% (Dịu dàng — mặc định)</option>
                <option value="+0%">0% (Bình thường — bé 6–7 tuổi)</option>
              </select>
            </div>
          </div>

          <div className="space-y-3 border-t border-slate-100 pt-4">
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <KeyRound className="h-4 w-4 text-indigo-600" />
              API Keys (Nhập mới để cập nhật, để trống nếu giữ nguyên)
            </h3>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  GEMINI_API_KEY{" "}
                  <span className="font-mono text-indigo-600">
                    ({provCfg.masked_keys.gemini || "Chưa cài"})
                  </span>
                </label>
                <input
                  type="password"
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  placeholder="AIzaSy..."
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  OPENAI_API_KEY{" "}
                  <span className="font-mono text-indigo-600">
                    ({provCfg.masked_keys.openai || "Tùy chọn"})
                  </span>
                </label>
                <input
                  type="password"
                  value={openaiKey}
                  onChange={(e) => setOpenaiKey(e.target.value)}
                  placeholder="sk-..."
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  DEEPGRAM_API_KEY{" "}
                  <span className="font-mono text-indigo-600">
                    ({provCfg.masked_keys.deepgram || "Tùy chọn"})
                  </span>
                </label>
                <input
                  type="password"
                  value={deepgramKey}
                  onChange={(e) => setDeepgramKey(e.target.value)}
                  placeholder="Deepgram token..."
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs text-slate-600">
                  ELEVENLABS_API_KEY{" "}
                  <span className="font-mono text-indigo-600">
                    ({provCfg.masked_keys.elevenlabs || "Tùy chọn"})
                  </span>
                </label>
                <input
                  type="password"
                  value={elevenKey}
                  onChange={(e) => setElevenKey(e.target.value)}
                  placeholder="ElevenLabs key..."
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
          </div>

          <button
            type="submit"
            className="rounded-xl bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Lưu cấu hình Cloud AI
          </button>
        </form>
      )}

      {/* TAB 4: ADMIN OTA RELEASES */}
      {activeTab === "ota_admin" && (
        <RoleGuard allowed={["ADMIN"]}>
          <div className="grid gap-6 lg:grid-cols-3">
            <form onSubmit={handleUploadOta} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="font-bold text-slate-900">Upload Firmware .bin (storage/ota_bins)</h2>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">Phiên bản (SemVer)</label>
                <input
                  type="text"
                  value={otaVersion}
                  onChange={(e) => setOtaVersion(e.target.value)}
                  placeholder="1.1.0"
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Board Profile</label>
                  <input
                    type="text"
                    value={otaBoard}
                    onChange={(e) => setOtaBoard(e.target.value)}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-600">Loại tệp</label>
                  <select
                    value={otaType}
                    onChange={(e) => setOtaType(e.target.value as "app" | "merged")}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value="app">app (OTA không dây)</option>
                    <option value="merged">merged (Web Flasher 0x0)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">Ghi chú phát hành</label>
                <textarea
                  rows={2}
                  value={otaNotes}
                  onChange={(e) => setOtaNotes(e.target.value)}
                  placeholder="Cải thiện WakeNet và biểu cảm LVGL..."
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-600">Chọn tệp .bin</label>
                <input
                  type="file"
                  accept=".bin"
                  onChange={(e) => setOtaFile(e.target.files?.[0] ?? null)}
                  className="w-full rounded-xl border border-slate-300 p-2 text-sm"
                  required
                />
              </div>

              <button
                type="submit"
                disabled={uploading}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <Upload className="h-4 w-4" />
                {uploading ? "Đang tải lên..." : "Tải lên Firmware"}
              </button>
            </form>

            <div className="space-y-3 lg:col-span-2">
              {releases.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
                  Chưa có bản firmware nào trong <code>storage/ota_bins</code>.
                </div>
              ) : (
                releases.map((rel) => (
                  <div key={rel.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-slate-900">v{rel.version}</span>
                          <span className="rounded bg-indigo-100 px-2 py-0.5 text-xs font-semibold text-indigo-700">
                            {rel.release_type}
                          </span>
                          <span className="text-xs text-slate-500">{rel.board_profile}</span>
                        </div>
                        <p className="mt-1 font-mono text-xs text-slate-500">
                          {rel.filename} ({Math.round(rel.file_size_bytes / 1024)} KB)
                        </p>
                        <p className="mt-1 font-mono text-[11px] text-slate-400">
                          SHA-256: {rel.checksum_sha256}
                        </p>
                        {rel.release_notes && <p className="mt-1.5 text-xs text-slate-700">{rel.release_notes}</p>}
                      </div>
                      <div className="flex items-center gap-2">
                        <a
                          href={rel.download_url}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          <Download className="h-3.5 w-3.5" />
                          Tải .bin
                        </a>
                        <button
                          type="button"
                          onClick={() => void handleDeleteOta(rel.id)}
                          className="rounded-lg border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </RoleGuard>
      )}
    </div>
  );
}
