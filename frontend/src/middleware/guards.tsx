import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuthStore } from "@/shared/stores/useAuthStore";
import type { UserRole } from "@/shared/types/api";

export function AuthGuard({ children }: { children: ReactNode }) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const location = useLocation();

  if (!accessToken) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  return <>{children}</>;
}

export function RoleGuard({
  allowed,
  children,
  fallback,
}: {
  allowed: UserRole[];
  children: ReactNode;
  fallback?: ReactNode;
}) {
  const user = useAuthStore((s) => s.user);
  if (!user || !allowed.includes(user.role)) {
    return (
      <>
        {fallback ?? (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-800">
            Chức năng này chỉ dành cho tài khoản Quản trị viên (<strong>ADMIN</strong>).
          </div>
        )}
      </>
    );
  }
  return <>{children}</>;
}
