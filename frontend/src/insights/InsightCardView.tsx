import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type {
  BranchListItem,
  Insight,
  InsightConvertRequest,
  InsightConvertResponse,
} from "../api/types";
import ConvertDialog from "./ConvertDialog";
import { insightIcon } from "./icons";
import { relativeTimeHe } from "../lib/time";

const ilsFormatter = new Intl.NumberFormat("he-IL");
const kwhFormatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 1 });

/** Defensive readers for the untyped `insight.figures` JSONB grounding map (shape varies by
 * category — see `backend/app/insights/generate.py`). Every access goes through these so a
 * missing/malformed key renders nothing rather than crashing the card. */
function asNum(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}
function asRecord(v: unknown): Record<string, unknown> | null {
  return typeof v === "object" && v !== null && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : null;
}

interface InsightCardViewProps {
  insight: Insight;
  branches: BranchListItem[] | null;
  canManage: boolean;
  /** Optimistic fallback for the instant right after a THIS-session conversion, before the
   * convert response's `insight.linked_branch_id` has propagated through `InsightsPage`'s
   * state update — a fleet-wide card's own `branch_id` stays `null` forever (see
   * `app.models.insight` docstring). The durable, reload-surviving source is
   * `insight.linked_branch_id` (Task 6a fold-in, `linkBranchId` below); this prop only matters
   * for the render frame(s) between POST resolution and the parent re-render. See
   * `InsightsPage`'s doc comment for the full rationale. */
  resolvedBranchId?: number;
  onConverted: (insight: Insight, workOrderBranchId: number) => void;
  onDismissed: (insightId: number) => void;
}

