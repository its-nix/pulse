/** Shared band → styling/label lookups used across the overview screen. */
import type { Band, BranchSize } from "../api/types";

export const BAND_TEXT_CLASS: Record<Band, string> = {
  green: "text-emerald-700",
  orange: "text-orange-600",
  red: "text-red-600",
};

export const BAND_DOT_CLASS: Record<Band, string> = {
  green: "bg-emerald-500",
  orange: "bg-orange-500",
  red: "bg-red-500",
};

export const BAND_RING_STROKE: Record<Band, string> = {
  green: "#059669",
  orange: "#ea580c",
  red: "#dc2626",
};

/** PRD §3.2 legend: red bands additionally get a pulsing halo (motion-safe only). */
export const RED_HALO_CLASS = "ring-2 ring-red-400 motion-safe:animate-pulse";

/** What the band means you should DO, which is the only thing that makes a score worth showing.
 *
 * Added after the ICP review (2026-09-08): the facilities buyer asked what the action at 72 is
 * that differs from the action at 81, and until now the answer was "nothing" — the band drove
 * text colour, a dot colour, a ring stroke and a halo, and no behaviour. A number the operator
 * cannot triage is, in their words, worse than nothing. */
export const BAND_ACTION_HE: Record<Band, string> = {
  green: "המשך מעקב שוטף — אין פעולה נדרשת",
  orange: "תזמן טיפול מונע בתוך 7 ימים",
  red: "נדרשת פעולה מיידית — פתח קריאת שירות",
};

export const SIZE_LABEL: Record<BranchSize, string> = {
  small: "קטן",
  medium: "בינוני",
  large: "גדול",
};

// PRD §4.1 verbatim Hebrew labels for the four building systems, keyed by the backend's
// `Equipment.system` enum values. Shared by SystemScores (branch page) and the alerts center
// (Plan 5 Task 8), which both need to render the same system name for the same key.
export const SYSTEM_LABEL: Record<string, string> = {
  hvac: "מיזוג אוויר",
  electrical: "לוח חשמל ואיכות רשת",
  ups: "UPS וחשמל חירום",
  environment: "סביבה, מים ותאורה",
};
