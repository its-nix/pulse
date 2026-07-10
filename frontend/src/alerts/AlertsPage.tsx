import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { AlertFilter, AlertItem, AlertsListResponse } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { useNotifications } from "../notifications/NotificationsContext";
import AlertCard from "./AlertCard";

const REFRESH_MS = 60_000;
/** Plan 6 Task 5: default/page size for `?limit=` (backend default 50, max 200). */
const PAGE_SIZE = 50;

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
  const [total, setTotal] = useState(0);
  const [error, setError] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  // `load`/`loadMore` are shared by several independent triggers (filter change, 60s interval,
  // WS alert event, the "load more" button), so a plain per-effect `cancelled` closure can't
  // guard them — a request fired by one trigger can still land after a later request fired by
  // another. A request-sequence ref guards all of them uniformly: only the response to the most
  // recently issued request is ever applied, so a slow, older response (a stale filter, a
  // superseded refresh) can never overwrite a newer one.
  const requestSeq = useRef(0);
  // Mirrors `alerts?.length` without needing `alerts` in the refresh effects' deps (which would
  // otherwise re-arm the 60s interval on every "load more" click).
  const loadedCountRef = useRef(0);
  useEffect(() => {
    loadedCountRef.current = alerts?.length ?? 0;
  }, [alerts]);

  /** Replaces the list with the first `limit` rows of `f` (offset 0). Used for the initial
   * load, a filter change, and the 60s/WS background refresh. */
  const load = useCallback(async (f: AlertFilter, limit: number) => {
    const requestId = ++requestSeq.current;
    try {
      const result = await apiFetch<AlertsListResponse>(
        `/api/alerts?filter=${f}&limit=${limit}&offset=0`,
      );
      if (requestId !== requestSeq.current) return; // superseded by a newer request
      setAlerts(result.items);
      setTotal(result.total);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      // Stale-while-refresh: keep whatever's on screen, just flag the failed refresh.
      setError(true);
    }
  }, []);

  // Initial load + refetch whenever the active filter changes — always resets to the first page.
  useEffect(() => {
    setAlerts(null);
    setTotal(0);
    load(filter, PAGE_SIZE);
  }, [filter, load]);

  // 60s background sync, mirroring the overview screen's pattern. DECISION (binding, brief):
  // refetch reloads offset 0 with limit = max(what's currently loaded, PAGE_SIZE) — a single
  // fresh, internally-consistent fetch — rather than merging stale + fresh pages, so a user who
  // clicked "load more" keeps their loaded window across the periodic refresh instead of it
  // silently collapsing back to PAGE_SIZE.
  useEffect(() => {
    const id = setInterval(() => {
      load(filter, Math.max(loadedCountRef.current, PAGE_SIZE));
    }, REFRESH_MS);
    return () => clearInterval(id);
  }, [filter, load]);

  // A live WS alert event (any alert, not necessarily matching the current filter) means the
  // list may be stale — refetch immediately instead of waiting out the 60s background sync.
  // Same loaded-window-preserving reload as the background sync above.
  useEffect(() => {
    if (!lastAlert) return;
    load(filter, Math.max(loadedCountRef.current, PAGE_SIZE));
    // Intentionally re-runs only on a new WS event, not on every filter change (the effect
    // above already covers that case).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastAlert]);

  async function handleLoadMore() {
    if (!alerts) return;
    const requestId = ++requestSeq.current;
    setLoadingMore(true);
    try {
      const result = await apiFetch<AlertsListResponse>(
        `/api/alerts?filter=${filter}&limit=${PAGE_SIZE}&offset=${alerts.length}`,
      );
      if (requestId !== requestSeq.current) return;
      setAlerts((prev) => (prev ? [...prev, ...result.items] : result.items));
      setTotal(result.total);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      setError(true);
    } finally {
      if (requestId === requestSeq.current) setLoadingMore(false);
    }
  }

  async function handleAck(id: number) {
    const updated = await apiFetch<AlertItem>(`/api/alerts/${id}/ack`, { method: "POST" });
    setAlerts((prev) => prev?.map((a) => (a.id === id ? updated : a)) ?? prev);
  }

  const canAck = user?.role !== "executive";
  const hasMore = alerts !== null && alerts.length < total;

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

      {hasMore && (
        <div className="flex justify-center pt-2">
          <button
            type="button"
            onClick={handleLoadMore}
            disabled={loadingMore}
            className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
          >
            {loadingMore ? "טוען…" : "טען עוד"}
          </button>
        </div>
      )}
    </div>
  );
}