/** One AI-insight card (PRD §7): category icon+tag, title, body, bold value line, convert/dismiss. */
export default function InsightCardView({
  insight,
  branches,
  canManage,
  resolvedBranchId,
  onConverted,
  onDismissed,
}: InsightCardViewProps) {
  const [showConvert, setShowConvert] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflictLinked, setConflictLinked] = useState(false);

  const isLinked = insight.linked_work_order_id !== null || conflictLinked;
  // branch_id: branch-scoped card's own branch. linked_branch_id: durable, reload-surviving
  // source for a fleet-wide card (Task 6a fold-in — see the `Insight` type doc comment).
  // resolvedBranchId: in-session optimistic fallback only (see prop doc comment above).
  const linkBranchId = insight.branch_id ?? insight.linked_branch_id ?? resolvedBranchId;

  // --- grounding "figures" breakdown (surfaces backend data the card used to drop) ----------
  // `figures` is an untyped Record<string, unknown> whose keys vary by category; read every key
  // through asNum/asRecord so a missing/renamed key just renders less, never crashes.
  const figures = insight.figures ?? {};
  const figCount = asNum(figures.count);
  const figureParts: string[] = [];
  let topBranches: Array<[string, number]> = [];

  if (insight.category === "energy") {
    const totalKwh = asNum(figures.total_off_hours_excess_kwh);
    const tariff = asNum(figures.tariff_ils_per_kwh);
    if (figCount !== null) figureParts.push(`${figCount} סניפים`);
    if (totalKwh !== null) figureParts.push(`${kwhFormatter.format(totalKwh)} קוט"ש עודף`);
    if (tariff !== null) figureParts.push(`₪${tariff}/קוט"ש`);
    const byBranch = asRecord(figures.off_hours_excess_kwh_by_branch);
    if (byBranch) {
      topBranches = Object.entries(byBranch)
        .map(([id, kwh]) => [id, asNum(kwh)] as [string, number | null])
        .filter((entry): entry is [string, number] => entry[1] !== null)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 3);
    }
  } else if (insight.category === "fleet_trend" || insight.category === "bulk_procurement") {
    // fleet_trend carries per_unit_ils; bulk_procurement carries per_branch_ils — accept either.
    const perUnit = asNum(figures.per_unit_ils) ?? asNum(figures.per_branch_ils);
    if (figCount !== null) figureParts.push(`${figCount} סניפים`);
    if (perUnit !== null) figureParts.push(`₪${ilsFormatter.format(perUnit)} ליחידה`);
  }

  const hasFigures = figureParts.length > 0 || topBranches.length > 0;
  const relTime = insight.generated_at ? relativeTimeHe(insight.generated_at, new Date()) : null;

  const branchLabel = (id: string) =>
    branches?.find((b) => b.id === Number(id))?.name ?? `סניף ${id}`;

  async function handleConvert(body: InsightConvertRequest) {
    setBusy(true);
    setError(null);
    try {
      const result = await apiFetch<InsightConvertResponse>(`/api/insights/${insight.id}/convert`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setShowConvert(false);
      onConverted(result.insight, result.work_order.branch_id);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Already converted by someone else in the meantime — reflect the linked state inline
        // rather than leaving the dialog open on a POST that can never succeed now.
        setConflictLinked(true);
        setShowConvert(false);
        setError("כבר הומר");
      } else {
        setError(err instanceof ApiError ? err.detail : "שגיאה בהמרה לעבודה");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleDismiss() {
    setBusy(true);
    try {
      await apiFetch<Insight>(`/api/insights/${insight.id}/dismiss`, { method: "POST" });
      onDismissed(insight.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "שגיאה בהתעלמות");
      setBusy(false);
    }
  }

  return (
    <div
      data-testid={`insight-card-${insight.id}`}
      className="flex flex-col gap-2 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="flex items-center gap-2">
        <span aria-hidden="true">{insightIcon(insight.icon)}</span>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
          {insight.category_label_he}
        </span>
        {insight.branch_name && (
          <span className="text-xs text-slate-400">{insight.branch_name}</span>
        )}
        {relTime && (
          <span className="ms-auto text-xs text-slate-400" title={insight.generated_at}>
            נוצר {relTime}
          </span>
        )}
      </div>

      <p className="text-base font-bold text-slate-900">{insight.title}</p>
      <p className="text-sm text-slate-600">{insight.body}</p>

      {insight.value_ils !== null ? (
        <p className="text-sm font-bold text-emerald-700">₪{ilsFormatter.format(insight.value_ils)}</p>
      ) : insight.value_label !== null ? (
        <p className="text-sm font-bold text-emerald-700">{insight.value_label}</p>
      ) : null}

      {hasFigures && (
        <div
          data-testid={`insight-figures-${insight.id}`}
          className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-500"
        >
          {figureParts.length > 0 && (
            <p className="font-medium text-slate-600">{figureParts.join(" · ")}</p>
          )}
          {topBranches.length > 0 && (
            <ul className="mt-1 space-y-0.5">
              {topBranches.map(([id, kwh]) => (
                <li key={id} className="flex justify-between gap-2">
                  <span className="truncate">{branchLabel(id)}</span>
                  <span className="shrink-0 tabular-nums">
                    {kwhFormatter.format(kwh)} קוט"ש
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {isLinked ? (
        <p className="text-sm font-medium text-slate-500">
          הומר לעבודה
          {linkBranchId !== null && linkBranchId !== undefined && (
            <>
              {" · "}
              <Link to={`/branch?id=${linkBranchId}`} className="text-blue-600 hover:underline">
                לתוכנית העבודה
              </Link>
            </>
          )}
        </p>
      ) : (
        canManage && (
          <div className="mt-1 flex gap-2">
            <button
              type="button"
              onClick={() => {
                setShowConvert((v) => !v);
                setError(null);
              }}
              disabled={busy}
              className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              המר לעבודה
            </button>
            <button
              type="button"
              onClick={handleDismiss}
              disabled={busy}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:text-slate-900 disabled:opacity-50"
            >
              התעלם
            </button>
          </div>
        )
      )}

      {error && !showConvert && <p className="text-xs text-red-600">{error}</p>}

      {showConvert && (
        <ConvertDialog
          insight={insight}
          branches={branches}
          busy={busy}
          error={error}
          onCancel={() => {
            setShowConvert(false);
            setError(null);
          }}
          onSubmit={handleConvert}
        />
      )}
    </div>
  );
}
