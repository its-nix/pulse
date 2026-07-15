import type { Band, ChildTileOut, RailOut } from "../api/types";
import { BAND_TEXT_CLASS } from "../overview/band";
import WorkPlanModule from "../branch/workplan/WorkPlanModule";

interface ScopeRailProps {
  rail: RailOut;
  scopeLevel: string;
  branchId: number | null;
  onDrill: (targetScope: string) => void;
}

/**
 * Plan 10 Task 10: the secondary rail — matches mock-branch.html/mock-national.html's `.rail`:
 * box 1 = structural children (system tiles at branch scope, region/branch tiles at aggregate
 * scopes) each a clickable row that drills via `onDrill`; box 2 = "מה מתבצע", either the branch's
 * existing day-strip work-plan module (branch scope) or an aggregate work-status count trio.
 */
export default function ScopeRail({ rail, scopeLevel, branchId, onDrill }: ScopeRailProps) {
  const showChildren = rail.children.length > 0;

  return (
    <div className="space-y-4">
      {showChildren && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-sm font-semibold text-slate-500">{rail.children_title}</div>
          <div className="mt-2 divide-y divide-slate-100">
            {rail.children.map((tile) => (
              <ChildTileRow key={tile.label} tile={tile} onDrill={onDrill} />
            ))}
          </div>
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-sm font-semibold text-slate-500">מה מתבצע</div>
        {scopeLevel === "branch" && branchId != null ? (
          <div className="mt-2">
            <WorkPlanModule branchId={branchId} />
          </div>
        ) : (
          <div className="mt-2 divide-y divide-slate-100">
            <WorkRow label="קריאות פתוחות" value={rail.work.open} />
            <WorkRow label="בביצוע" value={rail.work.in_progress} />
            <WorkRow label="הושלמו" value={rail.work.done} />
          </div>
        )}
      </div>
    </div>
  );
}

function ChildTileRow({ tile, onDrill }: { tile: ChildTileOut; onDrill: (targetScope: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onDrill(tile.target_scope)}
      className="flex w-full items-center justify-between gap-2 py-2 text-sm hover:bg-slate-50"
    >
      <span className="text-slate-700">{tile.label}</span>
      <span className="flex items-center gap-2">
        {tile.count != null && (
          <span className="text-xs text-slate-400">
            {tile.count} {tile.target_scope.startsWith("region:") ? "סניפים" : "פתוחות"}
          </span>
        )}
        {tile.score != null && (
          <span className={`font-bold ${BAND_TEXT_CLASS[tile.band as Band]}`}>{tile.score}</span>
        )}
      </span>
    </button>
  );
}

function WorkRow({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center justify-between py-2 text-sm">
      <span className="text-slate-700">{label}</span>
      <span className="font-bold text-slate-900">{value}</span>
    </div>
  );
}
