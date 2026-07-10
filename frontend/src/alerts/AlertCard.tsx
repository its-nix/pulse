import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import type { AlertItem, AlertSeverity, AlertStatus } from "../api/types";
import { relativeTimeHe } from "../lib/time";
import { SYSTEM_LABEL } from "../overview/band";

const SEVERITY_DOT_CLASS: Record<AlertSeverity, string> = {
  critical: "bg-red-600",
  warning: "bg-orange-500",
  info: "bg-slate-400",
};

const SEVERITY_LABEL: Record<AlertSeverity, string> = {
  critical: "קריטי",
  warning: "אזהרה",
  info: "מידע",
};

/** PRD table 6 lifecycle badge label per `AlertStatus`. */
const LIFECYCLE_LABEL: Record<AlertStatus, string> = {
  open: "פתוחה",
  service_call_created: "קריאה נפתחה (משויכת)",
  closed: "סגורה",
};

// service_call_created = blue, closed = gray (fixed regardless of severity); open = red/orange
// per severity (mirrors SEVERITY_DOT_CLASS's own critical/warning split; info falls back to gray
// since it practically never reaches "open" long enough to matter, but is covered defensively).
const OPEN_BADGE_CLASS: Record<AlertSeverity, string> = {
  critical: "bg-red-50 text-red-700",
  warning: "bg-orange-50 text-orange-700",
  info: "bg-slate-100 text-slate-600",
};
const SERVICE_CALL_BADGE_CLASS = "bg-blue-50 text-blue-800";
const CLOSED_BADGE_CLASS = "bg-slate-100 text-slate-500";

const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
});

interface AlertCardProps {
  alert: AlertItem;
  /** Whether the current user's role may acknowledge alerts (false for `executive`, PRD §5.1). */
  canAck: boolean;
  onAck: () => void | Promise<void>;
  /** Whether the current user's role may open a service call (national/regional only). */
  canOpenServiceCall: boolean;
  /** Performs the `POST /api/alerts/{id}/service-call` call; throws (ApiError) on failure. */
  onServiceCall: () => void | Promise<void>;
}

/** One alert card in the alerts center (Plan 5 Task 8, PRD §5.1). */
export default function AlertCard({
  alert,
  canAck,
  onAck,
  canOpenServiceCall,
  onServiceCall,
}: AlertCardProps) {
  const [acking, setAcking] = useState(false);
  const [openingServiceCall, setOpeningServiceCall] = useState(false);
  const [serviceCallError, setServiceCallError] = useState<string | null>(null);
  // Ticks so the relative-time context line stays current for cards left open a while.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(id);
  }, []);

  async function handleAck() {
    setAcking(true);
    try {
      await onAck();
    } finally {
      setAcking(false);
    }
  }

  // PRD table 6: alert card button that creates the service-call work order. Handles its own
  // error state (409 "alert already handled" etc.) so a failure just leaves the card in place
  // with the API's own detail message rather than crashing or silently doing nothing.
  async function handleServiceCall() {
    setOpeningServiceCall(true);
    setServiceCallError(null);
    try {
      await onServiceCall();
    } catch (err) {
      setServiceCallError(err instanceof ApiError ? err.detail : "שגיאה בפתיחת קריאת שירות");
    } finally {
      setOpeningServiceCall(false);
    }
  }

  return (
    <div
      data-testid={`alert-card-${alert.id}`}
      className={`rounded-xl border bg-white p-4 shadow-sm ${
        alert.is_new ? "border-red-300 ring-2 ring-red-400" : "border-slate-200"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2">
          <span
            aria-hidden="true"
            className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${SEVERITY_DOT_CLASS[alert.severity]} ${
              alert.severity === "critical" ? "motion-safe:animate-pulse" : ""
            }`}
          />
          <div>
            <p className="text-xs text-slate-500">
              {alert.branch_name} · {SYSTEM_LABEL[alert.system] ?? alert.system} ·{" "}
              {alert.equipment_label} · {relativeTimeHe(alert.opened_at, now)}
            </p>
            <p className="mt-1 font-bold text-slate-900">{alert.title}</p>
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <span
            data-testid={`lifecycle-badge-${alert.id}`}
            className={`rounded-full px-2 py-0.5 text-xs font-medium ${
              alert.status === "open"
                ? OPEN_BADGE_CLASS[alert.severity]
                : alert.status === "service_call_created"
                  ? SERVICE_CALL_BADGE_CLASS
                  : CLOSED_BADGE_CLASS
            }`}
          >
            {LIFECYCLE_LABEL[alert.status]}
          </span>
          {alert.is_new && (
            <span className="rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-700">
              התקבלה כעת
            </span>
          )}
          {alert.repeat_count > 1 && (
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
              חזרה ×{alert.repeat_count}
            </span>
          )}
        </div>
      </div>

      {alert.explanation && <p className="mt-3 text-sm text-slate-700">{alert.explanation}</p>}

      {alert.recommended_action && (
        <div className="mt-2 rounded-lg bg-blue-50 p-3 text-sm text-blue-900">
          <p className="font-medium">פעולה מומלצת</p>
          <p>{alert.recommended_action}</p>
        </div>
      )}

      <div className="mt-3 flex items-center justify-between">
        <span className="text-xs text-slate-400">{SEVERITY_LABEL[alert.severity]}</span>
        {alert.acknowledged_at ? (
          <span className="text-xs text-emerald-700">
            טופל · {clockFormatter.format(new Date(alert.acknowledged_at))}
          </span>
        ) : (
          canAck && (
            <button
              type="button"
              onClick={handleAck}
              disabled={acking}
              className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
            >
              אשר טיפול
            </button>
          )
        )}
      </div>

      {canOpenServiceCall && alert.status === "open" && (
        <div className="mt-3 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleServiceCall}
            disabled={openingServiceCall}
            className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            פתח קריאת שירות
          </button>
          {serviceCallError && <span className="text-xs text-red-600">{serviceCallError}</span>}
        </div>
      )}

      {alert.status === "service_call_created" && (
        <p className="mt-3 text-xs text-blue-700">
          נוצרה עבודה בתוכנית העבודות ·{" "}
          <Link to={`/branch?id=${alert.branch_id}`} className="underline hover:text-blue-900">
            צפה בתוכנית העבודות
          </Link>
        </p>
      )}
    </div>
  );
}
