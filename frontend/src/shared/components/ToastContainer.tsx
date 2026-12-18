import { AlertCircle, CheckCircle2, Info, TriangleAlert, X } from "lucide-react";
import { useToastStore, type ToastKind } from "@/shared/stores/useToastStore";

const STYLES: Record<ToastKind, string> = {
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  error: "border-rose-200 bg-rose-50 text-rose-900",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  info: "border-indigo-200 bg-indigo-50 text-indigo-900",
};

function ToastIcon({ kind }: { kind: ToastKind }) {
  if (kind === "success") return <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />;
  if (kind === "error") return <AlertCircle className="h-5 w-5 text-rose-600 shrink-0" />;
  if (kind === "warning") return <TriangleAlert className="h-5 w-5 text-amber-600 shrink-0" />;
  return <Info className="h-5 w-5 text-indigo-600 shrink-0" />;
}

export function ToastContainer() {
  const toasts = useToastStore((s) => s.toasts);
  const remove = useToastStore((s) => s.remove);

  if (toasts.length === 0) return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`flex items-start gap-3 rounded-xl border p-3.5 shadow-lg transition-all ${STYLES[t.kind]}`}
        >
          <ToastIcon kind={t.kind} />
          <div className="min-w-0 flex-1 text-sm">
            {t.title && <p className="font-semibold text-xs uppercase tracking-wide opacity-80">{t.title}</p>}
            <p className="leading-snug">{t.message}</p>
          </div>
          <button
            type="button"
            onClick={() => remove(t.id)}
            className="rounded-lg p-1 opacity-60 hover:bg-black/5 hover:opacity-100"
            aria-label="Đóng thông báo"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
