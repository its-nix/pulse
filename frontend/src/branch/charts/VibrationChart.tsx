import type { VibrationSeries } from "../../api/types";
import EChart from "./EChart";
import { buildVibrationOption } from "./options";
import WarpBadge from "./WarpBadge";

interface VibrationChartProps {
  series: VibrationSeries[];
}

/** PRD §4.2: vibration trend per compressor, 14-day window, warning line at 4.5 mm/s. */
export default function VibrationChart({ series }: VibrationChartProps) {
  // Plan 7 Task 3: one badge per chart even if multiple compressors are warped —
  // the factor is the same for every series under one active scenario.
  const warpFactor = series.find((s) => s.warp_factor != null)?.warp_factor ?? null;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      {warpFactor != null && <WarpBadge factor={warpFactor} />}
      <EChart option={buildVibrationOption(series)} />
    </div>
  );
}
