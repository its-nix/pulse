import type { ReactNode } from "react";
import type { EnergyOverview } from "../api/types";

const ilsFormatter = new Intl.NumberFormat("he-IL");
const kwhFormatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 0 });
const pctFormatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 1 });

interface KpiTileProps {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  emphasisClass?: string;
}

function KpiTile({ label, value, sub, emphasisClass }: KpiTileProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-bold ${emphasisClass ?? "text-slate-900"}`}>{value}</p>
      {sub && <p className="mt-1 text-sm text-slate-500">{sub}</p>}
    </div>
  );
}

/**
 * PRD §8 KPI row: national consumption today (kWh, vs yesterday), cumulative YTD savings
 * (₪ + % vs baseline), count of branches with detected waste, correction potential (₪/year).
 *
 * `vs_yesterday_pct`: MORE energy than yesterday is worse (▲ red), less is better (▼ green) —
 * opposite of a typical "growth is good" KPI, called out explicitly since it inverts the usual
 * green-up/red-down convention.
 */
export default function EnergyKpiRow({ overview }: { overview: EnergyOverview }) {
  const pct = overview.vs_yesterday_pct;
  const arrow = pct > 0 ? "▲" : pct < 0 ? "▼" : "–";
  const pctClass = pct > 0 ? "text-red-600" : pct < 0 ? "text-emerald-700" : "text-slate-500";

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <KpiTile
        label="צריכה ארצית היום"
        value={`${kwhFormatter.format(overview.today_kwh)} kWh`}
        sub={
          <span className={pctClass}>
            {arrow} {pctFormatter.format(Math.abs(pct))}% לעומת אתמול
          </span>
        }
      />
      <KpiTile
        label="חיסכון מצטבר השנה"
        value={`₪${ilsFormatter.format(overview.ytd_savings_ils)}`}
        sub={`${pctFormatter.format(overview.pct_vs_baseline)}% מהבסיס`}
      />
      <KpiTile
        label="סניפים עם בזבוז מזוהה"
        value={overview.waste_branch_count}
        emphasisClass={overview.waste_branch_count > 0 ? "text-orange-600" : "text-slate-900"}
      />
      <KpiTile
        label="פוטנציאל תיקון ללא השקעה"
        value={`₪${ilsFormatter.format(overview.correction_potential_ils_year)}/שנה`}
      />
    </div>
  );
}
