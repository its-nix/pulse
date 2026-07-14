import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiFetch } from "../api/client";
import type { SituationOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { defaultScopeFor } from "./scope";

// Global Constraints (Plan 10): background refresh cadence, matching InsightsPage/BranchPage's
// 60s sync interval.
const REFRESH_MS = 60_000;

/**
 * Plan 10 Task 7: the situation module's entry point (`/situation?scope=`) — this is the SHELL.
 * It resolves the role-defaulted landing scope, fetches `GET /api/situation`, and renders a
 * MINIMAL placeholder tree proving data loads + role-default routing works. T8-T11 replace the
 * stub divs below with the real `VerdictBanner`/`IssueFeed`/`ScopeRail`/`EvidenceDrawer`.
 */
export default function SituationView() {
  const { user } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const scope = searchParams.get("scope");

  const [data, setData] = useState<SituationOut | null>(null);
  const [error, setError] = useState(false);

  // Same request-sequence guard InsightsPage/DemoPage use — guards the 60s poll (and a scope
  // change racing a still-in-flight fetch for the previous scope) against an out-of-order
  // response overwriting a newer one.
  const requestSeq = useRef(0);

  // No `?scope=` yet: land the user on their role default (mirrors BranchPage's "no id in the
  // URL -> navigate to the first branch" redirect, branch/BranchPage.tsx:31-68).
  useEffect(() => {
    if (scope || !user) return;
    navigate(`/situation?scope=${encodeURIComponent(defaultScopeFor(user))}`, { replace: true });
  }, [scope, user, navigate]);

  const load = useCallback(async (targetScope: string) => {
    const requestId = ++requestSeq.current;
    try {
      const result = await apiFetch<SituationOut>(`/api/situation?scope=${encodeURIComponent(targetScope)}`);
      if (requestId !== requestSeq.current) return; // superseded by a newer request
      setData(result);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      // Stale-while-refresh: keep whatever's on screen (if any), just flag the failed fetch.
      setError(true);
    }
  }, []);

  // Initial load + 60s poll for the current scope, cleaned up (and restarted) on scope change —
  // same shape as DemoPage's refresh/poll effect.
  useEffect(() => {
    if (!scope) return;
    load(scope);
    const id = setInterval(() => load(scope), REFRESH_MS);
    return () => clearInterval(id);
  }, [scope, load]);

  if (!scope) return null; // role-default redirect effect above still in flight

  if (data === null) {
    if (error) {
      return (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          שגיאה בטעינת הנתונים
        </div>
      );
    }
    return (
      <div role="status" className="flex justify-center py-16 text-slate-500">
        טוען…
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <nav aria-label="פירורי לחם" className="text-sm text-slate-500">
        {data.breadcrumb.map((crumb, i) => (
          <span key={crumb.scope}>
            {i > 0 && " › "}
            {crumb.label}
          </span>
        ))}
      </nav>

      {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}

      {/* Placeholder tree (T8-T11 replace these stubs with VerdictBanner/IssueFeed/ScopeRail). */}
      <div data-testid="verdict-stub">
        {data.verdict.title} — {data.verdict.sentence}
      </div>
      <div data-testid="feed-count">{data.feed.length}</div>
      <div data-testid="rail-title">{data.rail.children_title}</div>
    </div>
  );
}
