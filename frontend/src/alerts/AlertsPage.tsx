import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { AlertFilter, AlertItem } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { useNotifications } from "../notifications/NotificationsContext";
import AlertCard from "./AlertCard";

const REFRESH_MS = 60_000;

const FILTERS: { value: AlertFilter; label: string }[] = [
  { value: "all", label: "הכל" },
  { value: "open", label: "פתוחות" },
  { value: "critical", label: "קריטי" },
  { value: "warning", label: "אזהרה" },
  { value: "info", label: "מידע" },
];

/** PRD §5.1 alerts center: filter chips + alert cards, newest first (the API's own ordering). */
export default function AlertsPage() {
  const { user } = useAuth();
  const { lastAlert } = useNotifications();
  const [filter, setFilter] = useState<AlertFilter>("open");
  const [alerts, setAlerts] = useState<AlertItem[] | null>(null);
  const [error, setError] = useState(false);

  // `load` is shared by three independent triggers (filter change, 60s interval, WS alert
  // event), so a plain per-effect `cancelled` closure can't guard it — a request fired by one
  // trigger can still land after a later request fired by another. A request-sequence ref
  // guards all three uniformly: only the response to the most recently issued request is ever
  // applied, so a slow, older-filter response can never overwrite a newer one.
  const requestSeq = useRef(0);

  const load = useCallback(async (f: AlertFilter) => {
    const requestId = ++requestSeq.current;
    try {
      const result = await apiFetch<AlertItem[]>(`/api/alerts?filter=${f}`);
      if (requestId !== requestSeq.current) return; // superseded by a newer request
      setAlerts(result);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      // Stale-while-refresh: keep whatever's on screen, just flag the failed refresh.
      setError(true);
    }
  }, []);

  // Initial load + refetch whenever the active filter changes.
  useEffect(() => {
    setAlerts(null);
    load(filter);
  }, [filter, load]);

  // 60s background sync, mirroring the overview screen's pattern.
  useEffect(() => {
    const id = setInterval(() => load(filter), REFRESH_MS);
    return () => clearInterval(id);
  }, [filter, load]);

  // A live WS alert event (any alert, not necessarily matching the current filter) means the
  // list may be stale — refetch immediately instead of waiting out the 60s background sync.
  useEffect(() => {
    if (!lastAlert) return;
    load(filter);
    // Intentionally re-runs only on a new WS event, not on every filter change (the effect
    // above already covers that case).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastAlert]);

  async function handleAck(id: number) {
    const updated = await apiFetch<AlertItem>(`/api/alerts/${id}/ack`, { method: "POST" });
    setAlerts((prev) => prev?.map((a) => (a.id === id ? updated : a)) ?? prev);
  }

  const canAck = user?.role !== "executive";

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="סינון התראות" className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.value}
            type="button"
            role="tab"
            aria-selected={filter === f.value}
            onClick={() => setFilter(f.value)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium transition-colors ${
              filter === f.value
                ? "bg-red-600 text-white"
                : "border border-slate-200 bg-white text-slate-600 hover:text-slate-900"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}

      {alerts === null ? null : alerts.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          אין התראות להצגה
        </p>
      ) : (
        <ul className="space-y-3">
          {alerts.map((alert) => (
            <li key={alert.id}>
              <AlertCard alert={alert} canAck={canAck} onAck={() => handleAck(alert.id)} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
