import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { BranchListItem, DemoState, DemoStorylineCatalogEntry } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import ActiveRunsList from "./ActiveRunsList";
import NotificationTools from "./NotificationTools";
import OutagePanel from "./OutagePanel";
import ResetPanel from "./ResetPanel";
import TriggerScenarioForm from "./TriggerScenarioForm";

/** The role gate for `/demo` (Plan 7 Task 5 brief, spec §4.7) — also the role `Header.tsx` checks
 * to show/hide the "פאנל הדגמה" link. */
export const NATIONAL_MANAGER_ROLE = "national_manager";

const POLL_MS = 5_000;

function DemoDenied() {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
      אין הרשאה לצפות בעמוד זה
    </div>
  );
}

/**
 * The demo panel's authenticated content — split out from `DemoPage` so the role check above it
 * can early-return `DemoDenied` without conditionally calling hooks (the poll/branches effects
 * below only ever mount once the role gate has already passed).
 */
function DemoPageContent() {
  const [state, setState] = useState<DemoState | null>(null);
  const [branches, setBranches] = useState<BranchListItem[]>([]);
  const [storylines, setStorylines] = useState<DemoStorylineCatalogEntry[]>([]);
  const [error, setError] = useState(false);

  // Guards the 5s poll against an out-of-order response landing after a newer one (or after
  // unmount) — same request-sequence pattern AlertsPage.load()/WorkPlanModule.load() use.
  const requestSeq = useRef(0);

  const refresh = useCallback(async () => {
    const requestId = ++requestSeq.current;
    try {
      const result = await apiFetch<DemoState>("/api/demo/state");
      if (requestId !== requestSeq.current) return; // superseded by a newer request
      setState(result);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      // Stale-while-refresh: keep whatever's on screen, just flag the failed poll.
      setError(true);
    }
  }, []);

  // Initial load + 5s poll while the page is mounted (Task 5 brief), cleaned up on unmount.
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  // Branch list for the trigger/outage forms' selects — loaded once, not part of the poll.
  useEffect(() => {
    let cancelled = false;
    apiFetch<BranchListItem[]>("/api/branches")
      .then((result) => {
        if (!cancelled) setBranches(result);
      })
      .catch(() => {
        /* selects just stay empty/"loading" — the 5s state poll still surfaces its own error */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Storyline catalog for the trigger form's select — loaded once, not part of the poll. Backend-
  // served (Plan 8 Task 6; Plan 7 final-review mandate 4) instead of the previous hand-kept
  // `demo/storylines.ts` duplicate, so it can never drift from `app.demo.storylines.STORYLINES`.
  useEffect(() => {
    let cancelled = false;
    apiFetch<DemoStorylineCatalogEntry[]>("/api/demo/storylines")
      .then((result) => {
        if (!cancelled) setStorylines(result);
      })
      .catch(() => {
        /* select just stays "loading" — same convention as the branches fetch above */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-bold">פאנל הדגמה</h2>
        <p className="text-xs text-slate-500">כלי הדגמה לניהול תרחישים, ניתוקים, התראות ואיפוס — מנהל ארצי בלבד</p>
      </div>

      {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}

      <TriggerScenarioForm branches={branches} storylines={storylines} onTriggered={refresh} />
      <ActiveRunsList runs={state?.runs ?? []} onChanged={refresh} />
      <OutagePanel branches={branches} outageBranches={state?.outage_branches ?? []} onChanged={refresh} />
      <NotificationTools quietHoursActive={state?.quiet_hours_active ?? false} />
      <ResetPanel onReset={refresh} />
    </div>
  );
}

/** `/demo` (Plan 7 Task 5, spec §4.7): national-manager-only, not in `TabNav` — reached only via
 * the small header link (`shell/Header.tsx`) or direct navigation. Every other role gets a
 * compact denial view resolved purely from the auth context (no server round-trip). */
export default function DemoPage() {
  const { user } = useAuth();
  if (user?.role !== NATIONAL_MANAGER_ROLE) return <DemoDenied />;
  return <DemoPageContent />;
}
