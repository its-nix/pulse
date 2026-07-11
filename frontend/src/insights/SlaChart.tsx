import EChart from "../branch/charts/EChart";
import type { SlaGroup } from "../api/types";
import { buildSlaOption } from "./slaOption";

interface SlaChartProps {
  data: SlaGroup[];
}

/** PRD §7 SLA-compliance chart: horizontal bars per contractor, 90% target line. Export is
 * phase-B — rendered disabled with a tooltip, never wired to a real download. */
export default function SlaChart({ data }: SlaChartProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <h2 className="sr-only">עמידת קבלנים ב-SLA</h2>
        <button
          type="button"
          disabled
          title="ייצוא — שלב ב'"
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-400 opacity-50"
        >
          ייצוא
        </button>
      </div>
      {data.length === 0 ? (
        <p className="p-6 text-center text-sm text-slate-400">אין נתוני SLA להצגה</p>
      ) : (
        <EChart option={buildSlaOption(data)} />
      )}
    </div>
  );
}
