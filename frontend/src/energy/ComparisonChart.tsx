import EChart from "../branch/charts/EChart";
import type { EnergyComparisonRow } from "../api/types";
import { buildComparisonOption } from "./energyOptions";

/** PRD §8 branch comparison: consumption normalized to branch size, outliers colored orange. */
export default function ComparisonChart({ rows }: { rows: EnergyComparisonRow[] }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="sr-only">השוואת סניפים — צריכה מנורמלת</h2>
      {rows.length === 0 ? (
        <p className="p-6 text-center text-sm text-slate-400">אין נתוני השוואה להצגה</p>
      ) : (
        <EChart option={buildComparisonOption(rows)} height={Math.max(280, rows.length * 32)} />
      )}
    </div>
  );
}
