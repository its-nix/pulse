import type { Discipline } from "../api/types";

/**
 * Hebrew labels for the convert-dialog discipline picker — verbatim copy of
 * `backend/app/models/workorder.py`'s `DISCIPLINE_LABELS` (PRD §4.3 day-strip headers). Not
 * served by `GET /api/insights` (that endpoint has no reason to enumerate all disciplines), so
 * this small closed map is kept here rather than plumbed through an API round-trip.
 */
export const DISCIPLINE_LABELS: Record<Discipline, string> = {
  hvac: "מיזוג אוויר",
  electrical: "חשמל ולוחות",
  ups: "UPS וגנרטור",
  plumbing: "אינסטלציה",
  lighting_building: "תאורה ומבנה",
};

export const DISCIPLINE_OPTIONS: Discipline[] = ["hvac", "electrical", "ups", "plumbing", "lighting_building"];

/** Categories whose convert body MUST supply a discipline (backend 422 `discipline_required`
 * otherwise) — per `task-2-report.md`'s "Discipline resolution" table: `contractor_management`
 * (an SLA gap isn't tied to one discipline) and `budget_forecast` (sums findings across
 * parameters, fleet-wide). The other three categories derive a discipline server-side. */
export const CATEGORIES_REQUIRING_DISCIPLINE = new Set(["contractor_management", "budget_forecast"]);
