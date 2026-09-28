import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";
import { BrandingProvider, useBranding } from "./branding/BrandingContext";
import { NotificationsProvider, useNotifications } from "./notifications/NotificationsContext";
import BottomNav from "./shell/BottomNav";
import Header from "./shell/Header";

// Plan 9 Task 4: route-level code-splitting — each top-level screen becomes its own chunk,
// loaded on navigation, so the initial bundle stays under the 500KB warning threshold. The
// app shell (Header/TabNav via Header, auth context, login page) stays eager for instant login.
const InsightsPage = lazy(() => import("./insights/InsightsPage"));
const EnergyPage = lazy(() => import("./energy/EnergyPage"));
const DemoPage = lazy(() => import("./demo/DemoPage"));
const AllowlistPage = lazy(() => import("./admin/AllowlistPage"));
// ICP review 2026-09-08: the audit log was written since Plan 9 and unreadable by a human.
// National-manager-only, same gate as the allowlist screen and as the API itself.
const AuditPage = lazy(() => import("./admin/AuditPage"));
// Manager-only cross-branch work-plan screen (client request) — reached via the Header's
// "תכנית עבודה" link, deliberately not a TabNav tab (the 3-tab set stays intact).
const WorkPlanPage = lazy(() => import("./workplan/WorkPlanPage"));
// Plan 10 Task 7/12: the role-adaptive situation view replaces the three old core screens
// (national overview, branch screen, alerts center) — see the redirects below.
const SituationPage = lazy(() => import("./situation/SituationView"));
// Plan 12 Task 4: self-service allowlisted registration — reachable while logged OUT (see
// `Shell` below, which checks the path before the `!user` gate) as well as logged in.
const SignupPage = lazy(() => import("./signup/SignupPage"));
// Forgot-password flow (email → code → new password) — also reachable while logged OUT (see
// `Shell` below, which checks the path before the `!user` gate) as well as logged in.
const ResetPasswordPage = lazy(() => import("./reset/ResetPasswordPage"));

/**
 * Plan 10 Task 12: `/branch?id=<n>` deep-links (still emitted by `InsightCardView`'s
 * "צפה בסניף" link and any bookmarked URLs) translate to the equivalent situation scope instead
 * of 404ing once `BranchPage` is retired. No id in the URL → land on the role-defaulted
 * situation view, same as a bare `/situation` visit.
 */
function LegacyBranchRedirect() {
  const [searchParams] = useSearchParams();
  const id = searchParams.get("id");
  return <Navigate to={id ? `/situation?scope=${encodeURIComponent(`branch:${id}`)}` : "/situation"} replace />;
}

function RouteLoadingFallback() {
  return (
    <div className="flex justify-center py-16 text-slate-500" role="status">
      טוען…
    </div>
  );
}

function ShellContent() {
  const { badgeCount } = useNotifications();
  // The public demo's data-notice line (h-6) sits above the fixed header, so clear it too.
  const { branding } = useBranding();
  const clearance = branding.data_notice ? "pt-22 md:pt-34" : "pt-16 md:pt-28";
  return (
    <div className="min-h-screen bg-white text-slate-900">
      <Header alertsCount={badgeCount} />
      {/* Client request: alerts now surface as a LIST behind the Header's bell icon, not as
          in-app toast popups or a browser-push opt-in banner — both removed. The live
          `badgeCount` (WebSocket-driven) still feeds the bell's count badge. */}
      {/* Responsive clearance for the fixed header, which is TALLER on desktop (title/badge/clock
          row + tab row → pt-28) than on mobile (brand + hamburger only → pt-16). Mobile also needs
          pb-24 so content clears the fixed BottomNav; desktop has no bottom bar (pb-8). */}
      <main className={`px-4 pb-24 md:pb-8 ${clearance}`}>
        <Suspense fallback={<RouteLoadingFallback />}>
          <Routes>
            {/* Plan 10 Task 12: the situation view is now the primary screen — the three old
                core screens (national overview, branch screen, alerts center) are retired from
                routing and redirect here instead. */}
            <Route path="/" element={<Navigate to="/situation" replace />} />
            <Route path="/branch" element={<LegacyBranchRedirect />} />
            <Route path="/alerts" element={<Navigate to="/situation" replace />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/energy" element={<EnergyPage />} />
            <Route path="/situation" element={<SituationPage />} />
            {/* Plan 7 Task 5: national-manager-only, deliberately NOT in TabNav (spec §4.7) —
                reached via Header's small "פאנל הדגמה" link or direct navigation. */}
            <Route path="/demo" element={<DemoPage />} />
            {/* Manager-only work-plan screen (client request), reached via Header's
                "תכנית עבודה" link — the page itself gates non-manager roles. */}
            <Route path="/work-plan" element={<WorkPlanPage />} />
            {/* Plan 11 Task 6: national-manager-only allowlist admin screen, reached via
                Header's "ניהול הרשאות" link or direct navigation. */}
            <Route path="/admin/allowlist" element={<AllowlistPage />} />
            {/* National-manager-only audit trail; the page itself re-checks the role. */}
            <Route path="/admin/audit" element={<AuditPage />} />
          </Routes>
        </Suspense>
      </main>
      <BottomNav />
    </div>
  );
}

function Shell() {
  const { user, loading } = useAuth();
  const { ready: brandingReady } = useBranding();
  const location = useLocation();
  // Wait for the branding too, so the public demo never flashes the default names first.
  if (loading || !brandingReady) return null;
  // The sign-up and forgot-password flows must be reachable by a logged-OUT visitor, so they're
  // checked before the `!user` gate below rather than being `ShellContent`'s authenticated routes.
  if (location.pathname === "/signup" || location.pathname === "/reset-password") {
    return (
      <Suspense fallback={<RouteLoadingFallback />}>
        {location.pathname === "/signup" ? <SignupPage /> : <ResetPasswordPage />}
      </Suspense>
    );
  }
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
      <BrandingProvider>
        <AuthProvider>
          <Shell />
        </AuthProvider>
      </BrandingProvider>
    </BrowserRouter>
  );
}
