import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type { BranchCharts, BranchListItem, BranchPoint, BranchSummary } from "../api/types";
import { SIZE_LABEL } from "../overview/band";
import HealthRing from "../overview/HealthRing";
import BranchSelector from "./BranchSelector";
import LiveCurrentChart from "./charts/LiveCurrentChart";
import PhaseBalanceChart from "./charts/PhaseBalanceChart";
import UpsImpedanceChart from "./charts/UpsImpedanceChart";
import VibrationChart from "./charts/VibrationChart";
import SystemScores from "./SystemScores";
import WorkPlanModule from "./workplan/WorkPlanModule";

const PHASE_LOAD_PARAMS = new Set(["phase_load_l1", "phase_load_l2", "phase_load_l3"]);

// P4 mandate (Plan 5 Global Constraints): branch-page summary+charts refetch on a 60s
// background interval, keeping last-good data on screen if a refresh fails.
const SYNC_REFRESH_MS = 60_000;

const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** PRD §4.1 branch screen: selector, health ring, meta row, system score tiles. */
export default function BranchPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const id = searchParams.get("id");

  const [branches, setBranches] = useState<BranchListItem[] | null>(null);
  const [summary, setSummary] = useState<BranchSummary | null>(null);
  const [charts, setCharts] = useState<BranchCharts | null>(null);
  const [points, setPoints] = useState<BranchPoint[] | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [syncError, setSyncError] = useState(false);

  // Branches list is needed both for the selector and (when no id is given) to pick a default.
  useEffect(() => {
    let cancelled = false;
    apiFetch<BranchListItem[]>("/api/branches")
      .then((result) => {
        if (cancelled) return;
        setBranches(result);
        setError(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (!(err instanceof ApiError && err.status === 404)) {
          setError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [retryKey]);

  // No id in the URL yet: once the branches list is in, redirect to the first one.
  useEffect(() => {
    if (id || !branches || branches.length === 0) return;
    navigate(`/branch?id=${branches[0].id}`, { replace: true });
  }, [id, branches, navigate]);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    setNotFound(false);
    apiFetch<BranchSummary>(`/api/branches/${id}/summary`)
      .then((result) => {
        if (cancelled) return;
        setSummary(result);
        setError(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setSummary(null);
          setNotFound(true);
        } else {
          setError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id, retryKey]);

  // Sibling fetch for the operational charts section; shares the summary's error/retry handling.
  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    apiFetch<BranchCharts>(`/api/branches/${id}/charts`)
      .then((result) => {
        if (cancelled) return;
        setCharts(result);
        setError(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setCharts(null);
          setNotFound(true);
        } else {
          setError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id, retryKey]);

  // Sibling fetch for the live-current chart's point metadata (PRD §4.1 live tier): the WS
  // frames key values by point id, so we need id -> parameter mapping to pick out the three
  // phase-load points and hand their ids to useLiveTelemetry.
  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    apiFetch<BranchPoint[]>(`/api/branches/${id}/points`)
      .then((result) => {
        if (cancelled) return;
        setPoints(result);
        setError(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          setPoints(null);
          setNotFound(true);
        } else {
          setError(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id, retryKey]);

  // Stamps "עודכן לאחרונה" the moment both summary and charts are in — from the initial load
  // above, and again every time the background sync below lands a successful refresh.
  useEffect(() => {
    if (summary && charts) setLastUpdated(new Date());
  }, [summary, charts]);

  // P4 mandate: 60s background sync of summary+charts, keeping last-good data on a failed
  // refresh (mirrors OverviewPage's stale-while-refresh pattern exactly — see overview.test.tsx).
  // Deliberately independent of the initial-load effects above (which own notFound/error for
  // the first fetch): a background refresh failure must not kick the user to the error/not-found
  // screen when there's perfectly good data already on it.
  useEffect(() => {
    if (!id) return;
    let cancelled = false;

    const tick = async () => {
      try {
        const [nextSummary, nextCharts] = await Promise.all([
          apiFetch<BranchSummary>(`/api/branches/${id}/summary`),
          apiFetch<BranchCharts>(`/api/branches/${id}/charts`),
        ]);
        if (cancelled) return;
        setSummary(nextSummary);
        setCharts(nextCharts);
        setSyncError(false);
      } catch {
        if (cancelled) return;
        setSyncError(true);
      }
    };

    const intervalId = setInterval(tick, SYNC_REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(intervalId);
    };
  }, [id]);

  // Stable across renders as long as the underlying point set doesn't change, so
  // useLiveTelemetry's effect doesn't reopen the socket on every BranchPage render.
  const phasePoints = useMemo(
    () => (points ?? []).filter((p) => PHASE_LOAD_PARAMS.has(p.parameter)).map((p) => ({ id: p.id })),
    [points],
  );

  if (notFound) {
    return <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">סניף לא נמצא</div>;
  }

  if (error && !notFound) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6">
        <div className="flex items-center justify-between gap-4">
          <p className="text-red-800">שגיאה בטעינת הנתונים</p>
          <button
            onClick={() => setRetryKey((k) => k + 1)}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700"
          >
            נסה שוב
          </button>
        </div>
      </div>
    );
  }

  if (!id || !summary || !branches) return null; // first fetch still in flight

  const lastUpdate = summary.meta.last_reading_ts
    ? clockFormatter.format(new Date(summary.meta.last_reading_ts))
    : "—";

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-bold">{summary.branch.name}</h2>
          <BranchSelector branches={branches} currentId={summary.branch.id} />
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-6">
          <HealthRing score={summary.health.score} band={summary.health.band} size={140} />
          <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
            <span>{SIZE_LABEL[summary.branch.size]}</span>
            <span>{summary.meta.points} נקודות ניטור</span>
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                summary.branch.gateway_online
                  ? "bg-emerald-50 text-emerald-800"
                  : "bg-red-50 text-red-800"
              }`}
            >
              {summary.branch.gateway_online ? "מקוון" : "לא מקוון"}
            </span>
            <time dir="ltr" className="font-mono tabular-nums text-slate-500">
              {lastUpdate}
            </time>
          </div>
        </div>
      </section>

      <SystemScores systems={summary.health.systems} notes={summary.system_notes} />

      {/* PRD §4.2: vibration/impedance/phase-balance operational charts. */}
      <section id="operational-charts" aria-label="גרפים תפעוליים">
        <h3 className="mb-2 text-sm font-semibold text-slate-700">גרפים תפעוליים</h3>
        {charts ? (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <VibrationChart series={charts.vibration} />
            <LiveCurrentChart
              branchId={Number(id)}
              phasePoints={phasePoints}
              phaseNominalAmps={summary.meta.phase_nominal_amps}
            />
            <UpsImpedanceChart series={charts.ups_impedance} />
            <PhaseBalanceChart phaseBalance={charts.phase_balance} />
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
            טוען נתוני גרפים...
          </div>
        )}
      </section>

      {/* PRD §4.3: work-plan module at the bottom of the branch screen. */}
      <WorkPlanModule branchId={Number(id)} />

      <footer className="flex items-center gap-2 text-xs text-slate-400">
        {lastUpdated && <span>עודכן לאחרונה {clockFormatter.format(lastUpdated)}</span>}
        {syncError && <span className="text-orange-500">שגיאת רענון</span>}
      </footer>
    </div>
  );
}
