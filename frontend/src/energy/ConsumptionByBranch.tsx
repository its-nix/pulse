import type { EnergyComparisonRow } from "../api/types";

const kwhFormatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 2 });

// How many top consumers to list — a short, scannable leaderboard, not a 200-row wall.
const TOP_N = 6;

/**
 * Client feedback (#5, replacing the removed comparison BAR CHART #6): a CLEAN, size-normalized
 * per-branch consumption view — a single "average kWh per monitoring point" KPI plus a short
 * sorted list of the top consumers (outliers flagged). Consumes the same `/api/energy/comparison`
 * data (`kwh_per_point`, already sorted desc), just rendered as a compact leaderboard instead of a
 * cluttered bar-per-branch chart. Size-normalization (kWh ÷ monitoring-point count) keeps a small
 * and a large branch comparable, so "top consumer" means genuinely heavy-per-point, not just big.
 */
export default function ConsumptionByBranch({ rows }: { rows: EnergyComparisonRow[] }) {
  if (rows.length === 0) {
    return (
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-700">צריכה לפי סניף</h2>
        <p className="p-6 text-center text-sm text-slate-400">אין נתוני צריכה להצגה</p>
      </section>
    );
  }

  const avgPerPoint = rows.reduce((sum, r) => sum + r.kwh_per_point, 0) / rows.length;
  const top = rows.slice(0, TOP_N);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700">צריכה לפי סניף (מנורמלת לגודל)</h2>
        <p className="text-sm text-slate-500">
          ממוצע ארצי{" "}
          <span className="font-bold text-slate-900">
            {kwhFormatter.format(avgPerPoint)} kWh/נקודה
          </span>
        </p>
      </div>

      <p className="mt-1 text-xs text-slate-400">הצרכנים הגדולים ביותר לנקודת ניטור</p>

      <ol className="mt-3 space-y-1.5">
        {top.map((r, i) => (
          <li
            key={r.branch_id}
            className="flex items-center gap-3 rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-sm"
          >
            <span className="w-5 shrink-0 text-center font-semibold text-slate-400">{i + 1}</span>
            <span className="flex-1 truncate font-medium text-slate-800">{r.branch_name}</span>
            <span className="shrink-0 text-slate-500">{r.region}</span>
            {r.is_outlier && (
              <span className="shrink-0 rounded-full bg-orange-100 px-2 py-0.5 text-xs font-medium text-orange-700">
                חריג
              </span>
            )}
            <span className="w-24 shrink-0 text-left font-semibold tabular-nums text-slate-900">
              {kwhFormatter.format(r.kwh_per_point)} kWh
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
