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
  /**
   * Plan 7 Task 5 (demo panel equipment selector): NOT present in the live
   * `BranchPointOut` response as of this task — `backend/app/api/branches.py`'s
   * `list_branch_points` only selects `MonitoringPoint`/`Equipment.label`/`Equipment.system`, not
   * `Equipment.id`. Declared here (optional) so `demo/TriggerScenarioForm.tsx` can be built
   * against the field it actually needs to submit `POST /api/demo/scenarios`'s `equipment_id` —
   * see `task-5-report.md`'s "equipment-list sourcing" section for why no other existing endpoint
   * exposes a branch's equipment ids either, and what a minimal backend addition would look like.
   * Until that lands, real responses omit this field and the selector degrades to a clear inline
   * error on submit rather than sending a wrong id.
   */
  equipment_id?: number;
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

/** `GET /api/auth/google/enabled` (Plan 11 Task 3/5). `false` hides the Google sign-in button. */
export interface GoogleEnabledResponse {
  enabled: boolean;
}

/** `GET /api/auth/signup/enabled` (Plan 12 Task 2/4). `false` hides the "הרשמה" button and the
 * `/signup` route shows a "not available" notice instead of the flow. */
export interface SignupEnabled {
  enabled: boolean;
}

/** `POST /api/auth/signup/request` response (Plan 12 Task 2/4). ALWAYS a generic 200 regardless
 * of allowlist membership — the message text never reveals whether a code was actually sent. */
export interface SignupRequestOut {
  message: string;
}

/** `POST /api/auth/signup/verify` response (Plan 12 Task 2/4). `signup_token` is the raw,
 * single-use token for `/signup/complete` (its sha256 is what's stored server-side, mirroring
 * `AuthSession`); `totp_provisioning_uri`/`totp_secret` seed the credentials step's TOTP
 * enrollment panel. A failed verify is a generic `400 {detail:"invalid_code"}`, not this shape. */
export interface SignupVerifyOut {
  signup_token: string;
  totp_provisioning_uri: string;
  totp_secret: string;
}

/** `POST /api/auth/signup/complete` response (Plan 12 Task 2/4). Success also sets the
 * `pdm_session` cookie (auto-login) — the frontend still needs a full reload for the auth
 * bootstrap (`AuthProvider`'s `/api/me` fetch) to pick up the new session. */
export interface SignupCompleteOut {
  username: string;
}

/** `GET /api/auth/password-reset/enabled` (SMTP-gated, same as signup). `false` hides the
 * "שכחתי סיסמה?" login link and the `/reset-password` route shows a "not available" notice. */
export interface PasswordResetEnabled {
  enabled: boolean;
}

/** `POST /api/auth/password-reset/verify` response. `reset_token` is the raw, single-use token
 * passed to `/password-reset/complete`. A failed verify is a generic `400 {detail:"invalid_code"}`,
 * not this shape. */
export interface PasswordResetVerifyOut {
  reset_token: string;
}

/** `POST /api/auth/password-reset/complete` response. Unlike signup, reset does NOT auto-login —
 * on success the user is sent back to the login screen to sign in with the new password + TOTP. */
export interface PasswordResetCompleteOut {
  username: string;
}

/** Allowlist admin screen (Plan 11 Task 6, `/admin/allowlist`, national-manager-only). Mirrors
 * `backend/app/models/user.py`'s `Role` StrEnum values verbatim. */
export type AllowlistRole = "national_manager" | "regional_manager" | "technician" | "executive";

/** `GET /api/allowlist` item / `POST /api/allowlist` and `DELETE /api/allowlist/{id}` response
 * (`backend/app/api/allowlist.py`'s `AllowlistOut`, verbatim field-for-field). */
export interface AllowlistEntry {
  id: number;
  email: string;
  role: AllowlistRole;
  role_label_he: string;
  region: string | null;
  added_by_username: string | null;
  added_at: string;
  revoked_at: string | null;
  active: boolean;
}

/** `POST /api/allowlist` body (`backend/app/api/allowlist.py`'s `AllowlistCreateIn`). `region` is
 * omitted/null for every role except `regional_manager`, which requires it (422 otherwise). */
export interface AllowlistCreateBody {
  email: string;
  role: AllowlistRole;
  region?: string | null;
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
  /** Only populated by the cross-branch list (`GET /api/work-orders`); `null` on single-order responses. */
  branch_name: string | null;
  day: string;
  discipline: Discipline;
  /** Hebrew label for `discipline` (server-computed from `DISCIPLINE_LABELS`). */
  discipline_label: string;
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
  /** Linked-alert title (list responses / ai orders); `null` otherwise. */
  alert_title: string | null;
  /** Whether the caller may PATCH this order (managers: always true in the list). */
  can_update: boolean;
  created_by: number;
  created_at: string;
  closed_at: string | null;
  savings_ils: number | null;
}

