import { useState } from "react";
import type { BranchListItem, Discipline, Insight, InsightConvertMode, InsightConvertRequest } from "../api/types";
import { CATEGORIES_REQUIRING_DISCIPLINE, DISCIPLINE_LABELS, DISCIPLINE_OPTIONS } from "./disciplineLabels";

interface ConvertDialogProps {
  insight: Insight;
  branches: BranchListItem[] | null;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onSubmit: (body: InsightConvertRequest) => void | Promise<void>;
}

const MODE_LABEL: Record<InsightConvertMode, string> = {
  planned: "עבודה מתוכננת",
  service_call: "קריאת שירות",
};

/**
 * PRD §7 convert-to-action dialog: choose planned-work vs service-call. A fleet-wide card
 * (`insight.branch_id === null`) requires a branch pick (backend 422 `branch_id_required`
 * otherwise — enforced client-side too via the disabled submit button, per
 * `task-2-report.md`'s branch-resolution rule). A category needing a discipline
 * (`contractor_management`/`budget_forecast`, see `disciplineLabels.ts`) shows a discipline
 * select, also required before submit is enabled.
 */
export default function ConvertDialog({ insight, branches, busy, error, onCancel, onSubmit }: ConvertDialogProps) {
  const [mode, setMode] = useState<InsightConvertMode>("planned");
  const [branchId, setBranchId] = useState<number | "">("");
  const [discipline, setDiscipline] = useState<Discipline | "">("");

  const needsBranch = insight.branch_id === null;
  const needsDiscipline = CATEGORIES_REQUIRING_DISCIPLINE.has(insight.category);
  const canSubmit = (!needsBranch || branchId !== "") && (!needsDiscipline || discipline !== "");

  function handleSubmit() {
    if (!canSubmit) return;
    const body: InsightConvertRequest = { mode };
    if (needsBranch && branchId !== "") body.branch_id = branchId;
    if (needsDiscipline && discipline !== "") body.discipline = discipline;
    onSubmit(body);
  }

  return (
    <div
      role="dialog"
      aria-label="המרה לעבודה"
      className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3"
    >
      <p className="text-sm font-medium text-slate-700">סוג הפעולה</p>
      <div role="radiogroup" aria-label="סוג הפעולה" className="mt-1 flex gap-2">
        {(Object.keys(MODE_LABEL) as InsightConvertMode[]).map((m) => (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={mode === m}
            onClick={() => setMode(m)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ${
              mode === m ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            {MODE_LABEL[m]}
          </button>
        ))}
      </div>

      {needsBranch && (
        <div className="mt-3">
          <label htmlFor="convert-branch" className="text-sm font-medium text-slate-700">
            בחר סניף
          </label>
          <select
            id="convert-branch"
            value={branchId}
            onChange={(e) => setBranchId(e.target.value === "" ? "" : Number(e.target.value))}
            className="mt-1 block w-full rounded-lg border border-slate-300 p-2 text-sm"
          >
            <option value="">בחר סניף…</option>
            {(branches ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {needsDiscipline && (
        <div className="mt-3">
          <label htmlFor="convert-discipline" className="text-sm font-medium text-slate-700">
            תחום
          </label>
          <select
            id="convert-discipline"
            value={discipline}
            onChange={(e) => setDiscipline(e.target.value as Discipline)}
            className="mt-1 block w-full rounded-lg border border-slate-300 p-2 text-sm"
          >
            <option value="">בחר תחום…</option>
            {DISCIPLINE_OPTIONS.map((d) => (
              <option key={d} value={d}>
                {DISCIPLINE_LABELS[d]}
              </option>
            ))}
          </select>
        </div>
      )}

      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}

      <div className="mt-3 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          ביטול
        </button>
        <button
          type="button"
          onClick={handleSubmit}
          disabled={busy || !canSubmit}
          className="rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
        >
          {busy ? "ממיר…" : "המר"}
        </button>
      </div>
    </div>
  );
}
