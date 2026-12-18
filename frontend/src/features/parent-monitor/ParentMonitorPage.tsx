import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  BatteryCharging,
  Check,
  Megaphone,
  Moon,
  Radio,
  Send,
  Sun,
  Volume2,
  Wifi,
  WifiOff,
} from "lucide-react";
import { buildWsUrl } from "@/config/app.config";
import { apiClient } from "@/middleware/apiClient";
import { RobotFaceCanvas } from "@/shared/components/RobotFaceCanvas";
import { useAuthStore } from "@/shared/stores/useAuthStore";
import { useConfigStore } from "@/shared/stores/useConfigStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { LiveMonitorDevice, LiveTranscriptTurn, ParentAlertItem } from "@/shared/types/api";

const BROADCAST_PRESETS = [
  "Con yêu ơi, 5 phút nữa đi tắm nhé, mẹ yêu con!",
  "Đến giờ ăn cơm rồi, bé ra bàn ăn cùng ba mẹ nào!",
  "Hôm nay bé ngoan lắm, chuẩn bị đánh răng đi ngủ nhé!",
];

export function ParentMonitorPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const config = useConfigStore((s) => s.config);
  const pushToast = useToastStore((s) => s.push);

  const [wsConnected, setWsConnected] = useState(false);
  const [devices, setDevices] = useState<LiveMonitorDevice[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>("");
  const [transcript, setTranscript] = useState<LiveTranscriptTurn[]>([]);
  const [alerts, setAlerts] = useState<ParentAlertItem[]>([]);
  const [broadcastText, setBroadcastText] = useState("");
  const [volumeDraft, setVolumeDraft] = useState(60);

  const wsRef = useRef<WebSocket | null>(null);
  const maxVolume = config.education_defaults.max_volume_percent || 75;

  const selectedDevice = devices.find((d) => d.device_id === selectedDeviceId) || devices[0] || null;

  useEffect(() => {
    if (selectedDevice) {
      setSelectedDeviceId(selectedDevice.device_id);
      setVolumeDraft(selectedDevice.volume);
    }
  }, [selectedDevice?.device_id, selectedDevice?.volume]);

  useEffect(() => {
    if (!accessToken) return;
    let disposed = false;
    let reconnectTimer: number | undefined;

    const connect = () => {
      if (disposed) return;
      const url = buildWsUrl(config.protocol.ws_parent_path || "/ws/parent", accessToken);
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!disposed) setWsConnected(true);
      };

      ws.onclose = () => {
        if (!disposed) {
          setWsConnected(false);
          reconnectTimer = window.setTimeout(connect, 3000);
        }
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(String(event.data)) as Record<string, unknown>;
          const type = String(data.type || "");

          if (type === "snapshot") {
            const devList = (data.devices as LiveMonitorDevice[]) || [];
            setDevices(devList);
            if (devList.length > 0) {
              setSelectedDeviceId((prev) => prev || devList[0].device_id);
            }
            setAlerts((data.unread_alerts as ParentAlertItem[]) || []);
          } else if (type === "device_state") {
            const devId = String(data.device_id);
            setDevices((prev) => {
              const exists = prev.some((d) => d.device_id === devId);
              const updated: LiveMonitorDevice = {
                device_id: devId,
                device_name: String(data.device_name || "EduBot"),
                is_online: String(data.status) !== "offline",
                is_simulator: prev.find((d) => d.device_id === devId)?.is_simulator ?? false,
                child_id: (data.child_id as string | null) ?? null,
                child_name: (data.child_name as string | null) ?? null,
                child_age: prev.find((d) => d.device_id === devId)?.child_age ?? null,
                status: String(data.status || "idle"),
                emotion: String(data.emotion || "happy"),
                mode: String(data.mode || "storyteller"),
                volume: Number(data.volume ?? 60),
                battery_percent: Number(data.battery_percent ?? 100),
                daily_used_minutes: Number(data.daily_used_minutes ?? 0),
                daily_limit_minutes: Number(data.daily_limit_minutes ?? 30),
                last_seen_at: String(data.timestamp || new Date().toISOString()),
              };
              if (!exists) return [updated, ...prev];
              return prev.map((d) => (d.device_id === devId ? { ...d, ...updated } : d));
            });
          } else if (type === "transcript_turn") {
            const turn: LiveTranscriptTurn = {
              id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
              device_id: String(data.device_id),
              conversation_id: (data.conversation_id as string | null) ?? null,
              role: String(data.role || "child"),
              text: String(data.text || ""),
              mood_tag: (data.mood_tag as string | null) ?? null,
              safety_flag: Boolean(data.safety_flag),
              latency_ms: typeof data.latency_ms === "number" ? data.latency_ms : null,
              timestamp: String(data.timestamp || new Date().toISOString()),
            };
            setTranscript((prev) => [...prev.slice(-80), turn]);
          } else if (type === "safety_alert") {
            const newAlert: ParentAlertItem = {
              id: String(data.alert_id || Date.now()),
              child_id: (data.child_id as string | null) ?? null,
              device_id: (data.device_id as string | null) ?? null,
              alert_type: String(data.alert_type || "safety_flag"),
              severity: String(data.severity || "warning"),
              message: String(data.message || ""),
              is_read: false,
              created_at: String(data.timestamp || new Date().toISOString()),
            };
            setAlerts((prev) => [newAlert, ...prev]);
            pushToast("warning", newAlert.message, "CẢNH BÁO AN TOÀN / CẢM XÚC");
          } else if (type === "command_ack") {
            const status = String(data.status || "");
            if (status === "device_offline") {
              pushToast("warning", "Robot hiện đang offline, chưa thể phát lời nhắn trực tiếp.");
            } else if (status === "delivered") {
              pushToast("success", `Đã gửi lệnh '${String(data.command)}' xuống robot!`);
            }
          }
        } catch {
          // ignore malformed event
        }
      };
    };

    connect();
    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [accessToken, config.protocol.ws_parent_path, pushToast]);

  const sendCommand = (payload: Record<string, unknown>) => {
    if (!selectedDevice) return;
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ ...payload, device_id: selectedDevice.device_id }));
    } else {
      pushToast("warning", "Đang kết nối lại kênh Live Monitor...");
    }
  };

  const handleBroadcast = (e: FormEvent) => {
    e.preventDefault();
    if (!broadcastText.trim() || !selectedDevice) return;
    sendCommand({ type: "parent_broadcast", message: broadcastText.trim() });
    setBroadcastText("");
  };

  const handleMarkAlertRead = async (id: string) => {
    try {
      await apiClient.post(`/safety/alerts/${id}/read`);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
    } catch {
      // handled
    }
  };

  const filteredTranscript = selectedDevice
    ? transcript.filter((t) => t.device_id === selectedDevice.device_id)
    : transcript;

  const quotaPct = selectedDevice
    ? Math.min(100, Math.round((selectedDevice.daily_used_minutes / Math.max(1, selectedDevice.daily_limit_minutes)) * 100))
    : 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-slate-900">
            <Radio className="h-6 w-6 text-emerald-500" />
            Trung tâm Phụ huynh — Theo dõi & Kiểm tra Trực tiếp
          </h1>
          <p className="text-sm text-slate-500">
            Xem trực tiếp biểu cảm, nội dung bé trò chuyện, gửi lời nhắn từ Ba/Mẹ và điều khiển robot từ xa.
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-semibold ${
            wsConnected ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
          }`}
        >
          {wsConnected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
          {wsConnected ? "Live Monitor đã kết nối" : "Đang kết nối lại..."}
        </span>
      </div>

      {/* Device Tabs */}
      {devices.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {devices.map((dev) => (
            <button
              key={dev.device_id}
              type="button"
              onClick={() => setSelectedDeviceId(dev.device_id)}
              className={`flex items-center gap-2 rounded-xl border px-4 py-2 text-sm font-semibold transition ${
                selectedDevice?.device_id === dev.device_id
                  ? "border-indigo-500 bg-indigo-50 text-indigo-800 shadow-sm"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <span className={`h-2.5 w-2.5 rounded-full ${dev.is_online ? "bg-emerald-500" : "bg-slate-300"}`} />
              {dev.device_name}
              {dev.child_name && <span className="text-xs font-normal opacity-75">({dev.child_name})</span>}
            </button>
          ))}
        </div>
      )}

      {!selectedDevice ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          Chưa có robot nào được gắn với tài khoản của bạn. Hãy ghép nối ESP32 bằng mã 6 số ở mục{" "}
          <strong>Thiết bị</strong> hoặc mở <strong>Giả lập Robot (/simulator)</strong> để thử ngay!
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          {/* Column 1: Live Robot Card + Remote Controls */}
          <div className="space-y-5">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center gap-4">
                <RobotFaceCanvas emotion={selectedDevice.emotion} status={selectedDevice.status} size={110} />
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2">
                    <span
                      className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-bold uppercase ${
                        selectedDevice.status === "sleeping"
                          ? "bg-slate-200 text-slate-700"
                          : selectedDevice.is_online
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {selectedDevice.status}
                    </span>
                    <span className="flex items-center gap-1 text-xs text-slate-500">
                      <BatteryCharging className="h-3.5 w-3.5 text-emerald-600" />
                      {selectedDevice.battery_percent}%
                    </span>
                  </div>
                  <h2 className="truncate text-lg font-bold text-slate-900">{selectedDevice.device_name}</h2>
                  <p className="text-xs text-slate-500">
                    Bé: <strong>{selectedDevice.child_name || "Chưa gán"}</strong> • Cảm xúc:{" "}
                    <strong>{selectedDevice.emotion}</strong>
                  </p>
                </div>
              </div>

              {/* Daily Quota Progress */}
              <div className="mt-4">
                <div className="mb-1 flex justify-between text-xs font-medium text-slate-600">
                  <span>Thời lượng hôm nay</span>
                  <span>
                    {selectedDevice.daily_used_minutes} / {selectedDevice.daily_limit_minutes} phút
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full transition-all ${quotaPct >= 90 ? "bg-rose-500" : "bg-indigo-600"}`}
                    style={{ width: `${quotaPct}%` }}
                  />
                </div>
              </div>

              {/* Sleep / Wake Buttons */}
              <div className="mt-4 grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => sendCommand({ type: "instant_sleep", reason: "parent_command" })}
                  className="flex items-center justify-center gap-1.5 rounded-xl bg-slate-800 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-900"
                >
                  <Moon className="h-4 w-4" />
                  Cho đi ngủ ngay
                </button>
                <button
                  type="button"
                  onClick={() => sendCommand({ type: "wake_device" })}
                  className="flex items-center justify-center gap-1.5 rounded-xl bg-amber-500 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-600"
                >
                  <Sun className="h-4 w-4" />
                  Đánh thức Robot
                </button>
              </div>
            </div>

            {/* Remote Mode + Volume */}
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div>
                <p className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500">
                  Chuyển chế độ học tức thì
                </p>
                <div className="grid grid-cols-2 gap-2">
                  {config.education_defaults.supported_modes.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => sendCommand({ type: "switch_mode", mode: m.id })}
                      className={`rounded-xl border px-3 py-2 text-left text-xs font-semibold transition ${
                        selectedDevice.mode === m.id
                          ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                          : "border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {m.name_vi}
                    </button>
                  ))}
                </div>
              </div>

              <div className="border-t border-slate-100 pt-4">
                <div className="mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-700">
                  <span className="flex items-center gap-1.5">
                    <Volume2 className="h-4 w-4 text-indigo-600" />
                    Âm lượng loa từ xa (Khóa an toàn ≤ {maxVolume}%)
                  </span>
                  <span className="text-indigo-700">{volumeDraft}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={maxVolume}
                  value={volumeDraft}
                  onChange={(e) => setVolumeDraft(Number(e.target.value))}
                  onMouseUp={() => sendCommand({ type: "set_volume", volume: volumeDraft })}
                  onTouchEnd={() => sendCommand({ type: "set_volume", volume: volumeDraft })}
                  className="w-full accent-indigo-600"
                />
              </div>
            </div>
          </div>

          {/* Column 2 & 3: Parent Broadcast + Live Transcript + Alerts */}
          <div className="space-y-5 lg:col-span-2">
            {/* Parent Broadcast Box */}
            <form
              onSubmit={handleBroadcast}
              className="rounded-2xl border border-amber-200 bg-gradient-to-r from-amber-50 to-orange-50 p-5 shadow-sm"
            >
              <div className="mb-2 flex items-center gap-2 font-bold text-amber-950">
                <Megaphone className="h-5 w-5 text-amber-600" />
                Gửi lời nhắn từ Ba/Mẹ phát ngay ra loa Robot (Parent Broadcast)
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={broadcastText}
                  onChange={(e) => setBroadcastText(e.target.value)}
                  placeholder="Ví dụ: Bống ơi, 5 phút nữa đi tắm nhé, mẹ yêu con!"
                  className="flex-1 rounded-xl border border-amber-300 bg-white px-4 py-2.5 text-sm outline-none focus:border-amber-500"
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-2 rounded-xl bg-amber-500 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-amber-600"
                >
                  <Send className="h-4 w-4" />
                  Phát ngay
                </button>
              </div>
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {BROADCAST_PRESETS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setBroadcastText(preset)}
                    className="rounded-full bg-white/80 px-3 py-1 text-xs text-amber-900 hover:bg-white"
                  >
                    {preset}
                  </button>
                ))}
              </div>
            </form>

            {/* Live Transcript Stream */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="font-bold text-slate-900">Hội thoại Thời gian thực (Live Transcript)</h3>
                <span className="text-xs text-slate-400">{filteredTranscript.length} lượt</span>
              </div>

              <div className="h-80 space-y-2.5 overflow-y-auto rounded-xl bg-slate-50 p-4">
                {filteredTranscript.length === 0 ? (
                  <p className="py-16 text-center text-sm text-slate-400">
                    Đang chờ bé trò chuyện với EduBot... Khi bé nói trên ESP32 hoặc Web Simulator, nội dung sẽ xuất hiện ngay tại đây.
                  </p>
                ) : (
                  filteredTranscript.map((turn) => (
                    <div
                      key={turn.id}
                      className={`rounded-2xl px-4 py-2.5 text-sm ${
                        turn.safety_flag
                          ? "border border-rose-300 bg-rose-50 text-rose-950"
                          : turn.role === "child"
                            ? "bg-white text-slate-800 shadow-sm"
                            : turn.role === "parent_broadcast"
                              ? "border border-amber-200 bg-amber-50 text-amber-950"
                              : "bg-indigo-600 text-white"
                      }`}
                    >
                      <div className="mb-0.5 flex items-center justify-between text-[11px] opacity-80">
                        <span className="font-semibold">
                          {turn.role === "child"
                            ? `🧒 ${selectedDevice.child_name || "Bé"}`
                            : turn.role === "parent_broadcast"
                              ? "📢 Lời nhắn Ba/Mẹ"
                              : "🤖 EduBot"}
                        </span>
                        <span className="flex items-center gap-2">
                          {turn.mood_tag && <span>#{turn.mood_tag}</span>}
                          {turn.latency_ms != null && <span>{turn.latency_ms}ms</span>}
                          {turn.safety_flag && <span className="font-bold text-rose-600">⚠ Đã chặn</span>}
                        </span>
                      </div>
                      <p>{turn.text}</p>
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* Live Alerts */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="mb-3 flex items-center gap-2 font-bold text-slate-900">
                <AlertTriangle className="h-5 w-5 text-amber-500" />
                Cảnh báo An toàn & Cảm xúc mới ({alerts.length})
              </h3>
              {alerts.length === 0 ? (
                <p className="text-sm text-slate-400">Không có cảnh báo chưa đọc. Bé đang chơi rất an toàn!</p>
              ) : (
                <div className="space-y-2">
                  {alerts.map((a) => (
                    <div
                      key={a.id}
                      className="flex items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-950"
                    >
                      <div>
                        <span className="mr-2 rounded bg-amber-200 px-1.5 py-0.5 text-[10px] font-bold uppercase">
                          {a.alert_type}
                        </span>
                        <span>{a.message}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleMarkAlertRead(a.id)}
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white px-2.5 py-1 text-xs font-semibold text-emerald-700 shadow-sm hover:bg-emerald-50"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Đã xem
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
