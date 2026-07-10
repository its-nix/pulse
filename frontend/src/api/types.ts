/** Shared payload types for `GET /api/overview` (Plan 3 Task 3, PRD §3.3). */

export type Band = "green" | "orange" | "red";
export type BranchSize = "small" | "medium" | "large";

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

export interface Overview {
  kpis: KPIs;
  regions: RegionEntry[];
  priority_branches: PriorityBranch[];
  // Shape reserved for Plan 5's alert feed; always [] until that plan lands.
  recent_alerts: unknown[];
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
