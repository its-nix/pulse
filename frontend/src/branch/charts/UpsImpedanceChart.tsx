import type { UpsImpedanceSeries } from "../../api/types";
import EChart from "./EChart";
import { buildUpsImpedanceOption } from "./options";

interface UpsImpedanceChartProps {
  series: UpsImpedanceSeries[];
}

/** PRD §4.2: UPS battery impedance trend over 6 months, per-UPS replace-line markLine. */
export default function UpsImpedanceChart({ series }: UpsImpedanceChartProps) {
  const hasWarning = series.some((s) => s.warn);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      {hasWarning && (
        <span className="mb-2 inline-block rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-800">
          מגמה חורגת
        </span>
      )}
      <EChart option={buildUpsImpedanceOption(series)} />
    </div>
  );
}
