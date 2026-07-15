import type { BranchTileOut } from "../api/types";

interface BranchPickerProps {
  branches: BranchTileOut[];
  /** The currently-viewed branch id when at branch scope, else `null` (aggregate scope). */
  currentBranchId: number | null;
  onDrill: (targetScope: string) => void;
}

/**
 * Client-requested branch jump: a dropdown that lets the user land on ANY in-scope branch's
 * situation scope straight from the situation view (and switch branches while at a branch scope).
 *
 * The option list is the SAME scoped source that backs the traffic-light grid — the endpoint's
 * `branches` (already `branch_ids`-scoped, so a regional manager only ever sees their own region).
 * SituationView caches the last-known aggregate list so the picker still works at leaf (branch)
 * scope, where the response itself carries no `branches`. Sorted by name (Hebrew collation); on
 * select it drills via `onDrill("branch:<id>")`, reusing SituationView's `goToScope`.
 */
export default function BranchPicker({ branches, currentBranchId, onDrill }: BranchPickerProps) {
  if (branches.length === 0) return null;
  const sorted = [...branches].sort((a, b) => a.name.localeCompare(b.name, "he"));

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="branch-picker" className="text-sm text-slate-500">
        מעבר לסניף
      </label>
      <select
        id="branch-picker"
        value={currentBranchId ?? ""}
        onChange={(e) => {
          if (e.target.value) onDrill(`branch:${e.target.value}`);
        }}
        className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-sm text-slate-700"
      >
        <option value="">בחר סניף…</option>
        {sorted.map((b) => (
          <option key={b.branch_id} value={b.branch_id}>
            {b.name}
          </option>
        ))}
      </select>
    </div>
  );
}
