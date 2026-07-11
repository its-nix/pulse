/**
 * Pure ECharts option builder for the AI Insights screen's SLA-compliance chart (PRD §7,
 * Plan 8 Task 4). No canvas/DOM dependency — mirrors `branch/charts/options.ts`'s pattern
 * (plain option objects only, unit-testable without jsdom's lack of canvas support).
 */
import type { EChartsCoreOption } from "echarts/core";
import type { SlaGroup } from "../api/types";

const GREEN = "#16a34a";
const RED = "#dc2626";
const SLA_TARGET_PCT = 90;

/**
 * `עמידת קבלנים ב-SLA`: one horizontal bar per contractor (`GET /api/insights/sla` group),
 * value = on-time %, dashed markLine at the 90% target. Bars are colored per-group
 * (`meets_target` — same boolean the backend already computed, not re-derived here) so the
 * chart can never disagree with the SLA figures it's built from.
 */
export function buildSlaOption(data: SlaGroup[]): EChartsCoreOption {
  return {
    title: { text: "עמידת קבלנים ב-SLA" },
    tooltip: { trigger: "axis" },
    grid: { containLabel: true },
    // Percentage axis is always 0–100; ensures the 90% target markLine stays inside the extent.
    xAxis: { type: "value", name: "%", max: 100 },
    // RTL layout: category labels on the right read naturally alongside the horizontal bars.
    yAxis: { type: "category", data: data.map((g) => g.label), position: "right" },
    series: [
      {
        type: "bar",
        data: data.map((g) => ({
          value: g.pct,
          itemStyle: { color: g.meets_target ? GREEN : RED },
        })),
        markLine: {
          symbol: "none",
          lineStyle: { type: "dashed" },
          data: [{ xAxis: SLA_TARGET_PCT, label: { formatter: "יעד 90%" } }],
        },
      },
    ],
  };
}
