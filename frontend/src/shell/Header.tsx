import { useState } from "react";
import { Link } from "react-router-dom";
import auniteLogo from "../assets/aunite-logo.png";
import { useAuth } from "../auth/AuthContext";
import { useBranding } from "../branding/BrandingContext";
import { isManagerRole, NATIONAL_MANAGER_ROLE } from "../demo/roles";
import AlertsBell from "./AlertsBell";
import IsolationDetail from "./IsolationDetail";
import MobileMenu from "./MobileMenu";
import TabNav from "./TabNav";
import { clockFormatter, useClock } from "./useClock";

const SECURITY_BADGE_TEXT =
  "רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק";

interface HeaderProps {
  /** Open-alert count, passed through to the alerts tab badge. Defaults to 0. */
  alertsCount?: number;
}

export default function Header({ alertsCount = 0 }: HeaderProps) {
  const { user, logout } = useAuth();
  const { branding } = useBranding();
  const now = useClock();
  // ICP review 2026-09-08: all three buyer personas flagged this badge as an unverifiable
  // standing claim. It stays (the PRD mandates it) but now leads to its own scope.
  const [isolationOpen, setIsolationOpen] = useState(false);

  return (
    <header className="fixed inset-x-0 top-0 z-20 border-b bg-white shadow-sm">
      {/* Public demo instance: one line saying all data is simulated (`settings.brand_data_notice`).
          Fixed height (h-6) so `ShellContent` can clear it exactly. */}
      {branding.data_notice && (
        <p
          role="note"
          className="flex h-6 items-center justify-center border-b border-amber-200 bg-amber-50 px-4 text-xs text-amber-900"
        >
          {branding.data_notice}
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2">
        <div className="flex items-center gap-3">
          {branding.partner_logo && (
            <img
              src={auniteLogo}
              alt="A.Unite Consulting"
              className="h-9 w-auto shrink-0 md:h-11"
            />
          )}
          <div>
            <h1 className="text-base font-bold leading-tight md:text-lg">{branding.product_name}</h1>
            <p className="hidden text-xs text-slate-500 sm:block">
              ניטור חכם של מערכות הסניף · {branding.org_name}
            </p>
          </div>
        </div>

        <button
          type="button"
          data-testid="isolation-badge"
          onClick={() => setIsolationOpen(true)}
          aria-haspopup="dialog"
          className="hidden items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800 hover:bg-emerald-100 md:flex"
        >
          <span
            aria-hidden="true"
            className="h-2.5 w-2.5 rounded-full bg-emerald-500 motion-safe:animate-pulse"
          />
          <span>{SECURITY_BADGE_TEXT}</span>
          <span aria-hidden="true" className="text-emerald-600">&#9432;</span>
        </button>

        <div className="hidden items-center gap-4 text-sm md:flex">
          <time dir="ltr" aria-label="שעון" className="font-mono tabular-nums text-slate-700">
            {clockFormatter.format(now)}
          </time>
          {user && <span>{user.display_name}</span>}
          <button onClick={logout} className="text-blue-700">
            התנתקות
          </button>
          {/* Client request: manager-only (national OR regional) entry point to the dedicated
              cross-branch work-plan screen. Broader audience than the national-only links below,
              so it carries its own manager-role check. */}
          {isManagerRole(user?.role) && (
            <Link to="/work-plan" className="text-xs text-slate-400 hover:text-slate-600">
              תכנית עבודה
            </Link>
          )}
          {/* Plan 7 Task 5 (spec §4.7): subtle, national-manager-only entry point to `/demo` —
              deliberately not a TabNav tab. */}
          {user?.role === NATIONAL_MANAGER_ROLE && (
            <Link to="/demo" className="text-xs text-slate-400 hover:text-slate-600">
              פאנל הדגמה
            </Link>
          )}
          {/* Plan 11 Task 6: subtle, national-manager-only entry point to the allowlist admin
              screen — same pattern as the demo panel link above. */}
          {user?.role === NATIONAL_MANAGER_ROLE && (
            <Link to="/admin/allowlist" className="text-xs text-slate-400 hover:text-slate-600">
              ניהול הרשאות
            </Link>
          )}
          {/* ICP review 2026-09-08: the audit trail needed a way in. Same national-only gate as
              the two links above. */}
          {user?.role === NATIONAL_MANAGER_ROLE && (
            <Link to="/admin/audit" className="text-xs text-slate-400 hover:text-slate-600">
              יומן ביקורת
            </Link>
          )}
        </div>

        {/* Alerts bell (both breakpoints) + mobile-only hamburger, grouped at the row end
            (left in RTL). On desktop only the bell shows here; on mobile the bell sits next to
            the hamburger. The bell's badge reuses the same WS-driven `alertsCount`. */}
        <div className="flex items-center gap-1">
          <AlertsBell alertsCount={alertsCount} />
          <MobileMenu />
        </div>
      </div>

      <TabNav alertsCount={alertsCount} />
      <IsolationDetail open={isolationOpen} onClose={() => setIsolationOpen(false)} />
    </header>
  );
}
