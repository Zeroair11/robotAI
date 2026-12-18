import { useEffect, useState, type FormEvent } from "react";
import { CreditCard, Plus, Sparkles, Trash2 } from "lucide-react";
import { apiClient } from "@/middleware/apiClient";
import { useToastStore } from "@/shared/stores/useToastStore";
import type { NfcCardCategory, NfcCardItem } from "@/shared/types/api";

const CATEGORY_BADGES: Record<NfcCardCategory, { label: string; cls: string }> = {
  ANIMAL: { label: "Động vật", cls: "bg-emerald-100 text-emerald-800" },
  LETTER: { label: "Chữ cái", cls: "bg-sky-100 text-sky-800" },
  STORY: { label: "Truyện kể", cls: "bg-violet-100 text-violet-800" },
  HABIT: { label: "Thói quen", cls: "bg-amber-100 text-amber-800" },
};

export function NfcCardsTab() {
  const pushToast = useToastStore((s) => s.push);
  const [cards, setCards] = useState<NfcCardItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [seeding, setSeeding] = useState(false);

  const [uid, setUid] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<NfcCardCategory>("ANIMAL");
  const [promptHint, setPromptHint] = useState("");
  const [sfxId, setSfxId] = useState("star");
  const [creating, setCreating] = useState(false);

  const loadCards = async () => {
    try {
      const res = await apiClient.get<NfcCardItem[]>("/nfc-cards");
      setCards(res.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadCards();
  }, []);

  const handleSeedSamples = async () => {
    setSeeding(true);
    try {
      const res = await apiClient.post<NfcCardItem[]>("/nfc-cards/seed-samples");
      setCards(res.data);
      pushToast("success", "Đã tạo nhanh bộ 4 thẻ mẫu (Con Voi, Chữ A, Quả Táo, Đi Ngủ)!");
    } finally {
      setSeeding(false);
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!uid.trim() || !title.trim()) return;
    setCreating(true);
    try {
      await apiClient.post<NfcCardItem>("/nfc-cards", {
        uid: uid.trim().toUpperCase(),
        title: title.trim(),
        category,
        prompt_hint: promptHint.trim(),
        sfx_id: sfxId || null,
      });
      pushToast("success", `Đã thêm thẻ NFC "${title.trim()}"!`);
      setUid("");
      setTitle("");
      setPromptHint("");
      await loadCards();
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (card: NfcCardItem) => {
    if (!window.confirm(`Xóa thẻ NFC "${card.title}" (${card.uid})?`)) return;
    await apiClient.delete(`/nfc-cards/${card.id}`);
    pushToast("info", "Đã xóa thẻ NFC.");
    setCards((prev) => prev.filter((c) => c.id !== card.id));
  };

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <form onSubmit={handleCreate} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 font-bold text-slate-900">
            <CreditCard className="h-5 w-5 text-indigo-600" />
            Thêm Thẻ học NFC
          </h2>
        </div>
        <p className="text-xs text-slate-500">
          Gán mã UID của thẻ RFID/NFC (PN532 trên I2C <code>GPIO 41/42</code>) để bé quẹt thẻ vào robot là tự động
          phát hiệu ứng &amp; học từ vựng / nghe kể chuyện.
        </p>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700">Mã UID thẻ NFC</label>
          <input
            type="text"
            value={uid}
            onChange={(e) => setUid(e.target.value)}
            placeholder="04:A1:2B:99"
            className="w-full rounded-xl border border-slate-300 px-3 py-2 font-mono text-sm uppercase"
            required
          />
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700">Tên thẻ hiển thị</label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Ví dụ: Bạn Mèo Con (Cat)"
            className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            required
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Chủ đề</label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as NfcCardCategory)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="ANIMAL">ANIMAL (Động vật)</option>
              <option value="LETTER">LETTER (Chữ cái)</option>
              <option value="STORY">STORY (Truyện kể)</option>
              <option value="HABIT">HABIT (Thói quen)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Âm thanh SFX</label>
            <select
              value={sfxId}
              onChange={(e) => setSfxId(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="star">Ngôi sao (star)</option>
              <option value="applause">Vỗ tay (applause)</option>
              <option value="giggle">Tiếng cười (giggle)</option>
              <option value="lullaby">Ru ngủ (lullaby)</option>
              <option value="cat">Tiếng mèo (cat)</option>
              <option value="">Không phát SFX</option>
            </select>
          </div>
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700">Gợi ý tương tác cho AI</label>
          <textarea
            rows={3}
            value={promptHint}
            onChange={(e) => setPromptHint(e.target.value)}
            placeholder="Ví dụ: Dạy bé từ tiếng Anh Cat và mô tả chú mèo thích nằm phơi nắng..."
            className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <button
          type="submit"
          disabled={creating}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          <Plus className="h-4 w-4" />
          {creating ? "Đang lưu..." : "Thêm thẻ NFC"}
        </button>

        <button
          type="button"
          disabled={seeding}
          onClick={() => void handleSeedSamples()}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 py-2.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-60"
        >
          <Sparkles className="h-4 w-4" />
          {seeding ? "Đang tạo..." : "Tạo nhanh 4 thẻ mẫu (Voi, Chữ A, Táo, Đi Ngủ)"}
        </button>
      </form>

      <div className="space-y-3 lg:col-span-2">
        {loading ? (
          <p className="text-sm text-slate-500">Đang tải danh sách thẻ NFC...</p>
        ) : cards.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <p className="text-sm text-slate-600">Gia đình bạn chưa có thẻ học NFC nào.</p>
            <button
              type="button"
              disabled={seeding}
              onClick={() => void handleSeedSamples()}
              className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Sparkles className="h-4 w-4" />
              Tạo ngay bộ 4 thẻ mẫu để test trên Simulator
            </button>
          </div>
        ) : (
          cards.map((card) => {
            const badge = CATEGORY_BADGES[card.category] || CATEGORY_BADGES.ANIMAL;
            return (
              <div key={card.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-bold text-slate-900">{card.title}</h3>
                      <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${badge.cls}`}>
                        {badge.label}
                      </span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                        UID: {card.uid}
                      </span>
                      {card.sfx_id && (
                        <span className="rounded bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                          SFX: {card.sfx_id}
                        </span>
                      )}
                    </div>
                    {card.prompt_hint && <p className="mt-1.5 text-xs text-slate-600">{card.prompt_hint}</p>}
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleDelete(card)}
                    className="rounded-lg border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                    title="Xóa thẻ NFC"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
