import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { BranchCharts, BranchPoint, BranchSummary, EvidenceRef } from "../api/types";
import LiveCurrentChart from "../branch/charts/LiveCurrentChart";
import PhaseBalanceChart from "../branch/charts/PhaseBalanceChart";
import UpsImpedanceChart from "../branch/charts/UpsImpedanceChart";
import VibrationChart from "../branch/charts/VibrationChart";

// Mirrors the (deleted) BranchPage's phase-load point filter: the WS frames key values by point
// id, so we need id -> parameter mapping to pick out the three phase-load points.
const PHASE_LOAD_PARAMS = new Set(["phase_load_l1", "phase_load_l2", "phase_load_l3"]);

interface EvidenceDrawerProps {
  evidence: EvidenceRef | null;
  onClose: () => void;
}

/**
 * Plan 10 Task 11 (fixed): charts become on-demand evidence (spec A.4) — not the branch page's
 * default layout. `SituationView` owns `evidence` state and mounts this once; `evidence` flips
 * from `null` to `{branch_id, system}` when a feed item's "הצג נתונים ↗" link fires `onEvidence`,
 * and back to `null` on close.
 *
 * `electrical` mounts BOTH `PhaseBalanceChart` (from the already-fetched `/charts` data) AND
 * `LiveCurrentChart` — spec A.4 lists live current among the 4 charts that become on-demand
 * evidence, and it was reachable nowhere else once BranchPage was retired. The earlier "socket
 * leak" rationale for omitting it was wrong: `useLiveTelemetry` closes its socket on unmount
 * (`branch/useLiveTelemetry.ts`), so a transient drawer open/close is not a leak — same lifecycle
 * as any other subscription-owning component. `LiveCurrentChart` needs `phasePoints`/
 * `phaseNominalAmps`, sourced the same way BranchPage used to: `GET /api/branches/{id}/points`
 * (filtered to the phase-load points) and `GET /api/branches/{id}/summary`
 * (`.meta.phase_nominal_amps`). Those two fetches are electrical-only and degrade gracefully —
 * if either fails, the drawer still renders `PhaseBalanceChart` alone rather than blocking or
 * erroring the whole drawer.
 */
export default function EvidenceDrawer({ evidence, onClose }: EvidenceDrawerProps) {
  const [charts, setCharts] = useState<BranchCharts | null>(null);
  const [loading, setLoading] = useState(false);
  const [phasePoints, setPhasePoints] = useState<{ id: number }[] | null>(null);
  const [phaseNominalAmps, setPhaseNominalAmps] = useState<number | null>(null);

  // Same request-sequence guard as BranchPage's chart fetch: guards against an evidence change
  // (a second feed item clicked before the first branch's charts finished loading) racing an
  // out-of-order response into the wrong evidence's slot. Shared across all three fetches below
  // so a stale points/summary response can't land in a newer evidence's slot either.
  const requestSeq = useRef(0);

  useEffect(() => {
    if (!evidence) return;
    const requestId = ++requestSeq.current;
    setLoading(true);
    setCharts(null);
    setPhasePoints(null);
    setPhaseNominalAmps(null);

    apiFetch<BranchCharts>(`/api/branches/${evidence.branch_id}/charts`)
      .then((result) => {
        if (requestId !== requestSeq.current) return; // superseded by a newer evidence request
        setCharts(result);
      })
      .catch(() => {
        if (requestId !== requestSeq.current) return;
        setCharts(null);
      })
      .finally(() => {
        if (requestId !== requestSeq.current) return;
        setLoading(false);
      });

    if (evidence.system === "electrical") {
      apiFetch<BranchPoint[]>(`/api/branches/${evidence.branch_id}/points`)
        .then((result) => {
          if (requestId !== requestSeq.current) return;
          setPhasePoints(
            result.filter((p) => PHASE_LOAD_PARAMS.has(p.parameter)).map((p) => ({ id: p.id })),
          );
        })
        .catch(() => {
          if (requestId !== requestSeq.current) return;
          setPhasePoints(null); // degrade: LiveCurrentChart just doesn't mount
        });

      apiFetch<BranchSummary>(`/api/branches/${evidence.branch_id}/summary`)
        .then((result) => {
          if (requestId !== requestSeq.current) return;
          setPhaseNominalAmps(result.meta.phase_nominal_amps);
        })
        .catch(() => {
          if (requestId !== requestSeq.current) return;
          setPhaseNominalAmps(null); // degrade: LiveCurrentChart just doesn't mount
        });
    }
  }, [evidence]);

  if (!evidence) return null;

  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="נתונים תומכים">
      <div data-testid="evidence-backdrop" onClick={onClose} className="absolute inset-0 bg-black/30" />

      <div className="absolute inset-y-0 right-0 w-full max-w-md overflow-y-auto bg-white p-4 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold text-slate-900">נתונים תומכים</h2>
          <button
            type="button"
            aria-label="סגור"
            onClick={onClose}
            className="rounded-lg px-2 py-1 text-sm text-slate-500 hover:bg-slate-100"
          >
            ✕
          </button>
        </div>

        {loading || charts === null ? (
          <div role="status" className="py-10 text-center text-sm text-slate-500">
            טוען…
          </div>
        ) : (
          <EvidenceChart
            branchId={evidence.branch_id}
            system={evidence.system}
            charts={charts}
            phasePoints={phasePoints}
            phaseNominalAmps={phaseNominalAmps}
          />
        )}
      </div>
    </div>
  );
}

function EvidenceChart({
  branchId,
  system,
  charts,
  phasePoints,
  phaseNominalAmps,
}: {
  branchId: number;
  system: string;
  charts: BranchCharts;
  phasePoints: { id: number }[] | null;
  phaseNominalAmps: number | null;
}) {
  switch (system) {
    case "hvac":
      return <VibrationChart series={charts.vibration} />;
    case "electrical":
      return (
        <div className="space-y-4">
          <PhaseBalanceChart phaseBalance={charts.phase_balance} />
          {phasePoints !== null && phaseNominalAmps !== null && (
            <LiveCurrentChart branchId={branchId} phasePoints={phasePoints} phaseNominalAmps={phaseNominalAmps} />
          )}
        </div>
      );
    case "ups":
      return <UpsImpedanceChart series={charts.ups_impedance} />;
    default:
      return <p className="py-10 text-center text-sm text-slate-400">אין תרשים זמין למערכת זו</p>;
  }
}
