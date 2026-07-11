import type { ApiError } from "../api/client";

// `backend/app/api/demo.py`'s error contract (its module docstring + `app/demo/service.py`'s own
// docstring): FastAPI's default `{"detail": "<snake_case_reason>"}`, 422 for validation failures,
// 409 for conflicts, 404 for unknown ids. This maps each known code to a Hebrew sentence for
// inline display; anything unrecognized falls back to the raw code so a new backend error string
// is never silently swallowed.
const KNOWN_DETAIL_MESSAGES: Record<string, string> = {
  warp_factor_out_of_range: "מקדם ההאצה מחוץ לטווח המותר (1–10,000)",
  branch_not_found: "הסניף לא נמצא",
  equipment_required: "יש לבחור ציוד עבור תרחיש זה",
  equipment_not_found: "הציוד שנבחר לא נמצא",
  equipment_not_in_branch: "הציוד שנבחר אינו שייך לסניף שנבחר",
  equipment_system_mismatch: "הציוד שנבחר אינו מתאים למערכת של התרחיש",
  outage_storyline_takes_no_equipment: "תרחיש ניתוק סניף אינו דורש בחירת ציוד",
  run_not_active: "הריצה כבר אינה פעילה",
  no_active_outage: "אין ניתוק פעיל בסניף זה",
  not_found: "הריצה לא נמצאה",
};

/** Renders an `ApiError` from any `/api/demo/*` route as an inline Hebrew message. */
export function demoErrorMessage(err: ApiError): string {
  const detail = err.detail;
  if (detail.startsWith("unknown_storyline:")) {
    return `תרחיש לא ידוע: ${detail.slice("unknown_storyline:".length)}`;
  }
  if (detail.startsWith("active_run_exists:")) {
    return "כבר קיימת ריצה פעילה על ציוד/סניף זה — יש לעצור אותה קודם";
  }
  return KNOWN_DETAIL_MESSAGES[detail] ?? `שגיאה: ${detail}`;
}
