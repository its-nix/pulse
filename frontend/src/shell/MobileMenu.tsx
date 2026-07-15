import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { isManagerRole, NATIONAL_MANAGER_ROLE } from "../demo/roles";
import { clockFormatter, useClock } from "./useClock";

const SECURITY_BADGE_TEXT =
  "רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק";

/** Small Hebrew role labels for the drawer header (falls back to the raw role if unmapped). */
const ROLE_LABELS: Record<string, string> = {
  national_manager: "מנהל ארצי",
  regional_manager: "מנהל אזורי",
  technician: "טכנאי",
  executive: "הנהלה",
};

/** Mobile-only (`md:hidden`) hamburger + slide-in drawer. The secondary header items (name, role,
 * logout, national-only admin links, security badge, live clock) that live inline on desktop move
 * here on mobile. RTL → the drawer slides in from the LEFT. */
export default function MobileMenu() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const now = useClock();

  // Close on Escape while the drawer is open.
  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  const close = () => setOpen(false);
  const roleLabel = user?.role ? ROLE_LABELS[user.role] ?? user.role : null;

  return (
    <div className="md:hidden">
      <button
        type="button"
        aria-label="תפריט"
        aria-expanded={open}
        onClick={() => setOpen(true)}
        className="rounded p-1 text-slate-700 hover:bg-slate-100"
      >
        <svg
          width={26}
          height={26}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M4 7h16M4 12h16M4 17h16" />
        </svg>
      </button>

      {open && (
        <>
          {/* Backdrop — click closes. */}
          <div
            className="fixed inset-0 z-30 bg-black/30"
            onClick={close}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="תפריט"
            className="fixed inset-y-0 left-0 z-40 flex w-72 max-w-[80%] flex-col gap-4 overflow-y-auto bg-white px-4 pt-4 pb-24 shadow-xl"
          >
            <div className="flex items-start justify-between">
              <div>
                {user && <p className="font-semibold">{user.display_name}</p>}
                {roleLabel && <p className="text-xs text-slate-500">{roleLabel}</p>}
              </div>
              <button
                type="button"
                aria-label="סגירת תפריט"
                onClick={close}
                className="rounded p-1 text-slate-500 hover:bg-slate-100"
              >
                <svg
                  width={22}
                  height={22}
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1.8}
                  strokeLinecap="round"
                  aria-hidden="true"
                >
                  <path d="M6 6l12 12M18 6 6 18" />
                </svg>
              </button>
            </div>

            <button
              type="button"
              onClick={() => {
                close();
                logout();
              }}
              className="self-start text-sm text-blue-700"
            >
              התנתקות
            </button>

            {/* Manager-only (national OR regional) work-plan entry point (client request). */}
            {isManagerRole(user?.role) && (
              <div className="flex flex-col gap-2 border-t pt-3 text-sm text-slate-600">
                <Link to="/work-plan" onClick={close} className="hover:text-slate-900">
                  תכנית עבודה
                </Link>
              </div>
            )}

            {/* National-manager-only entry points (spec §4.7 / Plan 11 Task 6). */}
            {user?.role === NATIONAL_MANAGER_ROLE && (
              <div className="flex flex-col gap-2 border-t pt-3 text-sm text-slate-600">
                <Link to="/demo" onClick={close} className="hover:text-slate-900">
                  פאנל הדגמה
                </Link>
                <Link to="/admin/allowlist" onClick={close} className="hover:text-slate-900">
                  ניהול הרשאות
                </Link>
              </div>
            )}

            <div className="mt-auto flex flex-col gap-3 border-t pt-3">
              <div className="flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800">
                <span
                  aria-hidden="true"
                  className="h-2.5 w-2.5 shrink-0 rounded-full bg-emerald-500 motion-safe:animate-pulse"
                />
                <span>{SECURITY_BADGE_TEXT}</span>
              </div>
              <time
                dir="ltr"
                aria-label="שעון"
                className="font-mono tabular-nums text-sm text-slate-700"
              >
                {clockFormatter.format(now)}
              </time>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
