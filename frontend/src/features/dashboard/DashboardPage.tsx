import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, AlertTriangle, Bot, Clock, Cpu, Plus, Star, Wifi } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import type { ChildProfile, ChildReport, LiveMonitorDevice, ParentAlertItem } from "@/shared/types/api";

export function DashboardPage() {
  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [liveDevices, setLiveDevices] = useState<LiveMonitorDevice[]>([]);
  const [alerts, setAlerts] = useState<ParentAlertItem[]>([]);
  const [totalStars, setTotalStars] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [chRes, snapRes] = await Promise.all([
          apiClient.get<ChildProfile[]>("/children"),
          apiClient.get<{ devices: LiveMonitorDevice[]; unread_alerts: ParentAlertItem[] }>("/monitor/snapshot"),
        ]);
        if (!active) return;
        setChildren(chRes.data);
        setLiveDevices(snapRes.data.devices ?? []);
        setAlerts(snapRes.data.unread_alerts ?? []);

        const reports = await Promise.all(
          chRes.data.map((c) =>
            apiClient
              .get<ChildReport>(`/reports/children/${c.id}`)
              .then((r) => r.data.total_stars)
              .catch(() => 0)
          )
        );
        if (active) {
          setTotalStars(reports.reduce((a, b) => a + b, 0));
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, []);

  const onlineCount = liveDevices.filter((d) => d.is_online).length;
  const totalMinutesToday = liveDevices.reduce((sum, d) => sum + (d.daily_used_minutes || 0), 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Tổng quan Gia đình</h1>
          <p className="text-sm text-slate-500">Theo dõi hoạt động học tập & an toàn của bé theo thời gian thực</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/monitor"
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700"
          >
            <Activity className="h-4 w-4" />
            Theo dõi trực tiếp
          </Link>
          <Link
            to="/simulator"
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700"
          >
            <Bot className="h-4 w-4" />
            Mở Web Simulator
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-slate-500">Robot Online</span>
            <Wifi className="h-5 w-5 text-emerald-500" />
          </div>
          <p className="mt-2 text-3xl font-bold text-slate-900">
            {onlineCount} <span className="text-base font-normal text-slate-400">/ {liveDevices.length}</span>
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-slate-500">Phút học hôm nay</span>
            <Clock className="h-5 w-5 text-indigo-500" />
          </div>
          <p className="mt-2 text-3xl font-bold text-slate-900">{totalMinutesToday} phút</p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-slate-500">Sao thưởng tích lũy</span>
            <Star className="h-5 w-5 text-amber-500" />
          </div>
          <p className="mt-2 text-3xl font-bold text-slate-900">{totalStars} ⭐</p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-slate-500">Cảnh báo chưa đọc</span>
            <AlertTriangle className={`h-5 w-5 ${alerts.length > 0 ? "text-rose-500" : "text-slate-400"}`} />
          </div>
          <p className="mt-2 text-3xl font-bold text-slate-900">{alerts.length}</p>
        </div>
      </div>

      {/* Children Shortcut Grid */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold text-slate-900">Hồ sơ các bé ({children.length})</h2>
          <Link
            to="/children"
            className="inline-flex items-center gap-1.5 text-sm font-semibold text-indigo-600 hover:text-indigo-700"
          >
            <Plus className="h-4 w-4" />
            Quản lý hồ sơ bé
          </Link>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Đang tải dữ liệu gia đình...</p>
        ) : children.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-8 text-center">
            <p className="text-sm text-slate-600">
              Bạn chưa tạo hồ sơ cho bé. Hãy tạo hồ sơ bé (2–7 tuổi) để EduBot điều chỉnh tốc độ nghe & phương pháp sư phạm phù hợp!
            </p>
            <Link
              to="/children"
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-4 w-4" />
              Tạo hồ sơ bé đầu tiên
            </Link>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {children.map((child) => (
              <div key={child.id} className="rounded-2xl border border-slate-200 p-4 hover:border-indigo-300">
                <div className="flex items-center gap-3">
                  <div
                    className="flex h-12 w-12 items-center justify-center rounded-2xl text-lg font-bold text-white"
                    style={{ backgroundColor: child.avatar_color || "#6366F1" }}
                  >
                    {child.name.slice(0, 1).toUpperCase()}
                  </div>
                  <div>
                    <p className="font-bold text-slate-900">{child.name}</p>
                    <p className="text-xs text-slate-500">
                      {child.age} tuổi (nhóm {child.age_group}) • Hạn mức {child.daily_limit_minutes} phút/ngày
                    </p>
                  </div>
                </div>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Link
                    to="/monitor"
                    className="rounded-lg bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100"
                  >
                    Theo dõi Live
                  </Link>
                  <Link
                    to={`/reports?childId=${child.id}`}
                    className="rounded-lg bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                  >
                    Xem Báo cáo
                  </Link>
                  <Link
                    to="/safety"
                    className="rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-200"
                  >
                    Cài đặt An toàn
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Quick Start Guide */}
      <div className="rounded-2xl border border-indigo-100 bg-indigo-50/70 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Cpu className="h-6 w-6 text-indigo-600 shrink-0" />
            <div>
              <p className="font-semibold text-indigo-950">Nạp Firmware ESP32-S3 N16R8 & Ghép nối mã 6 số</p>
              <p className="text-xs text-indigo-800/80">
                Cắm cáp USB nạp trực tiếp trên trình duyệt bằng Web Flasher hoặc ghép nối robot bằng mã 6 chữ số.
              </p>
            </div>
          </div>
          <Link
            to="/devices/flasher"
            className="rounded-xl bg-white px-4 py-2 text-sm font-semibold text-indigo-700 shadow-sm hover:bg-indigo-100"
          >
            Mở Web Flasher →
          </Link>
        </div>
      </div>
    </div>
  );
}