/** `GET /api/work-orders` (manager work-plan screen): region-scoped cross-branch list. */
export interface WorkOrderListOut {
  items: WorkOrderOut[];
  total: number;
}

/** `GET /api/assignees` (manager work-plan screen): the create-form assignee pool. */
export interface AssigneeOut {
  id: number;
  name: string;
  kind: string;
  disciplines: Discipline[];
  regions: string[];
}

/**
 * AI Insights screen (Plan 8 Task 2/4, PRD §7). Shapes mirror
 * `backend/app/api/insights.py`'s Pydantic models verbatim — `category_label_he`/`icon` come
 * straight from the backend's `INSIGHT_LABELS`/`INSIGHT_ICONS` maps, so the frontend never keeps
 * its own copy (see `task-2-report.md`'s "Response shapes for Task 4" section).
 */
export type InsightCategory =
  | "bulk_procurement"
  | "fleet_trend"
  | "contractor_management"
  | "energy"
  | "budget_forecast";

export interface Insight {
  id: number;
  category: InsightCategory;
  category_label_he: string;
  icon: string;
  title: string;
  body: string;
  value_ils: number | null;
  value_label: string | null;
  figures: Record<string, unknown>;
  branch_id: number | null;
  branch_name: string | null;
  linked_work_order_id: number | null;
  /** Branch the linked work order landed in (Task 6a fold-in) — `NULL` when
   * `linked_work_order_id` is `NULL`, otherwise the durable (survives-reload) source for a
   * fleet-wide card's (`branch_id === null`) work-plan link. Resolved backend-side via a LEFT
   * JOIN to `WorkOrder` (`backend/app/api/insights.py`'s `_card_out`/`_scoped_insight`). */
  linked_branch_id: number | null;
  generated_at: string;
}

export interface InsightsWeeklySummary {
  actionable_count: number;
  total_potential_ils: number;
}

/** `GET /api/insights`. */
export interface InsightsListResponse {
  weekly_summary: InsightsWeeklySummary;
  cards: Insight[];
}

export type InsightConvertMode = "planned" | "service_call";

/** `POST /api/insights/{id}/convert` body. */
export interface InsightConvertRequest {
  mode: InsightConvertMode;
  branch_id?: number;
  discipline?: Discipline;
}

/** `POST /api/insights/{id}/convert` response. */
export interface InsightConvertResponse {
  insight: Insight;
  work_order: WorkOrderOut;
}

/** `GET /api/insights/sla` item (bare list, not wrapped). `key` is the assignee id. */
export interface SlaGroup {
  key: number;
  label: string;
  on_time: number;
  total: number;
  pct: number;
  meets_target: boolean;
}

/**
 * Energy screen (Plan 8 Task 5, PRD §8). Shapes mirror `backend/app/api/energy.py`'s Pydantic
 * models verbatim — see `task-3-report.md`'s "Response shapes for Task 5" section.
 */
/** One branch behind `EnergyOverview.waste_branch_count` (`backend/app/api/energy.py`'s
 * `WasteBranchOut`) — the drillable identity of a flagged off-hours waster. */
export interface WasteBranch {
  branch_id: number;
  branch_name: string;
  region: string;
  excess_kwh: number;
}

export interface EnergyOverview {
  today_kwh: number;
  vs_yesterday_pct: number;
  ytd_savings_ils: number;
  pct_vs_baseline: number;
  waste_branch_count: number;
  /** Resolved names/regions behind `waste_branch_count`, worst-excess-first. Empty on a healthy
   * fleet. `waste_branch_count === waste_branches.length` always. */
  waste_branches: WasteBranch[];
  correction_potential_ils_year: number;
}

export interface EnergyProfileHour {
  hour: number;
  kw: number;
}

/**
 * `GET /api/branches/{id}/energy?day=`. NOTE per task-3-report.md: `off_hours_excess_kw` is
 * actually a kWh quantity (accumulated excess over the day's off-hours window, not an
 * instantaneous rate) — the field name matches the backend's literal spelling verbatim.
 * `baseline` is the expected healthy-state per-hour curve (deterministic from the branch's
 * nominals, NOT from readings) overlaid on the actual profile.
 */
export interface EnergyProfile {
  day: string;
  profile: EnergyProfileHour[];
  baseline: EnergyProfileHour[];
  off_hours_excess_kw: number;
  explanation: string | null;
}

