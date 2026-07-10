import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiFetch } from "../../api/client";
import type { WorkOrderOut, WorkOrderStatus, WorkOrderType, WorkPlanOrder } from "../../api/types";
import ExecutionNotesDialog from "./ExecutionNotesDialog";

const STATUS_LABEL: Record<WorkOrderStatus, string> = {
  planned: "מתוכנן",
  in_progress: "בביצוע כעת",
  done: "בוצע",
};

// PRD table 5: מתוכנן (gray) | בביצוע כעת (blue, ● indicator) | בוצע (green).
const STATUS_PILL_CLASS: Record<WorkOrderStatus, string> = {
  planned: "bg-slate-100 text-slate-600",
  in_progress: "bg-blue-50 text-blue-800",
  done: "bg-emerald-50 text-emerald-800",
};

const TYPE_LABEL: Record<WorkOrderType, string> = {
  preventive: "מונע",
  inspection: "בדיקה",
  ai: "יזום — חיזוי AI",
};

// PRD table 5: מונע = gold-brown (approximated with the amber-800 family — Tailwind has no
// literal "gold-brown" token; amber reads as brass/gold, -800 text keeps it brown-leaning and
// legible on the amber-50 chip background) | בדיקה = blue | יזום/AI = red.
const TYPE_TAG_CLASS: Record<WorkOrderType, string> = {
  preventive: "bg-amber-50 text-amber-800",
  inspection: "bg-blue-50 text-blue-700",
  ai: "bg-red-50 text-red-700",
};

const savingsFormatter = new Intl.NumberFormat("he-IL");

/** `"15:00:00"` -> `"15:00"`. */
function formatTime(hms: string): string {
  return hms.slice(0, 5);
}

interface WorkCardProps {
  order: WorkPlanOrder;
  /** Called after a successful status PATCH so the parent module can refetch the day's plan. */
  onUpdated: () => void;
}

/**
 * PRD §4.3 table 5 work card: status/type pills, time window, assignee(+supervisor), execution
 * notes on completed works, AI-origin alert link + realized savings. Technician/manager status
 * controls only render when the server says `can_update` (role + assignment already resolved
 * server-side — Plan 6 Task 3's binding decision, see task-3-report.md).
 */
export default function WorkCard({ order, onUpdated }: WorkCardProps) {
  const [showNotes, setShowNotes] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function patchStatus(body: { status: WorkOrderStatus; execution_notes?: string }) {
    setBusy(true);
    setError(null);
    try {
      await apiFetch<WorkOrderOut>(`/api/work-orders/${order.id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      setShowNotes(false);
      onUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "שגיאה בעדכון העבודה");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      data-testid={`work-card-${order.id}`}
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_PILL_CLASS[order.status]}`}
        >
          {order.status === "in_progress" && (
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 rounded-full bg-blue-600 motion-safe:animate-pulse"
            />
          )}
          {STATUS_LABEL[order.status]}
        </span>
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${TYPE_TAG_CLASS[order.type]}`}>
          {TYPE_LABEL[order.type]}
        </span>
        {order.type === "ai" && order.alert_id !== null && order.alert_title && (
          <Link
            to="/alerts"
            className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600 hover:text-slate-900"
          >
            {order.alert_title}
          </Link>
        )}
      </div>

      <p className="mt-2 text-sm text-slate-700">
        {formatTime(order.window_start)}–{formatTime(order.window_end)} · ~{order.duration_est_min}
        ד&apos;
      </p>

      <p className="mt-1 text-sm text-slate-600">
        מבצע: {order.assignee_name}
        {order.supervisor && <> · מפקח: {order.supervisor}</>}
      </p>

      {order.status === "done" && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          <p className="font-medium text-slate-800">תיעוד ביצוע</p>
          <p>{order.execution_notes}</p>
        </div>
      )}

      {order.type === "ai" && order.status === "done" && order.savings_ils !== null && (
        <p className="mt-2 text-sm font-medium text-emerald-700">
          חיסכון מוערך ₪{savingsFormatter.format(order.savings_ils)}
        </p>
      )}

      {error && !showNotes && <p className="mt-2 text-xs text-red-600">{error}</p>}

      {order.can_update && order.status !== "done" && (
        <div className="mt-3">
          {order.status === "planned" && (
            <button
              type="button"
              onClick={() => patchStatus({ status: "in_progress" })}
              disabled={busy}
              className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              התחל ביצוע
            </button>
          )}
          {order.status === "in_progress" && !showNotes && (
            <button
              type="button"
              onClick={() => setShowNotes(true)}
              disabled={busy}
              className="rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              סיים עבודה
            </button>
          )}
          {order.status === "in_progress" && showNotes && (
            <ExecutionNotesDialog
              busy={busy}
              error={error}
              onCancel={() => {
                setShowNotes(false);
                setError(null);
              }}
              onSubmit={(notes) => patchStatus({ status: "done", execution_notes: notes })}
            />
          )}
        </div>
      )}
    </div>
  );
}
