import { useEffect, useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { BranchListItem, DemoBranchRef, DemoRun } from "../api/types";
import { demoErrorMessage } from "./errorMessages";

interface OutagePanelProps {
  branches: BranchListItem[];
  outageBranches: DemoBranchRef[];
  onChanged: () => void;
}

/** Section 3 of the demo panel: gateway outage — trigger + restore-per-branch. */
export default function OutagePanel({ branches, outageBranches, onChanged }: OutagePanelProps) {
  const [branchId, setBranchId] = useState<number | "">("");
  const [triggering, setTriggering] = useState(false);
  const [restoringId, setRestoringId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (branchId === "" && branches.length > 0) setBranchId(branches[0].id);
  }, [branches, branchId]);

  async function handleTrigger() {
    if (branchId === "") return;
    setTriggering(true);
    setError(null);
    try {
      await apiFetch<DemoRun>("/api/demo/outage", {
        method: "POST",
        body: JSON.stringify({ branch_id: Number(branchId) }),
      });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? demoErrorMessage(err) : "שגיאה בניתוק הסניף");
    } finally {
      setTriggering(false);
    }
  }

  async function handleRestore(id: number) {
    setRestoringId(id);
    setError(null);
    try {
      await apiFetch<DemoRun>(`/api/demo/outage/${id}/restore`, { method: "POST" });
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? demoErrorMessage(err) : "שגיאה בשחזור הסניף");
    } finally {
      setRestoringId(null);
    }
  }

  return (
    <section aria-label="ניתוק תקשורת סניף" className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-semibold text-slate-700">ניתוק תקשורת סניף</h3>

      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">סניף</span>
          <select
            value={branchId}
            onChange={(e) => setBranchId(e.target.value ? Number(e.target.value) : "")}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            {branches.length === 0 && <option value="">טוען סניפים...</option>}
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={handleTrigger}
          disabled={triggering || branchId === ""}
          className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
        >
          {triggering ? "מנתק..." : "נתק סניף"}
        </button>
      </div>

      {error && <p className="text-xs text-red-600">{error}</p>}

      {outageBranches.length === 0 ? (
        <p className="text-sm text-slate-400">אין סניפים מנותקים</p>
      ) : (
        <ul className="space-y-2">
          {outageBranches.map((b) => (
            <li key={b.id} className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-2 text-sm">
              <span>{b.name}</span>
              <button
                type="button"
                onClick={() => handleRestore(b.id)}
                disabled={restoringId === b.id}
                className="rounded-lg border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
              >
                שחזר
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
