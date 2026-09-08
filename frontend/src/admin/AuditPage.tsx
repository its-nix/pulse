import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { AuditEntry, AuditListOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { NATIONAL_MANAGER_ROLE } from "../demo/roles";

/**
 * The audit trail, made readable (ICP review 2026-09-08).
 *
 * The `audit_log` table has been written since Plan 9 and no human could read it. Two of the
 * three buyer personas asked for this same screen from opposite directions: the facilities
 * buyer, because Israeli law puts the maintenance obligations on the owner and presumes an
 * officer breached their duty when the corporation offends, so a retained record of who was told
 * what and when is evidence of diligence; and the bank's security reviewer, because Directive
 * 364 §61.7 requires an access-restricted, retained audit trail and anticipates a clause to
 * transmit those logs to the bank.
 *
 * National-manager only, matching the API's own gate — the log is fleet-wide and deliberately
 * not region-scoped, so exposing it to a regional manager would be a scope leak.
 */

const PAGE_SIZE = 100;

const dateFormatter = new Intl.DateTimeFormat("he-IL", {
  dateStyle: "short",
  timeStyle: "medium",
  timeZone: "Asia/Jerusalem",
});

const numberFormatter = new Intl.NumberFormat("he-IL");

/** Hebrew labels for the actions the app audits today. An action with no entry here renders its
 * raw key rather than being hidden — a log that silently drops rows it does not recognise is
 * exactly the kind of log nobody should trust. */
const ACTION_LABEL_HE: Record<string, string> = {
  login_success: "כניסה מוצלחת",
  login_failed: "כניסה נכשלה",
  logout: "יציאה",
  threshold_update: "עדכון סף",
  "threshold.update": "עדכון סף",
  alert_mute: "השתקת ציוד",
  "alert.mute": "השתקת ציוד",
  allowlist_add: "הוספה לרשימת מורשים",
  allowlist_revoke: "ביטול הרשאה",
  password_reset: "איפוס סיסמה",
  signup: "הרשמה",
};

function actionLabel(action: string): string {
  return ACTION_LABEL_HE[action] ?? action;
}

/** Details are an open JSONB blob whose keys differ per action, so they are rendered as compact
 * `key=value` pairs rather than forced into columns that would be sparse and would change shape
 * every time a new audited action lands. */
function formatDetails(details: Record<string, unknown>): string {
  const entries = Object.entries(details);
  if (entries.length === 0) return "—";
  return entries.map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ");
}

export default function AuditPage() {
  const { user } = useAuth();
  const isNational = user?.role === NATIONAL_MANAGER_ROLE;

  const [data, setData] = useState<AuditListOut | null>(null);
  const [actions, setActions] = useState<string[]>([]);
  const [actionFilter, setActionFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);

  const query = useCallback(
    (extra: Record<string, string> = {}) => {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset), ...extra });
      if (actionFilter) params.set("action", actionFilter);
      return params.toString();
    },
    [actionFilter, offset],
  );

  useEffect(() => {
    if (!isNational) return;
    let cancelled = false;
    setLoading(true);
    apiFetch<AuditListOut>(`/api/audit?${query()}`)
      .then((result) => {
        if (cancelled) return;
        setData(result);
        setError(false);
      })
      .catch(() => !cancelled && setError(true))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [isNational, query]);

  useEffect(() => {
    if (!isNational) return;
    apiFetch<string[]>("/api/audit/actions")
      .then(setActions)
      .catch(() => setActions([]));
  }, [isNational]);

  if (!isNational) {
    return (
      <p className="py-16 text-center text-slate-500">אין לך הרשאה לצפות ביומן הביקורת.</p>
    );
  }

  const total = data?.total ?? 0;
  const shown = data?.entries.length ?? 0;
  const hasPrev = offset > 0;
  const hasNext = offset + shown < total;

  // A plain link, not a fetch-and-blob: the session cookie rides along automatically, the
  // browser handles the save dialog, and the file never passes through JS memory.
  const exportHref = `/api/audit/export.csv${actionFilter ? `?action=${encodeURIComponent(actionFilter)}` : ""}`;

  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">יומן ביקורת</h1>
          <p className="mt-1 text-sm text-slate-600">
            רישום בלתי ניתן לשינוי של פעולות במערכת — מי עשה מה ומתי. ניתן לייצוא לוועדת ביקורת.
          </p>
        </div>
        <a
          href={exportHref}
          data-testid="audit-export"
          className="rounded-lg bg-slate-800 px-3 py-2 text-sm font-medium text-white hover:bg-slate-900"
        >
          ייצוא ל-CSV
        </a>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <label className="text-sm text-slate-600">
          סינון לפי פעולה
          <select
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setOffset(0);
            }}
            className="mr-2 rounded-lg border border-slate-300 px-2 py-1 text-sm"
          >
            <option value="">הכל</option>
            {actions.map((a) => (
              <option key={a} value={a}>
                {actionLabel(a)}
              </option>
            ))}
          </select>
        </label>

        {/* Says how much is NOT on screen. A truncated audit view that does not admit it is
            worse than no audit view. */}
        <p data-testid="audit-count" className="text-sm text-slate-500">
          מוצגות {numberFormatter.format(shown)} מתוך {numberFormatter.format(total)} רשומות
        </p>
      </div>

      {error && <p className="py-8 text-center text-red-600">שגיאה בטעינת יומן הביקורת.</p>}
      {loading && !error && <p className="py-8 text-center text-slate-500">טוען…</p>}

      {!loading && !error && shown === 0 && (
        <p className="py-8 text-center text-slate-500">אין רשומות התואמות את הסינון.</p>
      )}

      {!loading && !error && shown > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-start text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="px-3 py-2 text-start font-medium">מזהה</th>
                <th className="px-3 py-2 text-start font-medium">זמן</th>
                <th className="px-3 py-2 text-start font-medium">מבצע</th>
                <th className="px-3 py-2 text-start font-medium">פעולה</th>
                <th className="px-3 py-2 text-start font-medium">ישות</th>
                <th className="px-3 py-2 text-start font-medium">פרטים</th>
              </tr>
            </thead>
            <tbody>
              {data?.entries.map((entry: AuditEntry) => (
                <tr key={entry.id} data-testid={`audit-row-${entry.id}`} className="border-b border-slate-100">
                  <td className="px-3 py-2 font-mono text-xs text-slate-400">{entry.id}</td>
                  <td className="px-3 py-2 whitespace-nowrap text-slate-700">
                    {dateFormatter.format(new Date(entry.ts))}
                  </td>
                  {/* A null actor is the system, not an unknown — showing it as such is itself
                      an audit answer. */}
                  <td className="px-3 py-2 text-slate-700">
                    {entry.actor ?? <span className="text-slate-400">מערכת</span>}
                  </td>
                  <td className="px-3 py-2 font-medium text-slate-900">{actionLabel(entry.action)}</td>
                  <td className="px-3 py-2 text-slate-600">{entry.entity ?? "—"}</td>
                  <td className="px-3 py-2 font-mono text-xs text-slate-500">{formatDetails(entry.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(hasPrev || hasNext) && (
        <div className="mt-3 flex items-center justify-between">
          <button
            type="button"
            disabled={!hasPrev}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
          >
            הקודם
          </button>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => setOffset(offset + PAGE_SIZE)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
          >
            הבא
          </button>
        </div>
      )}
    </div>
  );
}
