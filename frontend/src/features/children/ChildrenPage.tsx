import { useEffect, useState, type FormEvent } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import { useConfigStore } from "@/shared/stores/useConfigStore";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { ChildProfile } from "@/shared/types/api";

const COLORS = ["#6366F1", "#EC4899", "#F59E0B", "#10B981", "#0EA5E9", "#8B5CF6"];

export function ChildrenPage() {
  const modes = useConfigStore((s) => s.config.education_defaults.supported_modes);
  const pushToast = useToastStore((s) => s.push);

  const [children, setChildren] = useState<ChildProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [age, setAge] = useState(4);
  const [avatarColor, setAvatarColor] = useState(COLORS[0]);
  const [defaultMode, setDefaultMode] = useState("storyteller");
  const [interestInput, setInterestInput] = useState("");
  const [interests, setInterests] = useState<string[]>(["khủng long", "động vật"]);

  const fetchChildren = async () => {
    setLoading(true);
    try {
      const resp = await apiClient.get<ChildProfile[]>("/children");
      setChildren(resp.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchChildren();
  }, []);

  const resetForm = () => {
    setEditingId(null);
    setName("");
    setAge(4);
    setAvatarColor(COLORS[0]);
    setDefaultMode("storyteller");
    setInterests(["khủng long", "động vật"]);
    setInterestInput("");
  };

  const addInterest = () => {
    const tag = interestInput.trim();
    if (tag && !interests.includes(tag)) {
      setInterests([...interests, tag]);
    }
    setInterestInput("");
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const payload = {
      name: name.trim(),
      age,
      avatar_color: avatarColor,
      default_mode: defaultMode,
      interests,
    };
    if (editingId) {
      await apiClient.patch(`/children/${editingId}`, payload);
      pushToast("success", "Đã cập nhật hồ sơ bé!");
    } else {
      await apiClient.post("/children", payload);
      pushToast("success", "Đã tạo hồ sơ bé mới!");
    }
    resetForm();
    await fetchChildren();
  };

  const startEdit = (child: ChildProfile) => {
    setEditingId(child.id);
    setName(child.name);
    setAge(child.age);
    setAvatarColor(child.avatar_color || COLORS[0]);
    setDefaultMode(child.default_mode);
    setInterests(child.interests || []);
  };

  const handleDelete = async (child: ChildProfile) => {
    if (!window.confirm(`Xóa hồ sơ của bé "${child.name}"?`)) return;
    await apiClient.delete(`/children/${child.id}`);
    pushToast("info", `Đã xóa hồ sơ bé ${child.name}.`);
    await fetchChildren();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Hồ sơ Bé (2–7 tuổi)</h1>
        <p className="text-sm text-slate-500">
          EduBot tự động điều chỉnh VAD silence timeout (1800ms / 1400ms / 1000ms) và phương pháp sư phạm theo độ tuổi bé.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="font-bold text-slate-900">{editingId ? "Cập nhật hồ sơ bé" : "Thêm hồ sơ bé mới"}</h2>
            {editingId && (
              <button type="button" onClick={resetForm} className="text-xs text-slate-500 hover:text-slate-800">
                Hủy sửa
              </button>
            )}
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Tên gọi ở nhà của bé</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Ví dụ: Bé Bống, Bé Tít..."
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              required
            />
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">
              Tuổi của bé: <span className="font-bold text-indigo-600">{age} tuổi</span> (nhóm{" "}
              {age <= 3 ? "2-3" : age <= 5 ? "4-5" : "6-7"})
            </label>
            <input
              type="range"
              min={2}
              max={7}
              value={age}
              onChange={(e) => setAge(Number(e.target.value))}
              className="w-full accent-indigo-600"
            />
            <div className="flex justify-between text-xs text-slate-400">
              <span>2 tuổi (VAD 1.8s)</span>
              <span>4–5t (1.4s)</span>
              <span>7 tuổi (1.0s)</span>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Chế độ học mặc định</label>
            <select
              value={defaultMode}
              onChange={(e) => setDefaultMode(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
            >
              {modes.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name_vi} — {m.description_vi}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Màu đại diện</label>
            <div className="flex gap-2">
              {COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setAvatarColor(c)}
                  className={`h-8 w-8 rounded-full border-2 ${avatarColor === c ? "border-slate-900 scale-110" : "border-transparent"}`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-sm font-medium text-slate-700">Sở thích của bé</label>
            <div className="flex gap-2">
              <input
                type="text"
                value={interestInput}
                onChange={(e) => setInterestInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addInterest();
                  }
                }}
                placeholder="khủng long, ô tô, công chúa..."
                className="flex-1 rounded-xl border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="button"
                onClick={addInterest}
                className="rounded-xl bg-slate-100 px-3 py-1.5 text-sm font-semibold text-slate-700 hover:bg-slate-200"
              >
                Thêm
              </button>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {interests.map((tag) => (
                <span
                  key={tag}
                  className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700"
                >
                  {tag}
                  <button
                    type="button"
                    onClick={() => setInterests(interests.filter((x) => x !== tag))}
                    className="hover:text-rose-600"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </div>

          <button
            type="submit"
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" />
            {editingId ? "Lưu thay đổi" : "Tạo hồ sơ bé"}
          </button>
        </form>

        {/* List */}
        <div className="space-y-4 lg:col-span-2">
          {loading ? (
            <p className="text-sm text-slate-500">Đang tải danh sách hồ sơ bé...</p>
          ) : children.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
              Chưa có hồ sơ bé nào. Hãy điền thông tin bên trái để thêm bé đầu tiên!
            </div>
          ) : (
            children.map((child) => (
              <div key={child.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div
                      className="flex h-12 w-12 items-center justify-center rounded-2xl text-lg font-bold text-white"
                      style={{ backgroundColor: child.avatar_color }}
                    >
                      {child.name.slice(0, 1).toUpperCase()}
                    </div>
                    <div>
                      <h3 className="text-base font-bold text-slate-900">{child.name}</h3>
                      <p className="text-xs text-slate-500">
                        {child.age} tuổi • Nhóm <strong>{child.age_group}</strong> • Chế độ mặc định:{" "}
                        <span className="font-semibold text-indigo-600">{child.default_mode}</span>
                      </p>
                    </div>
                  </div>

                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => startEdit(child)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                      Sửa
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(child)}
                      className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-semibold text-rose-600 hover:bg-rose-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Xóa
                    </button>
                  </div>
                </div>

                {child.interests.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {child.interests.map((tag) => (
                      <span key={tag} className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-600">
                        #{tag}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
