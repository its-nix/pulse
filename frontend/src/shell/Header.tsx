import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { NATIONAL_MANAGER_ROLE } from "../demo/roles";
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
  const now = useClock();

  return (
    <header className="fixed inset-x-0 top-0 z-20 border-b bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold leading-tight md:text-lg">
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              width="18"
              height="18"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="shrink-0 text-red-600"
            >
              <path d="M4 21V6l7-3v18" />
              <path d="M11 8h8a1 1 0 0 1 1 1v12" />
              <path d="M2 21h20" />
              <path d="M7 7v.01M7 11v.01M7 15v.01M15 12v.01M15 16v.01" />
            </svg>
            בניין חכם
          </h1>
          <p className="text-xs text-slate-500">
            ניטור חכם של מערכות הסניף · בנק הפועלים
          </p>
        </div>

        <div className="hidden items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800 md:flex">
          <span
            aria-hidden="true"
            className="h-2.5 w-2.5 rounded-full bg-emerald-500 motion-safe:animate-pulse"
          />
          <span>{SECURITY_BADGE_TEXT}</span>
        </div>

        <div className="hidden items-center gap-4 text-sm md:flex">
          <time dir="ltr" aria-label="שעון" className="font-mono tabular-nums text-slate-700">
            {clockFormatter.format(now)}
          </time>
          {user && <span>{user.display_name}</span>}
          <button onClick={logout} className="text-blue-700">
            התנתקות
          </button>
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
        </div>

        {/* Mobile-only hamburger (md:hidden) — sits at the row end (left in RTL). */}
        <MobileMenu />
      </div>

      <TabNav alertsCount={alertsCount} />
    </header>
  );
}
