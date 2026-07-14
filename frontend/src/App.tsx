import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";
import { NotificationsProvider, useNotifications } from "./notifications/NotificationsContext";
import PushSubscribeBanner from "./notifications/PushSubscribeBanner";
import ToastHost from "./notifications/ToastHost";
import Header from "./shell/Header";

// Plan 9 Task 4: route-level code-splitting — each top-level screen becomes its own chunk,
// loaded on navigation, so the initial bundle stays under the 500KB warning threshold. The
// app shell (Header/TabNav via Header, auth context, login page) stays eager for instant login.
const OverviewPage = lazy(() => import("./overview/OverviewPage"));
const BranchPage = lazy(() => import("./branch/BranchPage"));
const AlertsPage = lazy(() => import("./alerts/AlertsPage"));
const InsightsPage = lazy(() => import("./insights/InsightsPage"));
const EnergyPage = lazy(() => import("./energy/EnergyPage"));
const DemoPage = lazy(() => import("./demo/DemoPage"));
const AllowlistPage = lazy(() => import("./admin/AllowlistPage"));
// Plan 10 Task 7: the new role-adaptive situation view. T12 retires the three routes above
// (/, /branch, /alerts) once the situation module fully replaces them — kept alongside for now.
const SituationPage = lazy(() => import("./situation/SituationView"));

function RouteLoadingFallback() {
  return (
    <div className="flex justify-center py-16 text-slate-500" role="status">
      טוען…
    </div>
  );
}

function ShellContent() {
  const { badgeCount } = useNotifications();
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <Header alertsCount={badgeCount} />
      <ToastHost />
      <PushSubscribeBanner />
      {/* pt-28 reserves space under the fixed header (title/badge/clock row + tab row) */}
      <main className="px-4 pb-8 pt-28">
        <Suspense fallback={<RouteLoadingFallback />}>
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/branch" element={<BranchPage />} />
            <Route path="/alerts" element={<AlertsPage />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/energy" element={<EnergyPage />} />
            {/* Plan 10 Task 7: role-adaptive situation view (scaffold). T12 retires /, /branch,
                /alerts once VerdictBanner/IssueFeed/ScopeRail/EvidenceDrawer (T8-T11) land. */}
            <Route path="/situation" element={<SituationPage />} />
            {/* Plan 7 Task 5: national-manager-only, deliberately NOT in TabNav (spec §4.7) —
                reached via Header's small "פאנל הדגמה" link or direct navigation. */}
            <Route path="/demo" element={<DemoPage />} />
            {/* Plan 11 Task 6: national-manager-only allowlist admin screen, reached via
                Header's "ניהול הרשאות" link or direct navigation. */}
            <Route path="/admin/allowlist" element={<AllowlistPage />} />
          </Routes>
        </Suspense>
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
