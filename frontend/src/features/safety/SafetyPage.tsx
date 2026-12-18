import { useEffect, useState } from "react";
import { AlertTriangle, Check, Moon, Send, ShieldCheck, X } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import { useToastStore } from "@/shared/stores/useToastStore";
import type {
  ChildProfile,
  ConversationItem,
  ParentAlertItem,
  TelegramConfig,
  TelegramSendResponse,
} from "@/shared/types/api";

export function SafetyPage() {
  const pushToast = useToastStore((s) => s.push);
  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [selectedChildId, setSelectedChildId] = useState<string>("");
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [alerts, setAlerts] = useState<ParentAlertItem[]>([]);
  const [safetyOnly, setSafetyOnly] = useState(false);

  const [dailyLimit, setDailyLimit] = useState(30);
  const [qhEnabled, setQhEnabled] = useState(true);
  const [qhStart, setQhStart] = useState("21:00");
  const [qhEnd, setQhEnd] = useState("07:00");
  const [blockedKeywords, setBlockedKeywords] = useState<string[]>([]);
  const [kwInput, setKwInput] = useState("");
  const [saving, setSaving] = useState(false);

  // Telegram Bot Alert Settings
  const [tgChatId, setTgChatId] = useState("");
  const [tgEnabled, setTgEnabled] = useState(false);
  const [tgBotConfigured, setTgBotConfigured] = useState(false);
  const [tgSaving, setTgSaving] = useState(false);
  const [tgTesting, setTgTesting] = useState(false);

  const loadData = async (childId?: string, onlyFlagged = safetyOnly) => {
    const [chRes, alertRes, tgRes] = await Promise.all([
      apiClient.get<ChildProfile[]>("/children"),
      apiClient.get<ParentAlertItem[]>("/safety/alerts"),
      apiClient.get<TelegramConfig>("/monitor/telegram/config"),
    ]);
    setChildren(chRes.data);
    setAlerts(alertRes.data);
    setTgChatId(tgRes.data.telegram_chat_id || "");
    setTgEnabled(tgRes.data.telegram_alerts_enabled);
    setTgBotConfigured(tgRes.data.bot_token_configured);

    const activeId = childId || selectedChildId || chRes.data[0]?.id || "";
    setSelectedChildId(activeId);
    const chosen = chRes.data.find((c) => c.id === activeId);
    if (chosen) {
      setDailyLimit(chosen.daily_limit_minutes);
      setQhEnabled(chosen.quiet_hours?.enabled ?? true);
      setQhStart(chosen.quiet_hours?.start ?? "21:00");
      setQhEnd(chosen.quiet_hours?.end ?? "07:00");
      setBlockedKeywords(chosen.blocked_keywords || []);
    }

    const convRes = await apiClient.get<ConversationItem[]>("/safety/conversations", {
      params: {
        child_id: activeId || undefined,
        safety_only: onlyFlagged,
      },
    });
    setConversations(convRes.data);
  };

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleChildChange = (id: string) => {
    setSelectedChildId(id);
    void loadData(id, safetyOnly);
  };

  const handleSaveSafety = async () => {
    if (!selectedChildId) return;
    setSaving(true);
    try {
      await apiClient.patch(`/safety/children/${selectedChildId}`, {
        daily_limit_minutes: dailyLimit,
        quiet_hours: {
          enabled: qhEnabled,
          start: qhStart,
          end: qhEnd,
          timezone: "Asia/Ho_Chi_Minh",
        },
        blocked_keywords: blockedKeywords,
      });
      pushToast("success", "Đã lưu cấu hình an toàn cho bé!");
      await loadData(selectedChildId, safetyOnly);
    } finally {
      setSaving(false);
    }
  };

  const handleMarkRead = async (alertId: string) => {
    await apiClient.post(`/safety/alerts/${alertId}/read`);
    setAlerts((prev) => prev.map((a) => (a.id === alertId ? { ...a, is_read: true } : a)));
  };

  const handleSaveTelegram = async () => {
    setTgSaving(true);
    try {
      const res = await apiClient.put<TelegramConfig>("/monitor/telegram/config", {
        telegram_chat_id: tgChatId.trim() || null,
        telegram_alerts_enabled: tgEnabled,
      });
      setTgChatId(res.data.telegram_chat_id || "");
      setTgEnabled(res.data.telegram_alerts_enabled);
      setTgBotConfigured(res.data.bot_token_configured);
      pushToast("success", "Đã lưu cấu hình thông báo Telegram!");
    } finally {
      setTgSaving(false);
    }
  };

  const handleTestTelegram = async () => {
    setTgTesting(true);
    try {
      // Save latest Chat ID before testing
      await apiClient.put<TelegramConfig>("/monitor/telegram/config", {
        telegram_chat_id: tgChatId.trim() || null,
        telegram_alerts_enabled: tgEnabled,
      });
      const res = await apiClient.post<TelegramSendResponse>("/monitor/telegram/test");
      if (res.data.sent) {
        pushToast("success", res.data.message);
      } else {
        pushToast("warning", res.data.message);
      }
    } finally {
      setTgTesting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Trung tâm An toàn & Nhật ký Hội thoại</h1>
          <p className="text-sm text-slate-500">
            Giới hạn thời gian chơi mỗi ngày, khung giờ đi ngủ (Quiet Hours), từ khóa cấm và nhật ký đã che PII.
          </p>
        </div>

        {children.length > 0 && (
          <select
            value={selectedChildId}
            onChange={(e) => handleChildChange(e.target.value)}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium"
          >
            {children.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.age} tuổi)
              </option>
            ))}
          </select>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Safety Controls */}
        <div className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 font-bold text-slate-900">
            <ShieldCheck className="h-5 w-5 text-indigo-600" />
            Thiết lập Bảo vệ Bé
          </div>

          <div>
            <label className="mb-1 flex justify-between text-sm font-medium text-slate-700">
              <span>Giới hạn thời gian mỗi ngày</span>
              <span className="font-bold text-indigo-600">{dailyLimit} phút</span>
            </label>
            <input
              type="range"
              min={5}
              max={120}
              step={5}
              value={dailyLimit}
              onChange={(e) => setDailyLimit(Number(e.target.value))}
              className="w-full accent-indigo-600"
            />
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <label className="flex items-center justify-between text-sm font-semibold text-slate-800">
              <span className="flex items-center gap-2">
                <Moon className="h-4 w-4 text-indigo-600" />
                Khung giờ ngủ (Quiet Hours)
              </span>
              <input
                type="checkbox"
                checked={qhEnabled}
                onChange={(e) => setQhEnabled(e.target.checked)}
                className="h-4 w-4 accent-indigo-600"
              />
            </label>
            {qhEnabled && (
              <div className="mt-3 grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs text-slate-500">Bắt đầu ngủ</label>
                  <input
                    type="time"
                    value={qhStart}
                    onChange={(e) => setQhStart(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs text-slate-500">Thức dậy</label>
                  <input
                    type="time"
                    value={qhEnd}
                    onChange={(e) => setQhEnd(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
                  />
                </div>
              </div>
            )}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Từ khóa cấm riêng của gia đình</label>
            <div className="flex gap-2">
              <input
                type="text"
                value={kwInput}
                onChange={(e) => setKwInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    const kw = kwInput.trim().toLowerCase();
                    if (kw && !blockedKeywords.includes(kw)) setBlockedKeywords([...blockedKeywords, kw]);
                    setKwInput("");
                  }
                }}
                placeholder="Nhập từ khóa cấm..."
                className="flex-1 rounded-xl border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="button"
                onClick={() => {
                  const kw = kwInput.trim().toLowerCase();
                  if (kw && !blockedKeywords.includes(kw)) setBlockedKeywords([...blockedKeywords, kw]);
                  setKwInput("");
                }}
                className="rounded-xl bg-slate-100 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-200"
              >
                Thêm
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {blockedKeywords.map((kw) => (
                <span
                  key={kw}
                  className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700"
                >
                  {kw}
                  <button type="button" onClick={() => setBlockedKeywords(blockedKeywords.filter((x) => x !== kw))}>
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          <button
            type="button"
            disabled={!selectedChildId || saving}
            onClick={() => void handleSaveSafety()}
            className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {saving ? "Đang lưu..." : "Lưu thiết lập An toàn"}
          </button>

          {/* Telegram Bot Push Alerts */}
          <div className="space-y-3 border-t border-slate-100 pt-4">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                <Send className="h-4 w-4 text-sky-600" />
                Thông báo Telegram
              </h3>
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  tgBotConfigured ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-800"
                }`}
              >
                {tgBotConfigured ? "Bot sẵn sàng" : "Chưa có Bot Token"}
              </span>
            </div>

            {!tgBotConfigured && (
              <p className="rounded-lg bg-amber-50 p-2.5 text-[11px] text-amber-900">
                Điền <code>TELEGRAM_BOT_TOKEN</code> (lấy từ <strong>@BotFather</strong>) vào file <code>.env</code>{" "}
                rồi khởi động lại Backend để bật gửi cảnh báo tự động.
              </p>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">
                Telegram Chat ID (lấy từ @userinfobot)
              </label>
              <input
                type="text"
                value={tgChatId}
                onChange={(e) => setTgChatId(e.target.value)}
                placeholder="Ví dụ: 123456789"
                className="w-full rounded-xl border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>

            <label className="flex items-center justify-between text-xs font-medium text-slate-700">
              <span>Tự động đẩy cảnh báo an toàn & cảm xúc</span>
              <input
                type="checkbox"
                checked={tgEnabled}
                onChange={(e) => setTgEnabled(e.target.checked)}
                className="h-4 w-4 accent-sky-600"
              />
            </label>

            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={tgSaving}
                onClick={() => void handleSaveTelegram()}
                className="rounded-xl bg-slate-100 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-200 disabled:opacity-60"
              >
                {tgSaving ? "Đang lưu..." : "Lưu Telegram"}
              </button>
              <button
                type="button"
                disabled={tgTesting}
                onClick={() => void handleTestTelegram()}
                className="inline-flex items-center justify-center gap-1 rounded-xl bg-sky-600 py-2 text-xs font-semibold text-white hover:bg-sky-700 disabled:opacity-60"
              >
                <Send className="h-3.5 w-3.5" />
                {tgTesting ? "Đang gửi..." : "Gửi tin nhắn test"}
              </button>
            </div>
          </div>

          {/* Alerts List */}
          <div className="border-t border-slate-100 pt-4">
            <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <AlertTriangle className="h-4 w-4 text-amber-500" />
              Cảnh báo Phụ huynh ({alerts.filter((a) => !a.is_read).length} mới)
            </h3>
            <div className="max-h-60 space-y-2 overflow-y-auto">
              {alerts.length === 0 ? (
                <p className="text-xs text-slate-400">Chưa có cảnh báo nào.</p>
              ) : (
                alerts.map((a) => (
                  <div
                    key={a.id}
                    className={`rounded-xl border p-3 text-xs ${
                      a.is_read ? "border-slate-200 bg-slate-50 text-slate-500" : "border-amber-200 bg-amber-50 text-amber-950"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-medium">{a.message}</p>
                      {!a.is_read && (
                        <button
                          type="button"
                          onClick={() => void handleMarkRead(a.id)}
                          className="shrink-0 rounded-md bg-white p-1 text-emerald-600 shadow-sm hover:bg-emerald-50"
                          title="Đánh dấu đã xem"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Conversation Timeline */}
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold text-slate-900">Nhật ký Hội thoại theo Phiên (Đã che PII)</h2>
            <label className="flex items-center gap-2 text-xs font-medium text-slate-600">
              <input
                type="checkbox"
                checked={safetyOnly}
                onChange={(e) => {
                  const next = e.target.checked;
                  setSafetyOnly(next);
                  void loadData(selectedChildId, next);
                }}
                className="accent-rose-600"
              />
              Chỉ hiện phiên có cảnh báo an toàn
            </label>
          </div>

          {conversations.length === 0 ? (
            <p className="py-10 text-center text-sm text-slate-400">Chưa có lịch sử hội thoại nào.</p>
          ) : (
            <div className="space-y-4">
              {conversations.map((conv) => (
                <div key={conv.id} className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
                  <div className="mb-3 flex items-center justify-between text-xs text-slate-500">
                    <span className="font-semibold text-indigo-700">Chế độ: {conv.mode}</span>
                    <span>{new Date(conv.started_at).toLocaleString("vi-VN")}</span>
                  </div>
                  <div className="space-y-2">
                    {conv.messages.map((m) => (
                      <div
                        key={m.id}
                        className={`rounded-xl px-3.5 py-2 text-sm ${
                          m.safety_flag
                            ? "border border-rose-300 bg-rose-50 text-rose-950"
                            : m.role === "child"
                              ? "bg-white text-slate-800"
                              : m.role === "parent_broadcast"
                                ? "bg-amber-50 text-amber-950"
                                : "bg-indigo-50 text-indigo-950"
                        }`}
                      >
                        <div className="mb-0.5 flex items-center justify-between text-[11px] opacity-70">
                          <span className="font-semibold">
                            {m.role === "child" ? "Bé nói" : m.role === "parent_broadcast" ? "Lời nhắn Ba/Mẹ" : "EduBot"}
                          </span>
                          <div className="flex items-center gap-2">
                            {m.mood_tag && <span>Cảm xúc: {m.mood_tag}</span>}
                            {m.safety_flag && <span className="font-bold text-rose-600">⚠ {m.safety_reason}</span>}
                          </div>
                        </div>
                        <p>{m.content_masked}</p>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
