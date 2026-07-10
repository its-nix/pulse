import { useEffect, useState } from "react";
import type { AlertItem, AlertSeverity } from "../api/types";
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
}

/** One alert card in the alerts center (Plan 5 Task 8, PRD §5.1). */
export default function AlertCard({ alert, canAck, onAck }: AlertCardProps) {
  const [acking, setAcking] = useState(false);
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
    </div>
  );
}
