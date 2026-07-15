import type { Band, BranchTileOut } from "../api/types";
import { BAND_DOT_CLASS, BAND_TEXT_CLASS } from "../overview/band";

// Worst-first: red before orange before green, so problem branches surface at the top of the grid.
const BAND_ORDER: Record<string, number> = { red: 0, orange: 1, green: 2 };

interface BranchTrafficGridProps {
  branches: BranchTileOut[];
  onDrill: (targetScope: string) => void;
}

/**
 * Client-requested traffic-light grid (רמזור סניפים): every in-scope branch as a small tile with a
 * traffic-light dot colored by its health band, so branch severity reads at a glance. Sorted
 * worst-first (red → orange → green, ties by name). Clicking a tile drills into that branch's
 * scope via `onDrill("branch:<id>")` (SituationView's `goToScope`).
 *
 * Fed by the endpoint's `branches` (already `branch_ids`-scoped — a regional manager sees only
 * their region). Colors reuse `overview/band.ts` (`BAND_DOT_CLASS`/`BAND_TEXT_CLASS`) — no invented
 * palette. Rendered only at aggregate scope; the list scrolls (capped height) for national's ~200
 * branches, with the total shown alongside the heading. RTL layout.
 */
export default function BranchTrafficGrid({ branches, onDrill }: BranchTrafficGridProps) {
  if (branches.length === 0) return null;
  const sorted = [...branches].sort(
    (a, b) =>
      (BAND_ORDER[a.band] ?? 3) - (BAND_ORDER[b.band] ?? 3) || a.name.localeCompare(b.name, "he"),
  );

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-500">רמזור סניפים</h2>
        <span className="text-xs text-slate-400">{branches.length} סניפים</span>
      </div>
      <div className="mt-3 grid max-h-80 grid-cols-2 gap-2 overflow-y-auto sm:grid-cols-3 lg:grid-cols-4">
        {sorted.map((b) => (
          <button
            key={b.branch_id}
            type="button"
            onClick={() => onDrill(`branch:${b.branch_id}`)}
            className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 p-2 text-sm hover:bg-slate-50"
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className={`h-2.5 w-2.5 flex-none rounded-full ${BAND_DOT_CLASS[b.band as Band]}`} />
              <span className="truncate text-slate-700">{b.name}</span>
            </span>
            <span className={`flex-none font-bold ${BAND_TEXT_CLASS[b.band as Band]}`}>{b.score}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
