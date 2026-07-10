import type { VibrationSeries } from "../../api/types";
import EChart from "./EChart";
import { buildVibrationOption } from "./options";

interface VibrationChartProps {
  series: VibrationSeries[];
}

/** PRD §4.2: vibration trend per compressor, 14-day window, warning line at 4.5 mm/s. */
export default function VibrationChart({ series }: VibrationChartProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <EChart option={buildVibrationOption(series)} />
    </div>
  );
}
