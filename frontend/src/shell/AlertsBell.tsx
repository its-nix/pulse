import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../api/client";
import type { AlertItem, AlertSeverity, AlertsListResponse } from "../api/types";
import { relativeTimeHe } from "../lib/time";
import { BAND_DOT_CLASS } from "../overview/band";

/**
 * Alerts bell + dropdown panel (client request: "alerts as a LIST behind a bell icon", no push
 * popups). Rendered in the top bar on both desktop and mobile. The count badge reuses the
 * WS-driven live `alertsCount` the Header already receives; the list itself is fetched lazily
 * from `GET /api/alerts?filter=open` the first time (and every time) the panel opens, so it's
 * always fresh without holding a second live subscription.
 */

/** Severity → dot color. Reuses `band.ts` red/orange; `info` maps to blue (no band equivalent). */
const SEVERITY_DOT_CLASS: Record<AlertSeverity, string> = {
  critical: BAND_DOT_CLASS.red,
  warning: BAND_DOT_CLASS.orange,
  info: "bg-blue-500",
};

/** Cap the rendered rows so a huge open-alert backlog can't blow up the dropdown. */
const MAX_ROWS = 30;

interface AlertsBellProps {
  /** Live open-alert count (WS-driven), shown as the badge on the bell. */
  alertsCount?: number;
}

export default function AlertsBell({ alertsCount = 0 }: AlertsBellProps) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AlertItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  // Fetch the open-alerts list whenever the panel opens (fresh each time).
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(false);
    apiFetch<AlertsListResponse>("/api/alerts?filter=open")
      .then((res) => {
        if (cancelled) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  // Close on Escape and on an outside click while the panel is open.
  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    function onPointerDown(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("mousedown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("mousedown", onPointerDown);
    };
  }, [open]);

  function handleRowClick(item: AlertItem) {
    setOpen(false);
    navigate(`/situation?scope=${encodeURIComponent(`branch:${item.branch_id}`)}`);
  }

  const badgeLabel = alertsCount > 99 ? "99+" : String(alertsCount);
  const rows = items?.slice(0, MAX_ROWS) ?? [];
  const now = new Date();

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        aria-label="התראות"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="relative rounded p-1 text-slate-700 hover:bg-slate-100"
      >
        <svg
          width={24}
          height={24}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
        </svg>
        {alertsCount > 0 && (
          <span
            data-testid="alerts-bell-badge"
            className="absolute -top-1 -end-1 flex min-w-[1.1rem] items-center justify-center rounded-full bg-red-600 px-1 text-[0.65rem] font-bold leading-4 text-white"
          >
            {badgeLabel}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="התראות פתוחות"
          className="fixed left-1/2 top-16 z-40 flex max-h-[70vh] w-80 max-w-[calc(100vw-2rem)] -translate-x-1/2 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg"
        >
          <div className="flex items-center justify-between border-b px-4 py-2">
            <span className="text-sm font-semibold text-slate-900">התראות פתוחות</span>
            {items && total > 0 && (
              <span className="text-xs text-slate-500">{total}</span>
            )}
          </div>

          <div className="overflow-y-auto">
            {loading && (
              <p className="px-4 py-6 text-center text-sm text-slate-500" role="status">
                טוען…
              </p>
            )}
            {!loading && error && (
              <p className="px-4 py-6 text-center text-sm text-slate-500">
                שגיאה בטעינת ההתראות
              </p>
            )}
            {!loading && !error && items && items.length === 0 && (
              <p className="px-4 py-6 text-center text-sm text-slate-500">
                אין התראות פתוחות
              </p>
            )}
            {!loading && !error && rows.length > 0 && (
              <ul>
                {rows.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => handleRowClick(item)}
                      className="flex w-full items-start gap-2 border-b px-4 py-3 text-right last:border-b-0 hover:bg-slate-50"
                    >
                      <span
                        aria-hidden="true"
                        className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${SEVERITY_DOT_CLASS[item.severity]}`}
                      />
                      <span className="flex-1">
                        <span className="flex items-baseline justify-between gap-2">
                          <span className="text-xs text-slate-500">{item.branch_name}</span>
                          <span className="shrink-0 text-xs text-slate-400">
                            {relativeTimeHe(item.opened_at, now)}
                          </span>
                        </span>
                        <span className="mt-0.5 block text-sm font-semibold text-slate-900">
                          {item.title}
                        </span>
                        {item.recommended_action && (
                          <span className="mt-0.5 block text-xs text-slate-600">
                            {item.recommended_action}
                          </span>
                        )}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {!loading && !error && items && total > rows.length && (
              <p className="px-4 py-2 text-center text-xs text-slate-400">
                מוצגות {rows.length} מתוך {total}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
