import type { ReactNode } from "react";
import type { KPIs } from "../api/types";
import { BAND_TEXT_CLASS } from "./band";

const savingsFormatter = new Intl.NumberFormat("he-IL");

interface KpiTileProps {
  label: string;
  value: ReactNode;
  emphasisClass?: string;
}

function KpiTile({ label, value, emphasisClass }: KpiTileProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-bold ${emphasisClass ?? "text-slate-900"}`}>{value}</p>
    </div>
  );
}

/** PRD §3.1 KPI row: 5 stat tiles. */
export default function KpiRow({ kpis }: { kpis: KPIs }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <KpiTile
        label="מדד בריאות ארצי"
        value={kpis.national_score.toFixed(1)}
        emphasisClass={BAND_TEXT_CLASS[kpis.national_band]}
      />
      <KpiTile
        label="התראות קריטיות פתוחות"
        value={kpis.open_critical}
        emphasisClass={kpis.open_critical > 0 ? "text-red-600" : "text-slate-900"}
      />
      <KpiTile
        label="אזהרות במעקב"
        value={kpis.open_warning}
        emphasisClass={kpis.open_warning > 0 ? "text-orange-600" : "text-slate-900"}
      />
      <KpiTile
        label="סניפים מקוונים"
        value={`${kpis.gateways_online}/${kpis.gateways_total}`}
        emphasisClass={kpis.gateways_online < kpis.gateways_total ? "text-orange-600" : "text-slate-900"}
      />
      <KpiTile
        label="חיסכון ממומש החודש"
        value={`₪${savingsFormatter.format(kpis.realized_savings_ils)}`}
      />
    </div>
  );
}
