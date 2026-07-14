import type { ActionRef, EvidenceRef, FeedItemOut } from "../api/types";
import FeedItem from "./FeedItem";

/**
 * Plan 10 Task 9: the situation view's primary element — the action-feed spine. Renders the
 * `מה דורש ממני טיפול (<n>)` header + one `FeedItem` per `FeedItemOut`, or a friendly empty state
 * when nothing needs attention (e.g. a healthy leaf scope, or an executive/technician with a
 * fully-nulled action set still sees zero items only when the feed itself is empty).
 */
interface IssueFeedProps {
  items: FeedItemOut[];
  onDrill: (targetScope: string) => void;
  onAction: (action: ActionRef) => void;
  onEvidence: (ev: EvidenceRef) => void;
}

export default function IssueFeed({ items, onDrill, onAction, onEvidence }: IssueFeedProps) {
  return (
    <section>
      <h2 className="mb-3 text-lg font-bold text-slate-900">מה דורש ממני טיפול ({items.length})</h2>
      {items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          אין פריטים הדורשים טיפול
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <FeedItem key={item.id} item={item} onDrill={onDrill} onAction={onAction} onEvidence={onEvidence} />
          ))}
        </div>
      )}
    </section>
  );
}
