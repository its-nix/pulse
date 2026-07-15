import EChart from "../branch/charts/EChart";
import type { BranchListItem, EnergyProfile } from "../api/types";
import { buildEnergyProfileOption } from "./energyOptions";

interface EnergyProfileChartProps {
  branches: BranchListItem[];
  selectedBranchId: number;
  day: string;
  profile: EnergyProfile | null;
  onBranchChange: (id: number) => void;
  onDayChange: (day: string) => void;
}

/**
 * PRD §8 daily consumption profile: branch selector + day picker over a 24h area chart, with the
 * off-hours excess explanation printed below the chart when the backend flags one (non-null only
 * when `off_hours_excess_kw > 0`, per `GET /api/branches/{id}/energy`'s contract).
 */
export default function EnergyProfileChart({
  branches,
  selectedBranchId,
  day,
  profile,
  onBranchChange,
  onDayChange,
}: EnergyProfileChartProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="sr-only">פרופיל צריכה יומי</h2>
        <label className="flex items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">בחר סניף</span>
          <select
            value={selectedBranchId}
            onChange={(e) => onBranchChange(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            {branches.map((branch) => (
              <option key={branch.id} value={branch.id}>
                {branch.name} — {branch.region}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">תאריך</span>
          <input
            type="date"
            value={day}
            onChange={(e) => onDayChange(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          />
        </label>
      </div>

      {profile ? (
        <>
          <EChart
            option={buildEnergyProfileOption(
              profile.profile,
              profile.off_hours_excess_kw,
              profile.baseline,
            )}
          />
          {profile.explanation !== null && (
            <p className="mt-2 text-sm text-red-700">{profile.explanation}</p>
          )}
        </>
      ) : (
        <div className="p-6 text-center text-sm text-slate-400">טוען נתוני צריכה...</div>
      )}
    </div>
  );
}
