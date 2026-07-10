import { Link } from "react-router-dom";
import type { AlertSeverity, RecentAlert } from "../api/types";
import { relativeTimeHe } from "../lib/time";

const SEVERITY_DOT_CLASS: Record<AlertSeverity, string> = {
  critical: "bg-red-600",
  warning: "bg-orange-500",
  info: "bg-slate-400",
};

/** PRD §3.3 recent alerts feed (Plan 5 Task 4/8): latest open alerts, links to the alerts center. */
export default function RecentAlerts({ alerts }: { alerts: RecentAlert[] }) {
  const now = new Date();
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold text-slate-700">התראות אחרונות</h3>
      {alerts.length === 0 ? (
        <p className="text-sm text-slate-500">אין התראות פתוחות</p>
      ) : (
        <ul className="space-y-2">
          {alerts.map((alert) => (
            <li key={alert.id}>
              <Link
                to="/alerts"
                className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-3 text-sm hover:bg-slate-50"
              >
                <span
                  aria-hidden="true"
                  className={`h-2 w-2 shrink-0 rounded-full ${SEVERITY_DOT_CLASS[alert.severity]}`}
                />
                <span className="flex-1 font-medium text-slate-900">{alert.title}</span>
                <span className="text-xs text-slate-500">{alert.branch_name}</span>
                <span className="text-xs text-slate-400">{relativeTimeHe(alert.opened_at, now)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
