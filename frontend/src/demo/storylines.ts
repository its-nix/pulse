import type { DemoStorylineKey } from "../api/types";

export type TriggerableStorylineKey = Exclude<DemoStorylineKey, "gateway_outage">;

export interface StorylineOption {
  key: TriggerableStorylineKey;
  name_he: string;
  /** Matches `BranchPoint.system` (Plan 7 Task 5) — used to filter the equipment select. */
  system: string;
}

/**
 * Frontend mirror of `backend/app/demo/storylines.py`'s `STORYLINES` (Plan 7 Task 1) — key,
 * Hebrew name, and building system for the six storylines the trigger form offers directly.
 * `gateway_outage` is deliberately excluded (it has its own section, see `OutagePanel.tsx`, per
 * the Task 5 brief). There is no `GET /api/demo/storylines` endpoint (confirmed against
 * `task-4-report.md`), so this is a verbatim, hand-kept copy of the backend catalog — if that
 * catalog ever changes (new storyline, renamed system, retitled Hebrew name) this file must be
 * updated alongside it.
 */
export const TRIGGERABLE_STORYLINES: StorylineOption[] = [
  { key: "bearing_wear", name_he: "שחיקת מיסב מדחס", system: "hvac" },
  { key: "phase_overload", name_he: "עומס יתר ואי-איזון פאזות", system: "electrical" },
  { key: "ups_aging", name_he: "הזדקנות סוללות UPS", system: "ups" },
  { key: "comms_cooling", name_he: "כשל קירור חדר תקשורת", system: "environment" },
  { key: "panel_overheat", name_he: "התחממות לוח חשמל", system: "electrical" },
  { key: "hvac_waste", name_he: "בזבוז מיזוג בשעות לא פעילות", system: "hvac" },
];
