import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BookOpen, Send, ShieldCheck, Sparkles, Star } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiClient } from "@/middleware/apiClient";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { ChildProfile, ChildReport, TelegramSendResponse } from "@/shared/types/api";

const MODE_LABELS: Record<string, string> = {
  storyteller: "Kể chuyện",
  wordplay: "Từ vựng",
  curiosity: "Vì sao?",
  miniquiz: "Đố vui",
  goodhabits: "Thói quen tốt",
};

export function ReportsPage() {
  const pushToast = useToastStore((s) => s.push);
  const [searchParams] = useSearchParams();
  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [selectedChildId, setSelectedChildId] = useState<string>(searchParams.get("childId") || "");
  const [report, setReport] = useState<ChildReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [sendingTelegram, setSendingTelegram] = useState(false);

  useEffect(() => {
    const init = async () => {
      try {
        const res = await apiClient.get<ChildProfile[]>("/children");
        setChildren(res.data);
        const target = selectedChildId || res.data[0]?.id || "";
        setSelectedChildId(target);
        if (target) {
          const rep = await apiClient.get<ChildReport>(`/reports/children/${target}`);
          setReport(rep.data);
        }
      } finally {
        setLoading(false);
      }
    };
    void init();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSelectChild = async (id: string) => {
    setSelectedChildId(id);
    setLoading(true);
    try {
      const rep = await apiClient.get<ChildReport>(`/reports/children/${id}`);
      setReport(rep.data);
    } finally {
      setLoading(false);
    }
  };

  const handleSendTelegramReport = async () => {
    if (!selectedChildId) return;
    setSendingTelegram(true);
    try {
      const res = await apiClient.post<TelegramSendResponse>(
        `/reports/children/${selectedChildId}/send-telegram`
      );
      if (res.data.sent) {
        pushToast("success", res.data.message);
      } else {
        pushToast("warning", res.data.message);
      }
    } finally {
      setSendingTelegram(false);
    }
  };

  const chartData =
    report?.skills_by_mode.map((s) => ({
      name: MODE_LABELS[s.mode] || s.mode,
      sao: s.stars_earned,
      phien: s.sessions_count,
    })) || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Báo cáo Học tập & Phát triển</h1>
          <p className="text-sm text-slate-500">Biểu đồ kỹ năng theo 5 chế độ chơi-mà-học, từ vựng mới và sao thưởng</p>
        </div>

        {children.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedChildId}
              onChange={(e) => void handleSelectChild(e.target.value)}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium"
            >
              {children.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.age} tuổi)
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!selectedChildId || sendingTelegram}
              onClick={() => void handleSendTelegramReport()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-sky-700 disabled:opacity-60"
            >
              <Send className="h-4 w-4" />
              {sendingTelegram ? "Đang gửi..." : "Gửi báo cáo qua Telegram"}
            </button>
          </div>
        )}
      </div>

      {loading ? (
        <p className="text-sm text-slate-500">Đang tổng hợp báo cáo học tập...</p>
      ) : !report ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          Hãy tạo hồ sơ bé trước để xem báo cáo học tập.
        </div>
      ) : (
        <>
          {/* Summary Banner */}
          <div className="rounded-2xl border border-indigo-200 bg-gradient-to-r from-indigo-50 to-amber-50 p-6">
            <div className="flex items-start gap-3">
              <Sparkles className="mt-0.5 h-6 w-6 text-indigo-600 shrink-0" />
              <div>
                <h2 className="font-bold text-indigo-950">Tóm tắt tuần cho Phụ huynh — {report.child_name}</h2>
                <p className="mt-1 text-sm leading-relaxed text-slate-700">{report.weekly_summary}</p>
              </div>
            </div>
          </div>

          {/* KPI */}
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium text-slate-500">Tổng Sao Thưởng</p>
              <p className="mt-1 flex items-center gap-2 text-3xl font-bold text-amber-500">
                <Star className="h-6 w-6 fill-amber-400" /> {report.total_stars}
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium text-slate-500">Số phiên học</p>
              <p className="mt-1 text-3xl font-bold text-indigo-600">{report.total_sessions}</p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium text-slate-500">Cảnh báo An toàn đã chặn</p>
              <p className="mt-1 flex items-center gap-2 text-3xl font-bold text-emerald-600">
                <ShieldCheck className="h-6 w-6" /> {report.safety_incidents_count}
              </p>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            {/* Recharts Bar Chart */}
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2">
              <h3 className="mb-4 font-bold text-slate-900">Kỹ năng & Tương tác theo 5 Chế độ</h3>
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Bar dataKey="sao" name="Sao thưởng" fill="#F59E0B" radius={[8, 8, 0, 0]} />
                    <Bar dataKey="phien" name="Lượt tương tác" fill="#6366F1" radius={[8, 8, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Vocabulary List */}
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h3 className="mb-3 flex items-center gap-2 font-bold text-slate-900">
                <BookOpen className="h-5 w-5 text-indigo-600" />
                Từ vựng bé vừa học ({report.recent_vocabulary.length})
              </h3>
              {report.recent_vocabulary.length === 0 ? (
                <p className="text-sm text-slate-400">Chưa ghi nhận từ mới. Hãy thử chế độ Học từ vựng (WordPlay)!</p>
              ) : (
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {report.recent_vocabulary.map((v, idx) => (
                    <div key={`${v.word}-${idx}`} className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5">
                      <div>
                        <p className="text-sm font-bold text-slate-900">{v.word}</p>
                        <p className="text-xs text-slate-500">{v.meaning_vi || "Từ mới đã học"}</p>
                      </div>
                      <span className="rounded-md bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold uppercase text-indigo-700">
                        {v.language}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
