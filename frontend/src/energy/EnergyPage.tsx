import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import type {
  BranchListItem,
  EnergyComparisonRow,
  EnergyOverview,
  EnergyProfile,
} from "../api/types";
import ConsumptionByBranch from "./ConsumptionByBranch";
import EnergyKpiRow from "./EnergyKpiRow";
import EnergyProfileChart from "./EnergyProfileChart";
import WasteBranchList from "./WasteBranchList";

const REFRESH_MS = 60_000;

const dayFormatter = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jerusalem" });

function todayIsrael(): string {
  return dayFormatter.format(new Date());
}

const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** PRD §8 energy screen (screen 5): KPI row, daily consumption profile, branch comparison. */
export default function EnergyPage() {
  const [branches, setBranches] = useState<BranchListItem[] | null>(null);
  const [selectedBranchId, setSelectedBranchId] = useState<number | null>(null);
  const [day, setDay] = useState(todayIsrael);

  const [overview, setOverview] = useState<EnergyOverview | null>(null);
  const [comparison, setComparison] = useState<EnergyComparisonRow[] | null>(null);
  const [profile, setProfile] = useState<EnergyProfile | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [error, setError] = useState(false);

  // Branch list for the profile chart's selector — fetched once, independent of the 60s refresh
  // cycle (mirrors InsightsPage's branch-list fetch).
  useEffect(() => {
    apiFetch<BranchListItem[]>("/api/branches")
      .then((result) => {
        setBranches(result);
        if (result.length > 0) setSelectedBranchId((prev) => prev ?? result[0].id);
      })
      .catch(() => setBranches(null));
  }, []);

  // Same request-sequence guard `OverviewPage`/`BranchPage`/`InsightsPage` use — this codebase
  // has had recurring stale-fetch bugs from an out-of-order response overwriting a newer one
  // (branch-selector change racing the 60s background refresh, or racing itself).
  const requestSeq = useRef(0);

  const load = useCallback(async (branchId: number | null, forDay: string) => {
    const requestId = ++requestSeq.current;
    try {
      const [overviewResult, comparisonResult, profileResult] = await Promise.all([
        apiFetch<EnergyOverview>("/api/energy/overview"),
        apiFetch<EnergyComparisonRow[]>("/api/energy/comparison"),
        branchId !== null
          ? apiFetch<EnergyProfile>(`/api/branches/${branchId}/energy?day=${forDay}`)
          : Promise.resolve(null),
      ]);
      if (requestId !== requestSeq.current) return; // a newer request already landed
      setOverview(overviewResult);
      setComparison(comparisonResult);
      if (profileResult !== null) setProfile(profileResult);
      setLastUpdated(new Date());
      setError(false);
    } catch {
      // Stale-while-refresh: keep the last good data on screen; just flag the failure.
      if (requestId !== requestSeq.current) return;
      setError(true);
    }
  }, []);

  // Initial load once a branch is selected, and refetch immediately whenever the branch
  // selector or day picker changes.
  useEffect(() => {
    if (selectedBranchId === null) return;
    load(selectedBranchId, day);
  }, [load, selectedBranchId, day]);

  useEffect(() => {
    if (selectedBranchId === null) return;
    const id = setInterval(() => load(selectedBranchId, day), REFRESH_MS);
    return () => clearInterval(id);
  }, [load, selectedBranchId, day]);

  if (!overview || !comparison || !branches || selectedBranchId === null) return null; // first fetch still in flight

  return (
    <div className="space-y-6">
      {/* Plan 10 Task 12: bidirectional lens deep-link (spec A.4/A.5) back to the situation view. */}
      <Link to="/situation" className="text-sm text-blue-600 hover:underline">
        ← חזרה לתמונת מצב
      </Link>

      <EnergyKpiRow overview={overview} />

      <WasteBranchList branches={overview.waste_branches} />

      <EnergyProfileChart
        branches={branches}
        selectedBranchId={selectedBranchId}
        day={day}
        profile={profile}
        onBranchChange={setSelectedBranchId}
        onDayChange={setDay}
      />

      <ConsumptionByBranch rows={comparison} />

      <footer className="flex items-center gap-2 text-xs text-slate-400">
        {lastUpdated && <span>עודכן לאחרונה {clockFormatter.format(lastUpdated)}</span>}
        {error && <span className="text-orange-500">שגיאת רענון</span>}
      </footer>
    </div>
  );
}