/** `GET /api/energy/comparison` item (bare list, not wrapped). Sorted desc by `kwh_per_point`. */
export interface EnergyComparisonRow {
  branch_id: number;
  branch_name: string;
  region: string;
  size: BranchSize;
  kwh_per_point: number;
  is_outlier: boolean;
}

/**
 * Demo panel (Plan 7 Task 4/5, spec §4.7, `/demo` — national-manager-only). Shapes mirror
 * `backend/app/api/demo.py`'s Pydantic models verbatim (see `task-4-report.md`'s "Response
 * shapes for Task 5" section and this task's own reading of `demo.py`, which post-dates that
 * report by two fields: `since_clamped` on `ResetOut`, and the 500 `ResetPhaseError` detail being
 * a plain string, not a structured object).
 */
export type DemoStorylineKey =
  | "bearing_wear"
  | "phase_overload"
  | "ups_aging"
  | "comms_cooling"
  | "panel_overheat"
  | "hvac_waste"
  | "gateway_outage";

export type DemoRunStatus = "active" | "recovering" | "completed" | "aborted";

/** One element of `DemoState.runs`, and the single-object response of trigger/abort/outage/restore. */
export interface DemoRun {
  id: number;
  storyline: DemoStorylineKey;
  name_he: string;
  branch_id: number;
  branch_name: string;
  equipment_id: number | null;
  equipment_label: string | null;
  warp_factor: number;
  status: DemoRunStatus;
  started_at: string;
  /** `null` for a `gateway_outage` run (indefinite) or when progress can't be computed. */
  progress_pct: number | null;
}

export interface DemoBranchRef {
  id: number;
  name: string;
}

/** `GET /api/demo/state`. */
export interface DemoState {
  runs: DemoRun[];
  quiet_hours_active: boolean;
  outage_branches: DemoBranchRef[];
  digest_schedules: { daily: string; weekly: string };
}

/**
 * `GET /api/demo/storylines` — the backend-served storyline catalog (Plan 8 Task 6; Plan 7
 * final-review mandate 4). `system` is `null` only for `gateway_outage` (`is_outage: true`) —
 * that entry has no curve/parameter, it's a branch-level outage handled by its own panel
 * section, see `OutagePanel.tsx`.
 */
export interface DemoStorylineCatalogEntry {
  key: DemoStorylineKey;
  name_he: string;
  system: string | null;
  is_outage: boolean;
}

/** `POST /api/demo/digest/daily` / `/weekly`. */
export interface DemoDigestResult {
  sent: number;
}

/** `POST /api/demo/release-quiet-hours`. */
export interface DemoReleaseResult {
  released: number;
}

/** `POST /api/demo/reset` (body `{since?: string}`, omitted here — the panel always resets with the
 * server-derived default window, see `demo/ResetPanel.tsx`). */
export interface DemoResetResult {
  since: string;
  since_clamped: boolean;
  runs_completed: number;
  branches_affected: number[];
  readings_deleted: number;
  findings_deleted: number;
  alerts_deleted: number;
  work_orders_deleted: number;
  deliveries_deleted: number;
  outbox_deleted: number;
  mute_rules_deleted: number;
  threshold_overrides_deleted: number;
  threshold_defaults_reset: number;
}

/**
 * Plan 10 (recursive situation view): response types for `GET /api/situation`, mirrored
 * verbatim from `backend/app/api/situation_models.py` (Task 1's single source of truth —
 * every situation task, backend and frontend, imports these unchanged). Scope grammar:
 * `national | region:<hebrew-name> | branch:<id> | equipment:<id> | mywork`.
 */
export type SituationScopeLevel = "national" | "region" | "branch" | "equipment" | "mywork";

/** GET /api/situation — the resolved scope identity. */
export interface ScopeOut {
  level: string;
  id: string;
}

/** GET /api/situation — one breadcrumb crumb; `scope` is the raw `?scope=` value to navigate to. */
export interface CrumbOut {
  label: string;
  scope: string;
}

/** GET /api/situation — one verdict KPI stat (aggregate scopes only). */
export interface KpiOut {
  label: string;
  value: string;
  tone: string;
  /** How `value` was arrived at, rendered under the stat. Null for KPIs that are a plain count
   * and need no method. See `backend/app/situation/verdict.py`'s `_savings_detail`. */
  detail: string | null;
}

/** GET /api/situation — the verdict banner payload. */
export interface VerdictOut {
  title: string;
  score: number;
  band: string;
  trend_delta: number | null;
  trend_label: string | null;
  sentence: string;
  meta: Record<string, string>;
  kpis: KpiOut[];
}

/** GET /api/situation — a feed item's on-demand evidence chart target. */
export interface EvidenceRef {
  branch_id: number;
  system: string;
}

