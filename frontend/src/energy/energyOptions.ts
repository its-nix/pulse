/**
 * Pure ECharts option builders for the Energy screen (PRD §8, Plan 8 Task 5). No canvas/DOM
 * dependency — mirrors `branch/charts/options.ts`'s pattern (plain option objects only,
 * unit-testable without jsdom's lack of canvas support).
 */
import type { EChartsCoreOption } from "echarts/core";
import type { EnergyComparisonRow, EnergyProfileHour } from "../api/types";

const OFF_HOURS_RED = "rgba(220, 38, 38, 0.15)";
const OUTLIER_ORANGE = "#ea580c";
const NEUTRAL_BLUE = "#2563eb";

// Off-hours window (06:30–22:00 Israel), matching `backend/app/engine/rules.py`'s
// `_OFF_HOURS_START`/`_OFF_HOURS_END` verbatim — see task-3-report.md.
const OFF_HOURS_START = 6.5;
const OFF_HOURS_END = 22;

/**
 * `פרופיל צריכה יומי`: 24h area chart of a branch's kW draw. The off-hours window (outside
 * 06:30–22:00) is shaded red via `markArea` ONLY when `offHoursExcessKw > 0` — a branch with no
 * detected off-hours excess gets a clean chart, not a permanently-red decoration. `xAxis` is a
 * numeric `value` axis (not `category`) so the markArea boundaries can land on the exact 6.5h
 * mark rather than snapping to the nearest hour.
 */
export function buildEnergyProfileOption(
  profile: EnergyProfileHour[],
  offHoursExcessKw: number,
): EChartsCoreOption {
  const hasExcess = offHoursExcessKw > 0;

  return {
    title: { text: "פרופיל צריכה יומי" },
    tooltip: { trigger: "axis" },
    grid: { containLabel: true },
    // max: 24 (not 23) so the evening off-hours markArea's right edge ([22, 24]) renders fully
    // inside the plot instead of being clipped — same bug class as `7e6a827`.
    xAxis: { type: "value", name: "שעה", min: 0, max: 24 },
    // RTL layout: value axis reads right-to-left alongside the Hebrew labels.
    yAxis: { type: "value", name: "kW", position: "right" },
    series: [
      {
        type: "line",
        areaStyle: {},
        smooth: true,
        data: profile.map((p) => [p.hour, p.kw]),
        ...(hasExcess
          ? {
              markArea: {
                itemStyle: { color: OFF_HOURS_RED },
                data: [
                  [{ xAxis: 0 }, { xAxis: OFF_HOURS_START }],
                  [{ xAxis: OFF_HOURS_END }, { xAxis: 24 }],
                ],
              },
            }
          : {}),
      },
    ],
  };
}

/**
 * `השוואת סניפים — צריכה מנורמלת`: one horizontal bar per branch (size-normalized kWh/point),
 * outliers colored orange (`is_outlier`, per `app.energy.model`'s documented margin), others
 * neutral blue. Rows are rendered in the given order — the API already sorts desc by
 * `kwh_per_point` (`GET /api/energy/comparison`), so the builder doesn't re-sort.
 */
export function buildComparisonOption(rows: EnergyComparisonRow[]): EChartsCoreOption {
  return {
    title: { text: "השוואת סניפים — צריכה מנורמלת" },
    tooltip: { trigger: "axis" },
    grid: { containLabel: true },
    xAxis: { type: "value", name: "kWh/נקודה" },
    // RTL layout: category labels on the right read naturally alongside the horizontal bars.
    yAxis: { type: "category", data: rows.map((r) => r.branch_name), position: "right" },
    series: [
      {
        type: "bar",
        data: rows.map((r) => ({
          value: r.kwh_per_point,
          itemStyle: { color: r.is_outlier ? OUTLIER_ORANGE : NEUTRAL_BLUE },
        })),
      },
    ],
  };
}
