import type { PhaseBalance } from "../../api/types";
import EChart from "./EChart";
import { buildPhaseBalanceOption } from "./options";

interface PhaseBalanceChartProps {
  phaseBalance: PhaseBalance | null;
}

/** PRD §4.2: current phase-load balance across L1/L2/L3, red bars past the 85% threshold. */
export default function PhaseBalanceChart({ phaseBalance }: PhaseBalanceChartProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      {phaseBalance ? (
        <EChart option={buildPhaseBalanceOption(phaseBalance)} />
      ) : (
        <p className="flex h-[280px] items-center justify-center text-sm text-slate-400">אין נתונים</p>
      )}
    </div>
  );
}
