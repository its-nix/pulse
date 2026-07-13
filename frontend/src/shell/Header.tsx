import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { NATIONAL_MANAGER_ROLE } from "../demo/roles";
import TabNav from "./TabNav";

const SECURITY_BADGE_TEXT =
  "רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק";

const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}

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
          <h1 className="text-lg font-bold leading-tight">
            אחזקה חזויה — סניפי בנק הפועלים
          </h1>
          <p className="text-xs text-slate-500">A-Unite · v0.1</p>
        </div>

        <div className="flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
          <span
            aria-hidden="true"
            className="h-2.5 w-2.5 rounded-full bg-emerald-500 motion-safe:animate-pulse"
          />
          <span>{SECURITY_BADGE_TEXT}</span>
        </div>

        <div className="flex items-center gap-4 text-sm">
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
      </div>

      <TabNav alertsCount={alertsCount} />
    </header>
  );
}
