/** Shared payload types for `GET /api/overview` (Plan 3 Task 3, PRD §3.3). */

export type Band = "green" | "orange" | "red";
export type BranchSize = "small" | "medium" | "large";

/** Alert severity/status enums (Plan 5 Task 6, PRD §5/§6). */
export type AlertSeverity = "critical" | "warning" | "info";
export type AlertStatus = "open" | "service_call_created" | "closed";
export type AlertFilter = "all" | "open" | "critical" | "warning" | "info";

export interface KPIs {
  national_score: number;
  national_band: Band;
  open_critical: number;
  open_warning: number;
  gateways_online: number;
  gateways_total: number;
  realized_savings_ils: number;
}

export interface RegionBranch {
  id: number;
  name: string;
  size: BranchSize;
  score: number;
  band: Band;
  gateway_online: boolean;
}

export interface RegionEntry {
  region: string;
  branches: RegionBranch[];
}

export interface PriorityBranch {
  id: number;
  name: string;
  region: string;
  size: BranchSize;
  score: number;
  band: Band;
}

/** `GET /api/overview`'s `recent_alerts` item (Plan 5 Task 4/8, PRD §3.3). */
export interface RecentAlert {
  id: number;
  branch_name: string;
  title: string;
  severity: AlertSeverity;
  opened_at: string;
}

export interface Overview {
  kpis: KPIs;
  regions: RegionEntry[];
  priority_branches: PriorityBranch[];
  recent_alerts: RecentAlert[];
}

/** `GET /api/branches` list item (Plan 4 Task 3, PRD §4.1). */
export interface BranchListItem {
  id: number;
  name: string;
  region: string;
  size: BranchSize;
  gateway_online: boolean;
  points: number;
}

/** `GET /api/branches/{id}/points` (Plan 4 Task 2/5, PRD §4.1 live tier). */
export interface BranchPoint {
  id: number;
  parameter: string;
  unit: string;
  nominal: number;
  equipment_label: string;
  system: string;
}

/** One of `health.systems`' four building systems in `GET /api/branches/{id}/summary`. */
export interface SystemHealth {
  score: number;
  band: Band;
  open_critical: number;
  open_warning: number;
  open_trend: number;
}

export interface BranchDetail {
  id: number;
  name: string;
  region: string;
  size: BranchSize;
  gateway_online: boolean;
  address: string;
}

export interface BranchHealth {
  score: number;
  band: Band;
  systems: {
    hvac: SystemHealth;
    electrical: SystemHealth;
    ups: SystemHealth;
    environment: SystemHealth;
  };
}

export interface BranchMeta {
  points: number;
  phase_nominal_amps: number;
  last_reading_ts: string | null;
}

/** `GET /api/branches/{id}/summary` (Plan 4 Task 1/3, PRD §4.1). */
export interface BranchSummary {
  branch: BranchDetail;
  health: BranchHealth;
  meta: BranchMeta;
  system_notes: Record<string, string>;
}

/** `GET /api/branches/{id}/charts` (Plan 4 Task 1/4, PRD §4.2). */
export interface VibrationPoint {
  bucket: string;
  value: number;
}

export interface VibrationSeries {
  equipment_label: string;
  /** Plan 7 Task 3: `equipment.baseline["warp"]` when under an active demo scenario, else null. */
  warp_factor?: number | null;
  points: VibrationPoint[];
}

export interface UpsImpedancePoint {
  month: string;
  value: number;
}

export interface UpsImpedanceSeries {
  equipment_label: string;
  baseline: number;
  replace_line: number;
  warn: boolean;
  /** Plan 7 Task 3: `equipment.baseline["warp"]` when under an active demo scenario, else null. */
  warp_factor?: number | null;
  points: UpsImpedancePoint[];
}

export interface PhaseBalance {
  l1: number;
  l2: number;
  l3: number;
  ts: string;
}

export interface BranchCharts {
  vibration: VibrationSeries[];
  ups_impedance: UpsImpedanceSeries[];
  phase_balance: PhaseBalance | null;
}

/** `GET /api/alerts` item shape (Plan 5 Task 6/8, PRD §5.1). */
export interface AlertItem {
  id: number;
  branch_id: number;
  branch_name: string;
  title: string;
  severity: AlertSeverity;
  status: AlertStatus;
  explanation: string | null;
  recommended_action: string | null;
  repeat_count: number;
  opened_at: string;
  last_seen_at: string;
  acknowledged_at: string | null;
  equipment_label: string;
  system: string;
  is_new: boolean;
}

/**
 * `GET /api/alerts` response envelope (Plan 6 Task 5): paginated
 * (`?limit=&offset=`, default 50 / max 200) with `total` counted over the
 * same filtered scope as `items`, independent of the current page, so the
 * frontend can always tell whether more pages exist
 * (`items.length < total`) regardless of which page it's showing.
 */
export interface AlertsListResponse {
  items: AlertItem[];
  total: number;
}

/** `GET /api/alerts/badge` (Plan 5 Task 6). */
export interface AlertsBadge {
  open: number;
}

/** `GET /api/push/vapid-key` (Plan 5 Task 7). Empty `key` means push is unconfigured. */
export interface VapidKeyResponse {
  key: string;
}

/** Work-plan module shapes (Plan 6 Task 2/3/4, PRD §4.3). */
export type WorkOrderStatus = "planned" | "in_progress" | "done";
export type WorkOrderType = "preventive" | "inspection" | "ai";
export type Discipline = "hvac" | "electrical" | "ups" | "plumbing" | "lighting_building";

/** One entry of the work-plan's 7-day strip (day-3..day+3). */
export interface DayStripEntry {
  day: string;
  weekday_he: string;
  count: number;
}

export interface WorkPlanChips {
  done: number;
  in_progress: number;
  planned: number;
}

/**
 * One order within a `WorkPlanOut` discipline group. `can_update` is server-computed (role +
 * assignment already resolved) — the frontend never guesses whether to show status controls.
 * `savings_ils` is `null` unless `type==="ai" && status==="done"` (Plan 6 Task 4).
 */
export interface WorkPlanOrder {
  id: number;
  type: WorkOrderType;
  status: WorkOrderStatus;
  window_start: string;
  window_end: string;
  duration_est_min: number;
  assignee_name: string;
  supervisor: string | null;
  execution_notes: string | null;
  alert_id: number | null;
  alert_title: string | null;
  can_update: boolean;
  savings_ils: number | null;
}

export interface WorkPlanGroup {
  discipline: Discipline;
  label_he: string;
  orders: WorkPlanOrder[];
}

/** `GET /api/branches/{id}/work-plan?day=YYYY-MM-DD` (Plan 6 Task 3, PRD §4.3). */
export interface WorkPlanOut {
  day: string;
  strip: DayStripEntry[];
  chips: WorkPlanChips;
  groups: WorkPlanGroup[];
}

/**
 * Full work-order row, returned by `POST /api/alerts/{id}/service-call` and
 * `PATCH /api/work-orders/{id}` (Plan 6 Task 3/4).
 */
export interface WorkOrderOut {
  id: number;
  branch_id: number;
  day: string;
  discipline: Discipline;
  type: WorkOrderType;
  status: WorkOrderStatus;
  window_start: string;
  window_end: string;
  duration_est_min: number;
  assignee_id: number;
  assignee_name: string;
  supervisor: string | null;
  execution_notes: string | null;
  alert_id: number | null;
  created_by: number;
  created_at: string;
  closed_at: string | null;
  savings_ils: number | null;
}
