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
/** One bar's data item — carries the raw `on_time`/`total` counts alongside the plotted `pct` so
 * the bar label and axis tooltip can show "18/20 (90%)", not just the percentage. */
interface SlaBarItem {
  value: number;
  on_time: number;
  total: number;
  itemStyle: { color: string };
}

/** "18/20 (90%)" from a bar item (shared by the bar label + tooltip formatters). */
function slaCountLabel(item: SlaBarItem): string {
  return `${item.on_time}/${item.total} (${item.value}%)`;
}

export function buildSlaOption(data: SlaGroup[]): EChartsCoreOption {
  return {
    title: { text: "עמידת קבלנים ב-SLA" },
    tooltip: {
      trigger: "axis",
      // params is the axis' bar array; read the first (single) series' data item.
      formatter: (params: unknown) => {
        const first = Array.isArray(params) ? params[0] : params;
        const item = (first as { data?: SlaBarItem } | undefined)?.data;
        const name = (first as { name?: string } | undefined)?.name ?? "";
        return item ? `${name}: ${slaCountLabel(item)}` : name;
      },
    },
    grid: { containLabel: true },
    // Percentage axis is always 0–100; ensures the 90% target markLine stays inside the extent.
    xAxis: { type: "value", name: "%", max: 100 },
    // RTL layout: category labels on the right read naturally alongside the horizontal bars.
    yAxis: { type: "category", data: data.map((g) => g.label), position: "right" },
    series: [
      {
        type: "bar",
        label: {
          show: true,
          position: "insideLeft",
          formatter: (p: unknown) => {
            const item = (p as { data?: SlaBarItem } | undefined)?.data;
            return item ? slaCountLabel(item) : "";
          },
        },
        data: data.map<SlaBarItem>((g) => ({
          value: g.pct,
          on_time: g.on_time,
          total: g.total,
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
