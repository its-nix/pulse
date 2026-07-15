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
 * PRD §8 KPI row. Client feedback (#4): the ₪ saved is the headline number, so `נחסך עד כה` is a
 * full-width HERO tile — big emerald figure, its own label — sitting above the smaller secondary
 * tiles (national consumption today, branches with detected waste, correction potential). The
 * saved-figure is the thing the screen is meant to prove, so it reads first and largest.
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
    <div className="space-y-3">
      {/* Hero: cumulative ₪ saved this year — the screen's headline figure. */}
      <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-6 shadow-sm">
        <p className="text-sm font-medium text-emerald-800">נחסך עד כה</p>
        <p className="mt-1 text-4xl font-extrabold text-emerald-700 sm:text-5xl">
          ₪{ilsFormatter.format(overview.ytd_savings_ils)}
        </p>
        <p className="mt-1 text-sm text-emerald-800/80">
          חיסכון מצטבר השנה · {pctFormatter.format(overview.pct_vs_baseline)}% מהבסיס
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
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
          label="סניפים עם בזבוז מזוהה"
          value={overview.waste_branch_count}
          emphasisClass={overview.waste_branch_count > 0 ? "text-orange-600" : "text-slate-900"}
        />
        <KpiTile
          label="פוטנציאל תיקון ללא השקעה"
          value={`₪${ilsFormatter.format(overview.correction_potential_ils_year)}/שנה`}
        />
      </div>
    </div>
  );
}
