import type { ActionRef, Band, EvidenceRef, FeedItemOut } from "../api/types";
import { BAND_TEXT_CLASS } from "../overview/band";

/**
 * Plan 10 Task 9: the action-feed spine's row renderer. `IssueFeed` renders one `FeedItem` per
 * `FeedItemOut`, dispatched by `item.kind` into one of four visual variants (leaf alert/forecast,
 * aggregate scope, aggregate pattern) — see the task's mock-branch/mock-national references.
 */

const SEVERITY_DOT_CLASS: Record<string, string> = {
  critical: "bg-red-500",
  warning: "bg-orange-500",
  info: "bg-blue-500",
};

const SEVERITY_TAG_CLASS: Record<string, string> = {
  critical: "bg-red-50 text-red-700",
  warning: "bg-orange-50 text-orange-700",
  info: "bg-blue-50 text-blue-700",
};

const SEVERITY_TAG_LABEL: Record<string, string> = {
  critical: "קריטי",
  warning: "אזהרה",
  info: "מידע",
};

interface FeedItemProps {
  item: FeedItemOut;
  onDrill: (targetScope: string) => void;
  onAction: (action: ActionRef) => void;
  onEvidence: (ev: EvidenceRef) => void;
}

export default function FeedItem({ item, onDrill, onAction, onEvidence }: FeedItemProps) {
  // Pattern items get the purple "AI insight" dot regardless of their (always "info") severity;
  // everything else colors by severity, matching the approved mocks.
  const dotClass = item.kind === "pattern" ? "bg-purple-500" : (SEVERITY_DOT_CLASS[item.severity] ?? "bg-slate-400");

  return (
    <div
      data-testid={`feed-item-${item.id}`}
      className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="flex items-start gap-2">
        <span aria-hidden="true" className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${dotClass}`} />
        <div className="min-w-0 flex-1">
          {(item.kind === "alert" || item.kind === "forecast") && (
            <LeafBody item={item} onAction={onAction} onEvidence={onEvidence} />
          )}
          {item.kind === "scope" && <ScopeBody item={item} onDrill={onDrill} />}
          {item.kind === "pattern" && <PatternBody item={item} onAction={onAction} />}
        </div>
      </div>
    </div>
  );
}

/** alert / forecast leaf variant: title + severity tag, context, narration, recommended-action
 * box, primary-action button (hidden when null — executive read-only), evidence link, and (for
 * forecast) the eta_label on the far side. */
function LeafBody({
  item,
  onAction,
  onEvidence,
}: {
  item: FeedItemOut;
  onAction: (action: ActionRef) => void;
  onEvidence: (ev: EvidenceRef) => void;
}) {
  return (
    <>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-bold text-slate-900">{item.title}</p>
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                SEVERITY_TAG_CLASS[item.severity] ?? "bg-slate-100 text-slate-600"
              }`}
            >
              {SEVERITY_TAG_LABEL[item.severity] ?? item.severity}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">{item.context}</p>
        </div>
        {item.kind === "forecast" && item.eta_label && (
          <span className="shrink-0 text-xs text-slate-400">{item.eta_label}</span>
        )}
      </div>

      {item.narration && <p className="mt-2 text-sm text-slate-700">{item.narration}</p>}

      {item.recommended_action && (
        <div className="mt-2 rounded-lg border border-dashed border-slate-300 bg-slate-50 p-2 text-sm text-slate-700">
          פעולה מומלצת: {item.recommended_action}
        </div>
      )}

      <div className="mt-3 flex items-center gap-3">
        {item.primary_action && (
          <button
            type="button"
            onClick={() => onAction(item.primary_action as ActionRef)}
            className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {item.primary_action.label}
          </button>
        )}
        {item.evidence && (
          <button
            type="button"
            onClick={() => onEvidence(item.evidence as EvidenceRef)}
            className="text-sm text-blue-700 underline hover:text-blue-900"
          >
            הצג נתונים ↗
          </button>
        )}
      </div>
    </>
  );
}

/** scope aggregate variant: branch name + band-colored score badge, worst-issue context, and a
 * drill-in link to the branch's own situation scope. */
function ScopeBody({ item, onDrill }: { item: FeedItemOut; onDrill: (targetScope: string) => void }) {
  const band = (item.band ?? "green") as Band;
  return (
    <div className="flex items-start justify-between gap-2">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-bold text-slate-900">{item.title}</p>
          <span
            data-testid="score-badge"
            className={`rounded-full bg-slate-100 px-2 py-0.5 text-xs font-bold ${BAND_TEXT_CLASS[band]}`}
          >
            {item.score ?? "—"}
          </span>
        </div>
        <p className="mt-0.5 text-xs text-slate-500">{item.context}</p>
      </div>
      {item.target_scope && (
        <button
          type="button"
          onClick={() => onDrill(item.target_scope as string)}
          className="shrink-0 text-sm text-blue-700 underline hover:text-blue-900"
        >
          היכנס לסניף ↗
        </button>
      )}
    </div>
  );
}

/** pattern aggregate variant: AI insight card — title + "תובנת AI" tag, context (body ·
 * category), ₪ value, a purple convert-to-work-plan button, and a deep-link into the item's
 * `lens` (represented as an `open_insight_lens` action kind carrying `item.lens` —
 * `SituationView`/T11 routes "energy" items to `/energy` and everything else to `/insights`,
 * per Plan 10 review A.4). */
function PatternBody({ item, onAction }: { item: FeedItemOut; onAction: (action: ActionRef) => void }) {
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-bold text-slate-900">{item.title}</p>
        <span className="rounded-full bg-purple-50 px-2 py-0.5 text-xs font-medium text-purple-700">
          תובנת AI
        </span>
      </div>
      <p className="mt-0.5 text-xs text-slate-500">{item.context}</p>
      {item.value_ils != null && <p className="mt-1 text-sm font-bold text-slate-900">₪{item.value_ils}</p>}
      <div className="mt-3 flex items-center gap-3">
        {item.primary_action && (
          <button
            type="button"
            onClick={() => onAction({ ...item.primary_action, lens: item.lens } as ActionRef)}
            className="rounded-lg bg-purple-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-purple-700 disabled:opacity-50"
          >
            {item.primary_action.label}
          </button>
        )}
        <button
          type="button"
          onClick={() =>
            onAction({
              kind: "open_insight_lens",
              label: "פירוט",
              insight_id: item.primary_action?.insight_id ?? null,
              lens: item.lens,
            })
          }
          className="text-sm text-blue-700 underline hover:text-blue-900"
        >
          הצג פירוט ↗
        </button>
      </div>
    </div>
  );
}