/** GET /api/situation — a feed item's primary action button. */
export interface ActionRef {
  kind: string;
  label: string;
  alert_id?: number | null;
  insight_id?: number | null;
  branch_id?: number | null;
  // Deep-link target lens, threaded from the originating FeedItemOut.lens (client-side only —
  // never sent by the backend on an ActionRef itself) so SituationView's handleAction can route
  // "open_insight_lens"/"convert_insight" to the right lens (see FeedItemOut.lens below).
  lens?: string | null;
}

/** GET /api/situation — one action-feed row (leaf alert/forecast or aggregate scope/pattern item). */
export interface FeedItemOut {
  id: string;
  kind: string;
  severity: string;
  title: string;
  context: string;
  narration: string | null;
  recommended_action: string | null;
  eta_label: string | null;
  /** Fit quality (R²) of the regression behind a `kind="forecast"` item, 0..1. Null for every
   * other kind — a threshold-breach alert has no fit, and a default here would read as
   * certainty the engine never claimed. */
  confidence: number | null;
  value_ils: number | null;
  score: number | null;
  band: string | null;
  target_scope: string | null;
  evidence: EvidenceRef | null;
  primary_action: ActionRef | null;
  // Deep-link target lens for a `kind="pattern"` item's "הצג פירוט"/convert actions: "energy"
  // for an ENERGY-category insight, "insights" for every other insight, `null` for non-pattern
  // items (see `app.api.situation_models.FeedItemOut.lens`).
  lens: string | null;
}

/** GET /api/situation — one child-scope tile in the secondary rail. */
export interface ChildTileOut {
  label: string;
  score: number | null;
  band: string | null;
  target_scope: string;
  count: number | null;
}

/** GET /api/situation — the "מה מתבצע" work-status counts for aggregate scopes. */
export interface WorkStatusOut {
  open: number;
  in_progress: number;
  done: number;
  mode: string;
}

/** GET /api/situation — the secondary rail (structural children + work status). */
export interface RailOut {
  children_title: string;
  children: ChildTileOut[];
  work: WorkStatusOut;
}

/** GET /api/situation — how the in-scope branches split across health bands (fleet snapshot). */
export interface BandDistributionOut {
  green: number;
  orange: number;
  red: number;
}

/** GET /api/situation — one snapshot breakdown row (a region at national scope, a system at region scope). */
export interface BreakdownRowOut {
  label: string;
  score: number;
  band: string;
  count: number;
}

/** GET /api/situation — one recently-opened alert in the snapshot's activity strip. */
export interface ActivityItemOut {
  title: string;
  branch_name: string;
  when_label: string;
  kind: string;
}

/** GET /api/situation — snapshot coverage totals over the in-scope branches. */
export interface CoverageOut {
  branches: number;
  monitoring_points: number;
  gateways_online: number;
}

/** GET /api/situation — aggregate-scope (national/region) fleet snapshot; `null` at leaf scopes. */
export interface SnapshotOut {
  band_distribution: BandDistributionOut;
  breakdown_title: string;
  breakdown: BreakdownRowOut[];
  recent_activity: ActivityItemOut[];
  coverage: CoverageOut;
}

/**
 * GET /api/situation — one branch in the branch picker + traffic-light grid (רמזור סניפים).
 * Populated only at aggregate scopes (national/region), scoped to the endpoint's `branch_ids`
 * (anti-leak); empty at leaf scopes. `band` drives the traffic-light color.
 */
export interface BranchTileOut {
  branch_id: number;
  name: string;
  region: string;
  score: number;
  band: string;
}

/** GET /api/situation — the full envelope for one resolved scope. */
export interface SituationOut {
  scope: ScopeOut;
  breadcrumb: CrumbOut[];
  verdict: VerdictOut;
  feed: FeedItemOut[];
  rail: RailOut;
  // Aggregate scopes (national/region) only; `null`/absent at leaf scopes.
  snapshot?: SnapshotOut | null;
  // Aggregate scopes only, scoped to `branch_ids`; empty at leaf. Backs the picker + grid.
  branches: BranchTileOut[];
}

/** GET /api/audit — one row of the append-only audit log. `actor` is null for system-originated
 * actions, which the UI shows as such rather than blanking. */
export interface AuditEntry {
  id: number;
  ts: string;
  actor: string | null;
  action: string;
  entity: string | null;
  details: Record<string, unknown>;
}

/** GET /api/audit — a page of the log plus the FULL matching count, so the view can say how much
 * it is not showing instead of truncating silently. */
export interface AuditListOut {
  entries: AuditEntry[];
  total: number;
  limit: number;
  offset: number;
}
