import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { Overview } from "../api/types";
import KpiRow from "./KpiRow";
import PriorityBranches from "./PriorityBranches";
import RecentAlerts from "./RecentAlerts";
import RegionMap from "./RegionMap";

const REFRESH_MS = 60_000;

const clockFormatter = new Intl.DateTimeFormat("he-IL", {
  hour12: false,
  timeZone: "Asia/Jerusalem",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** PRD §3 national overview screen (screen 1): KPI row, region map, priority branches, recent alerts. */
export default function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const result = await apiFetch<Overview>("/api/overview");
        if (cancelled) return;
        setData(result);
        setLastUpdated(new Date());
        setError(false);
      } catch {
        // Stale-while-refresh: keep the last good data on screen; just flag the failure.
        if (cancelled) return;
        setError(true);
      }
    }

    load();
    const id = setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  if (!data) return null; // first fetch still in flight; shell/header already rendered by caller

  return (
    <div className="space-y-6">
      <KpiRow kpis={data.kpis} />
      <RegionMap regions={data.regions} />
      <PriorityBranches branches={data.priority_branches} />
      <RecentAlerts alerts={data.recent_alerts} />
      <footer className="flex items-center gap-2 text-xs text-slate-400">
        {lastUpdated && <span>עודכן לאחרונה {clockFormatter.format(lastUpdated)}</span>}
        {error && <span className="text-orange-500">שגיאת רענון</span>}
      </footer>
    </div>
  );
}
