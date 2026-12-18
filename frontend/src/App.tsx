import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { LoginPage } from "@/features/auth/LoginPage";
import { RegisterPage } from "@/features/auth/RegisterPage";
import { ChildrenPage } from "@/features/children/ChildrenPage";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { DevicesPage } from "@/features/devices/DevicesPage";
import { ParentMonitorPage } from "@/features/parent-monitor/ParentMonitorPage";
import { ReportsPage } from "@/features/reports/ReportsPage";
import { SafetyPage } from "@/features/safety/SafetyPage";
import { SimulatorPage } from "@/features/simulator/SimulatorPage";
import { AuthGuard } from "@/middleware/guards";
import { AppLayout } from "@/shared/components/AppLayout";
import { ToastContainer } from "@/shared/components/ToastContainer";

export function App() {
  return (
    <BrowserRouter>
      <ToastContainer />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />

        <Route
          element={
            <AuthGuard>
              <AppLayout />
            </AuthGuard>
          }
        >
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/monitor" element={<ParentMonitorPage />} />
          <Route path="/children" element={<ChildrenPage />} />
          <Route path="/safety" element={<SafetyPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/devices/flasher" element={<DevicesPage />} />
          <Route path="/simulator" element={<SimulatorPage />} />
        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
