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
