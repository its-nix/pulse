import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/client";
import type { BranchListItem, Insight, InsightsListResponse, SlaGroup } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import InsightCardView from "./InsightCardView";
import SlaChart from "./SlaChart";

const REFRESH_MS = 60_000;

/** PRD table 1: convert/dismiss are national/regional-manager actions only (identical role set
 * to `app.api.insights`'s `_CONVERT_ROLES`/`_DISMISS_ROLES` — showing the buttons to a role the
 * backend would 403 would just be a dead click). */
const MANAGE_ROLES = new Set(["national_manager", "regional_manager"]);

/** PRD §7 AI Insights screen: weekly-summary hero, insight card grid, SLA-compliance chart. */
export default function InsightsPage() {
  const { user } = useAuth();
  const [data, setData] = useState<InsightsListResponse | null>(null);
  const [sla, setSla] = useState<SlaGroup[] | null>(null);
  const [branches, setBranches] = useState<BranchListItem[] | null>(null);
  const [error, setError] = useState(false);
  // Fleet-wide cards keep `branch_id === null` forever (see `app.models.insight` docstring) —
  // the only way to know which branch a JUST-converted fleet-wide card now links to is the
  // convert response itself, so it's kept here for the remainder of this page's session.
  const [resolvedBranch, setResolvedBranch] = useState<Record<number, number>>({});

  // Same request-sequence guard `AlertsPage`/`BranchPage` use — this codebase has had 3
  // stale-fetch bugs from an out-of-order response overwriting a newer one (60s background
  // refresh racing an initial/filter-driven load).
  const requestSeq = useRef(0);

  const load = useCallback(async () => {
    const requestId = ++requestSeq.current;
    try {
      const [insightsResult, slaResult] = await Promise.all([
        apiFetch<InsightsListResponse>("/api/insights"),
        apiFetch<SlaGroup[]>("/api/insights/sla"),
      ]);
      if (requestId !== requestSeq.current) return;
      setData(insightsResult);
      setSla(slaResult);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      setError(true);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Branch list for the convert dialog's fleet-wide branch picker — fetched once, independent
  // of the 60s insights/SLA refresh cycle.
  useEffect(() => {
    apiFetch<BranchListItem[]>("/api/branches")
      .then(setBranches)
      .catch(() => setBranches(null));
  }, []);

  useEffect(() => {
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [load]);

  function handleConverted(insight: Insight, workOrderBranchId: number) {
    if (insight.branch_id === null) {
      setResolvedBranch((prev) => ({ ...prev, [insight.id]: workOrderBranchId }));
    }
    setData((prev) =>
      prev
        ? {
            ...prev,
            cards: prev.cards.map((c) => (c.id === insight.id ? insight : c)),
          }
        : prev,
    );
  }

  function handleDismissed(insightId: number) {
    setData((prev) => (prev ? { ...prev, cards: prev.cards.filter((c) => c.id !== insightId) } : prev));
  }

  const canManage = user?.role != null && MANAGE_ROLES.has(user.role);

  // Client-side breakdown of the loaded cards by Hebrew category label, preserving first-seen
  // order (e.g. "2 מגמת צי · 3 ניהול קבלנים · 1 אנרגיה").
  const categoryCounts: Array<[string, number]> = [];
  if (data) {
    const index = new Map<string, number>();
    for (const card of data.cards) {
      const at = index.get(card.category_label_he);
      if (at === undefined) {
        index.set(card.category_label_he, categoryCounts.length);
        categoryCounts.push([card.category_label_he, 1]);
      } else {
        categoryCounts[at][1] += 1;
      }
    }
  }

  return (
    <div className="space-y-4">
      {/* Plan 10 Task 12: bidirectional lens deep-link (spec A.4/A.5) — the situation feed links
          into this lens (a pattern-item's "הצג פירוט ↗"), so the loop closes back here. */}
      <Link to="/situation" className="text-sm text-blue-600 hover:underline">
        ← חזרה לתמונת מצב
      </Link>

      <div className="rounded-xl bg-slate-900 p-5 text-white shadow-sm">
        <p className="text-2xl font-bold">
          {data ? data.weekly_summary.actionable_count : 0} תובנות פעולה
        </p>
        <p className="mt-1 text-lg font-bold text-emerald-400">
          פוטנציאל מצטבר ₪{new Intl.NumberFormat("he-IL").format(data ? data.weekly_summary.total_potential_ils : 0)}
        </p>
        {categoryCounts.length > 0 && (
          <p
            data-testid="insights-category-strip"
            className="mt-2 text-sm text-slate-300"
          >
            {categoryCounts.map(([label, count]) => `${count} ${label}`).join(" · ")}
          </p>
        )}
      </div>

      {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}

      {data === null ? null : data.cards.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          אין תובנות פעולה כרגע
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.cards.map((insight) => (
            <InsightCardView
              key={insight.id}
              insight={insight}
              branches={branches}
              canManage={canManage}
              resolvedBranchId={resolvedBranch[insight.id]}
              onConverted={handleConverted}
              onDismissed={handleDismissed}
            />
          ))}
        </div>
      )}

      <SlaChart data={sla ?? []} />
    </div>
  );
}
