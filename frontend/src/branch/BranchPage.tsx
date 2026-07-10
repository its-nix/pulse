import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type { BranchCharts, BranchListItem, BranchSummary } from "../api/types";
import { SIZE_LABEL } from "../overview/band";
import HealthRing from "../overview/HealthRing";
import BranchSelector from "./BranchSelector";
import PhaseBalanceChart from "./charts/PhaseBalanceChart";
import UpsImpedanceChart from "./charts/UpsImpedanceChart";
import VibrationChart from "./charts/VibrationChart";
import SystemScores from "./SystemScores";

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
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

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
            <UpsImpedanceChart series={charts.ups_impedance} />
            <PhaseBalanceChart phaseBalance={charts.phase_balance} />
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
            טוען נתוני גרפים...
          </div>
        )}
      </section>
    </div>
  );
}
