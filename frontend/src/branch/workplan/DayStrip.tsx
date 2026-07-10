import type { DayStripEntry } from "../../api/types";

/** `"2026-07-08"` -> `"8.7"` (day.month, no leading zeros — compact for the strip's narrow tiles). */
function formatDateShort(iso: string): string {
  const [, m, d] = iso.split("-");
  return `${Number(d)}.${Number(m)}`;
}

interface DayStripProps {
  strip: DayStripEntry[];
  /** The currently-queried day (echoed back by the API); drives the red selection frame. */
  selectedDay: string;
  /** Today's date in Israel local time, computed client-side; drives the "today" emphasis. */
  todayDay: string;
  onSelect: (day: string) => void;
}

/**
 * PRD §4.3 day strip: 7 days (day-3..day+3, server-computed), each showing weekday + date +
 * work count. Today is visually emphasized but still selectable; the selected day gets a red
 * frame — both styles can apply to the same tile (today happens to also be selected).
 */
export default function DayStrip({ strip, selectedDay, todayDay, onSelect }: DayStripProps) {
  return (
    <div role="tablist" aria-label="בחירת יום" className="flex gap-2 overflow-x-auto pb-1">
      {strip.map((entry) => {
        const isSelected = entry.day === selectedDay;
        const isToday = entry.day === todayDay;
        return (
          <button
            key={entry.day}
            type="button"
            role="tab"
            aria-selected={isSelected}
            data-testid={`day-strip-${entry.day}`}
            data-today={isToday}
            onClick={() => onSelect(entry.day)}
            className={`flex min-w-[68px] flex-col items-center gap-0.5 rounded-xl border px-3 py-2 text-sm transition-colors ${
              isSelected ? "border-red-500 ring-2 ring-red-400" : "border-slate-200"
            } ${isToday ? "bg-amber-50 font-bold text-amber-900" : "bg-white text-slate-700"}`}
          >
            {isToday && <span className="text-[10px] font-bold text-amber-700">היום</span>}
            <span>{entry.weekday_he}</span>
            <span className="text-xs text-slate-500">{formatDateShort(entry.day)}</span>
            <span className="mt-0.5 rounded-full bg-slate-100 px-1.5 text-xs font-medium text-slate-600">
              {entry.count}
            </span>
          </button>
        );
      })}
    </div>
  );
}
