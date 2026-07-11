import { useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { DemoRun, DemoRunStatus } from "../api/types";
import { demoErrorMessage } from "./errorMessages";

const STATUS_LABEL: Record<DemoRunStatus, string> = {
  active: "פעיל",
  recovering: "בהתאוששות",
  completed: "הושלם",
  aborted: "הופסק",
};

const STATUS_CLASS: Record<DemoRunStatus, string> = {
  active: "bg-red-50 text-red-700",
  recovering: "bg-amber-50 text-amber-800",
  completed: "bg-slate-100 text-slate-500",
  aborted: "bg-slate-100 text-slate-500",
};

function formatFactor(factor: number): string {
  return Number.isInteger(factor) ? String(factor) : factor.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
}

interface ActiveRunsListProps {
  runs: DemoRun[];
  onChanged: () => void;
}

/** Section 2 of the demo panel: equipment-scenario runs (gateway outages have their own section,
 * `OutagePanel.tsx` — filtered out here via `equipment_id !== null`, per `GET /api/demo/state`'s
 * documented contract that `runs` includes outage runs too). */
export default function ActiveRunsList({ runs, onChanged }: ActiveRunsListProps) {
  const [abortingId, setAbortingId] = useState<number | null>(null);
  const [rowError, setRowError] = useState<{ id: number; message: string } | null>(null);

  const scenarioRuns = runs.filter((r) => r.equipment_id !== null);

  async function handleAbort(id: number) {
    setAbortingId(id);
    setRowError(null);
    try {
      await apiFetch<DemoRun>(`/api/demo/scenarios/${id}/abort`, { method: "POST" });
      onChanged();
    } catch (err) {
      setRowError({ id, message: err instanceof ApiError ? demoErrorMessage(err) : "שגיאה בעצירת התרחיש" });
    } finally {
      setAbortingId(null);
    }
  }

  return (
    <section aria-label="ריצות פעילות" className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-semibold text-slate-700">ריצות פעילות</h3>
      {scenarioRuns.length === 0 ? (
        <p className="text-sm text-slate-400">אין תרחישים פעילים</p>
      ) : (
        <ul className="space-y-3">
          {scenarioRuns.map((run) => (
            <li key={run.id} data-testid={`demo-run-${run.id}`} className="rounded-lg border border-slate-200 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm">
                  <span className="font-medium text-slate-800">{run.name_he}</span>
                  <span className="text-slate-500"> · {run.branch_name}</span>
                  {run.equipment_label && <span className="text-slate-500"> · {run.equipment_label}</span>}
                  <span className="text-slate-500"> · ×{formatFactor(run.warp_factor)}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_CLASS[run.status]}`}>
                    {STATUS_LABEL[run.status]}
                  </span>
                  {run.status === "active" && (
                    <button
                      type="button"
                      onClick={() => handleAbort(run.id)}
                      disabled={abortingId === run.id}
                      className="rounded-lg border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
                    >
                      עצור
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-2">
                {run.progress_pct === null ? (
                  <span className="text-xs text-slate-400">ללא הגבלה</span>
                ) : (
                  <div className="h-2 w-full rounded-full bg-slate-100" role="progressbar" aria-valuenow={Math.round(run.progress_pct * 100)}>
                    <div
                      className="h-2 rounded-full bg-red-500"
                      style={{ width: `${Math.round(run.progress_pct * 100)}%` }}
                    />
                  </div>
                )}
              </div>

              {rowError?.id === run.id && <p className="mt-1 text-xs text-red-600">{rowError.message}</p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
