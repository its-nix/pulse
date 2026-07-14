import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { BranchCharts, EvidenceRef } from "../api/types";
import PhaseBalanceChart from "../branch/charts/PhaseBalanceChart";
import UpsImpedanceChart from "../branch/charts/UpsImpedanceChart";
import VibrationChart from "../branch/charts/VibrationChart";

interface EvidenceDrawerProps {
  evidence: EvidenceRef | null;
  onClose: () => void;
}

/**
 * Plan 10 Task 11: charts become on-demand evidence (spec A.4) — not the branch page's default
 * layout. `SituationView` owns `evidence` state and mounts this once; `evidence` flips from
 * `null` to `{branch_id, system}` when a feed item's "הצג נתונים ↗" link fires `onEvidence`, and
 * back to `null` on close.
 *
 * `electrical` deliberately mounts only `PhaseBalanceChart`, not `LiveCurrentChart`:
 * `LiveCurrentChart` owns a live WebSocket (`useLiveTelemetry`) for the branch page's live tier —
 * opening one every time an operator glances at electrical evidence from a transient drawer would
 * leak a socket per open/close cycle. `PhaseBalanceChart`'s snapshot is sufficient supporting
 * evidence for an alert/forecast; the live-current tier stays branch-page-only.
 */
export default function EvidenceDrawer({ evidence, onClose }: EvidenceDrawerProps) {
  const [charts, setCharts] = useState<BranchCharts | null>(null);
  const [loading, setLoading] = useState(false);

  // Same request-sequence guard as BranchPage's chart fetch: guards against an evidence change
  // (a second feed item clicked before the first branch's charts finished loading) racing an
  // out-of-order response into the wrong evidence's slot.
  const requestSeq = useRef(0);

  useEffect(() => {
    if (!evidence) return;
    const requestId = ++requestSeq.current;
    setLoading(true);
    setCharts(null);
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
          <EvidenceChart system={evidence.system} charts={charts} />
        )}
      </div>
    </div>
  );
}

function EvidenceChart({ system, charts }: { system: string; charts: BranchCharts }) {
  switch (system) {
    case "hvac":
      return <VibrationChart series={charts.vibration} />;
    case "electrical":
      return <PhaseBalanceChart phaseBalance={charts.phase_balance} />;
    case "ups":
      return <UpsImpedanceChart series={charts.ups_impedance} />;
    default:
      return <p className="py-10 text-center text-sm text-slate-400">אין תרשים זמין למערכת זו</p>;
  }
}
