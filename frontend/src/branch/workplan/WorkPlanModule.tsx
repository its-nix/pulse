import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../../api/client";
import type { WorkPlanOut } from "../../api/types";
import DayStrip from "./DayStrip";
import WorkCard from "./WorkCard";

const REFRESH_MS = 60_000;

/** Today's date as `YYYY-MM-DD` in Israel local time (matches the backend's day-boundary tz). */
function todayIsraelISO(): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jerusalem" }).formatToParts(new Date());
  const lookup = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${lookup.year}-${lookup.month}-${lookup.day}`;
}

interface WorkPlanModuleProps {
  branchId: number;
}

/**
 * PRD §4.3 work-plan module, mounted at the bottom of the branch screen: 7-day strip, daily
 * chips, discipline-grouped work cards.
 *
 * DECISION (binding, brief): rather than joining BranchPage's existing 60s summary/charts sync
 * (keyed only by `branchId`), this module owns its own independent day-keyed fetch + 60s
 * background refresh (`branchId` + `selectedDay`) — mirroring how AlertsPage already owns its
 * own independent 60s sync alongside the same overall pattern. Threading `selectedDay` up into
 * BranchPage just to share one interval would complicate that component for no real benefit.
 */
export default function WorkPlanModule({ branchId }: WorkPlanModuleProps) {
  const [plan, setPlan] = useState<WorkPlanOut | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const [error, setError] = useState(false);

  // `load` is shared by several independent triggers (branch switch, 60s interval, a day-strip
  // click, a card status update), so a plain per-effect `cancelled` closure can't guard them — a
  // request fired by one trigger can still land after a later request fired by another (e.g. a
  // branch-A response landing after branch B's fetch has already started, since WorkPlanModule
  // isn't remounted on branch switch). A request-sequence ref guards all of them uniformly, the
  // same pattern AlertsPage.load() uses: only the response to the most recently issued request is
  // ever applied.
  const requestSeq = useRef(0);

  const load = useCallback(
    async (day: string | null) => {
      const requestId = ++requestSeq.current;
      try {
        const query = day ? `?day=${day}` : "";
        const result = await apiFetch<WorkPlanOut>(`/api/branches/${branchId}/work-plan${query}`);
        if (requestId !== requestSeq.current) return; // superseded by a newer request
        setPlan(result);
        setSelectedDay(result.day);
        setError(false);
      } catch {
        if (requestId !== requestSeq.current) return;
        // Stale-while-refresh: keep whatever's on screen, just flag the failed refresh.
        setError(true);
      }
    },
    [branchId],
  );

  // Initial load (and reload from scratch on a branch switch) — no explicit day, backend
  // defaults to "today" (Israel).
  useEffect(() => {
    setPlan(null);
    setSelectedDay(null);
    load(null);
  }, [branchId, load]);

  // 60s background sync of the currently-selected day, keeping last-good data on a failed
  // refresh (mirrors BranchPage's/OverviewPage's stale-while-refresh pattern).
  useEffect(() => {
    const id = setInterval(() => {
      load(selectedDay);
    }, REFRESH_MS);
    return () => clearInterval(id);
  }, [selectedDay, load]);

  const today = todayIsraelISO();

  return (
    <section id="work-plan" aria-label="תוכנית עבודות" className="space-y-4">
      <h3 className="text-sm font-semibold text-slate-700">תוכנית עבודות</h3>

      {!plan ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          {error ? "שגיאה בטעינת תוכנית העבודות" : "טוען תוכנית עבודות..."}
        </div>
      ) : (
        <>
          <DayStrip strip={plan.strip} selectedDay={plan.day} todayDay={today} onSelect={load} />

          <p className="text-sm text-slate-600">
            {plan.chips.done} בוצעו · {plan.chips.in_progress} בביצוע · {plan.chips.planned} מתוכננות
          </p>

          {plan.groups.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
              <p>אין עבודות ליום זה</p>
              <Link
                to={`/situation?scope=${encodeURIComponent(`branch:${branchId}`)}`}
                className="mt-3 inline-block rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700"
              >
                תזמן עבודה
              </Link>
            </div>
          ) : (
            <div className="space-y-5">
              {plan.groups.map((group) => (
                <section key={group.discipline} aria-label={group.label_he}>
                  <h4 className="mb-2 text-sm font-semibold text-slate-700">{group.label_he}</h4>
                  <div className="space-y-3">
                    {group.orders.map((order) => (
                      <WorkCard key={order.id} order={order} onUpdated={() => load(selectedDay)} />
                    ))}
                  </div>
                </section>
              ))}
            </div>
          )}

          {error && <p className="text-xs text-orange-500">שגיאת רענון</p>}
        </>
      )}
    </section>
  );
}
