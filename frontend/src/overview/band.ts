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
