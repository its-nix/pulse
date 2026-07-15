import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type { ActionRef, BranchTileOut, EvidenceRef, SituationOut, WorkOrderOut } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import Breadcrumb from "./Breadcrumb";
import BranchPicker from "./BranchPicker";
import BranchTrafficGrid from "./BranchTrafficGrid";
import EvidenceDrawer from "./EvidenceDrawer";
import FleetSnapshot from "./FleetSnapshot";
import IssueFeed from "./IssueFeed";
import ScopeRail from "./ScopeRail";
import { defaultScopeFor } from "./scope";
import VerdictBanner from "./VerdictBanner";

// Global Constraints (Plan 10): background refresh cadence, matching InsightsPage/BranchPage's
// 60s sync interval.
const REFRESH_MS = 60_000;

/**
 * Plan 10 Task 11: the situation module's entry point (`/situation?scope=`) — resolves the
 * role-defaulted landing scope, fetches `GET /api/situation`, and renders the real frame:
 * breadcrumb + verdict banner + a two-column layout (the action-feed spine and the secondary
 * rail) + the on-demand evidence drawer. T7's placeholder stub tree is gone.
 */
export default function SituationView() {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const scope = searchParams.get("scope");

  const [data, setData] = useState<SituationOut | null>(null);
  // Last-known aggregate branch list (national/region carry it; a leaf/branch response doesn't).
  // Cached so the branch picker keeps working after a drill INTO a branch scope.
  const [branchList, setBranchList] = useState<BranchTileOut[]>([]);
  const [error, setError] = useState(false);
  const [evidence, setEvidence] = useState<EvidenceRef | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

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
      // Keep the picker's option list fresh from the newest aggregate response; a leaf response
      // carries no branches, so retain the last-known list instead of blanking the picker.
      if (result.branches && result.branches.length > 0) setBranchList(result.branches);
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

  // Drilling in/out (breadcrumb, feed drill links, rail child tiles) navigates by rewriting
  // `?scope=`, which re-triggers the load effect above for the new scope.
  const goToScope = useCallback(
    (targetScope: string) => {
      setSearchParams({ scope: targetScope });
    },
    [setSearchParams],
  );

  // Dispatches a feed item's `primary_action` by kind (T9's FeedItem/PatternBody supply the
  // ActionRef; SituationView owns the actual side effect). Mirrors AlertCard's
  // try/catch-ApiError/finally shape for the mutating branch.
  const handleAction = useCallback(
    async (action: ActionRef) => {
      setActionError(null);
      switch (action.kind) {
        case "service_call": {
          if (action.alert_id == null) return;
          try {
            await apiFetch<WorkOrderOut>(`/api/alerts/${action.alert_id}/service-call`, { method: "POST" });
            if (scope) await load(scope); // refresh the feed so the item reflects the new status
          } catch (err) {
            setActionError(err instanceof ApiError ? err.detail : "שגיאה בפתיחת קריאת שירות");
          }
          break;
        }
        case "convert_insight":
        case "open_insight_lens":
          // T11 scope: the full inline ConvertDialog is out of scope for this task — routing to
          // the item's lens satisfies the bidirectional deep-link requirement (spec A.4): energy-
          // category insights deep-link to the Energy lens, every other insight to Insights.
          navigate(action.lens === "energy" ? "/energy" : "/insights");
          break;
        case "work_order":
          if (action.branch_id != null) {
            goToScope(`branch:${action.branch_id}`);
          }
          break;
        default:
          break;
      }
    },
    [scope, load, navigate, goToScope],
  );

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

  // ScopeRail only mounts the branch-scope WorkPlanModule when the resolved scope is a branch —
  // region/national/mywork/equipment scopes get `null` and render the aggregate work-status trio.
  //
  // `scope.id` is NOT a bare numeric id — it's the full raw `?scope=` string the backend resolved
  // to (`_resolved_scope_id` in `backend/app/api/situation.py`: `"branch:5"`, `"region:צפון"`,
  // `"national"`, `"equipment:9"`, `"mywork"`). `Number("branch:5")` is `NaN`; only ever parse the
  // numeric id out of the `"branch:<id>"` prefix, and only when the level actually is branch.
  const branchIdMatch = data.scope.level === "branch" ? /^branch:(\d+)$/.exec(data.scope.id) : null;
  const branchIdFromScope = branchIdMatch ? Number(branchIdMatch[1]) : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Breadcrumb crumbs={data.breadcrumb} onNavigate={goToScope} />
        <BranchPicker branches={branchList} currentBranchId={branchIdFromScope} onDrill={goToScope} />
      </div>

      {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}
      {actionError && <p className="text-xs text-red-600">{actionError}</p>}

      <VerdictBanner verdict={data.verdict} />

      {data.snapshot && <FleetSnapshot snapshot={data.snapshot} />}
      {(data.branches?.length ?? 0) > 0 && (
        <BranchTrafficGrid branches={data.branches} onDrill={goToScope} />
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[2fr_1fr]">
        <IssueFeed items={data.feed} onDrill={goToScope} onAction={handleAction} onEvidence={setEvidence} />
        <ScopeRail rail={data.rail} scopeLevel={data.scope.level} branchId={branchIdFromScope} onDrill={goToScope} />
      </div>

      <EvidenceDrawer evidence={evidence} onClose={() => setEvidence(null)} />
    </div>
  );
}
