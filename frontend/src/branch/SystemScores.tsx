import type { BranchHealth } from "../api/types";
import { BAND_TEXT_CLASS } from "../overview/band";

type SystemKey = keyof BranchHealth["systems"];

const SYSTEM_ORDER: SystemKey[] = ["hvac", "electrical", "ups", "environment"];

// PRD §4.1 verbatim Hebrew labels, in display order.
const SYSTEM_LABEL: Record<SystemKey, string> = {
  hvac: "מיזוג אוויר",
  electrical: "לוח חשמל ואיכות רשת",
  ups: "UPS וחשמל חירום",
  environment: "סביבה, מים ותאורה",
};

interface SystemScoresProps {
  systems: BranchHealth["systems"];
  notes: Record<string, string>;
}

/** PRD §4.1 four sub-score tiles: one per building system, in fixed order. */
export default function SystemScores({ systems, notes }: SystemScoresProps) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {SYSTEM_ORDER.map((key) => {
        const system = systems[key];
        return (
          <div
            key={key}
            data-testid={`system-tile-${key}`}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
          >
            <p className="text-sm text-slate-500">{SYSTEM_LABEL[key]}</p>
            <p className={`mt-1 text-2xl font-bold ${BAND_TEXT_CLASS[system.band]}`}>
              {system.score.toFixed(1)}
            </p>
            <p className="mt-1 text-xs text-slate-500">{notes[key]}</p>
          </div>
        );
      })}
    </div>
  );
}
