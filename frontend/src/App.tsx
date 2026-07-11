import { BrowserRouter, Route, Routes } from "react-router-dom";
import AlertsPage from "./alerts/AlertsPage";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";
import BranchPage from "./branch/BranchPage";
import DemoPage from "./demo/DemoPage";
import InsightsPage from "./insights/InsightsPage";
import { NotificationsProvider, useNotifications } from "./notifications/NotificationsContext";
import PushSubscribeBanner from "./notifications/PushSubscribeBanner";
import ToastHost from "./notifications/ToastHost";
import OverviewPage from "./overview/OverviewPage";
import PlaceholderPage from "./pages/PlaceholderPage";
import Header from "./shell/Header";

function ShellContent() {
  const { badgeCount } = useNotifications();
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <Header alertsCount={badgeCount} />
      <ToastHost />
      <PushSubscribeBanner />
      {/* pt-28 reserves space under the fixed header (title/badge/clock row + tab row) */}
      <main className="px-4 pb-8 pt-28">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/branch" element={<BranchPage />} />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/insights" element={<InsightsPage />} />
          <Route path="/energy" element={<PlaceholderPage label="אנרגיה" />} />
          {/* Plan 7 Task 5: national-manager-only, deliberately NOT in TabNav (spec §4.7) —
              reached via Header's small "פאנל הדגמה" link or direct navigation. */}
          <Route path="/demo" element={<DemoPage />} />
        </Routes>
      </main>
    </div>
  );
}

function Shell() {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <LoginPage />;
  return (
    <NotificationsProvider>
      <ShellContent />
    </NotificationsProvider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Shell />
      </AuthProvider>
    </BrowserRouter>
  );
}
