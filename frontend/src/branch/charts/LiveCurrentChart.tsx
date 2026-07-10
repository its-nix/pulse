import { useLiveTelemetry } from "../useLiveTelemetry";
import EChart from "./EChart";
import { buildLiveCurrentOption } from "./options";

interface LiveCurrentChartProps {
  branchId: number | null;
  phasePoints: { id: number }[];
  phaseNominalAmps: number;
}

/**
 * PRD §4.1 live tier: main-panel current over the last 60s, streamed over WebSocket.
 *
 * Owns the `useLiveTelemetry` socket itself (rather than receiving `buffer`/`connected` as
 * props) so the connection's lifetime matches this component's mount/unmount, same as any other
 * subscription-owning component. Per PRD §1.3, going offline does not clear the chart — the
 * badge flips to "disconnected" but the last-received buffer stays rendered.
 */
export default function LiveCurrentChart({ branchId, phasePoints, phaseNominalAmps }: LiveCurrentChartProps) {
  const { buffer, connected } = useLiveTelemetry(branchId, phasePoints, phaseNominalAmps);
  const maxAmps = phaseNominalAmps * 3;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-2 flex justify-end">
        {connected ? (
          <span className="inline-block rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800">
            חי
          </span>
        ) : (
          <span className="inline-block rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-red-800">
            מנותק — נתון אחרון
          </span>
        )}
      </div>
      <EChart option={buildLiveCurrentOption(buffer, maxAmps)} />
    </div>
  );
}
