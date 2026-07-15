/**
 * Pure ECharts option builders for the Energy screen (PRD §8, Plan 8 Task 5). No canvas/DOM
 * dependency — mirrors `branch/charts/options.ts`'s pattern (plain option objects only,
 * unit-testable without jsdom's lack of canvas support).
 */
import type { EChartsCoreOption } from "echarts/core";
import type { BranchSize, EnergyComparisonRow, EnergyProfileHour } from "../api/types";

const OFF_HOURS_RED = "rgba(220, 38, 38, 0.15)";
const OUTLIER_ORANGE = "#ea580c";
const NEUTRAL_BLUE = "#2563eb";
const BASELINE_GREY = "#94a3b8";

// Size band → a blue shade (light→dark for small→large), so the bar fill encodes branch size
// while the outlier flag stays a SEPARATE emphasis (a red/orange border, below) rather than
// stealing the fill — both dimensions readable at once.
const SIZE_SHADE: Record<BranchSize, string> = {
  small: "#93c5fd",
  medium: "#3b82f6",
  large: "#1e3a8a",
};

const SIZE_LABEL_HE: Record<BranchSize, string> = {
  small: "קטן",
  medium: "בינוני",
  large: "גדול",
};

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
  baseline: EnergyProfileHour[] = [],
): EChartsCoreOption {
  const hasExcess = offHoursExcessKw > 0;
  const hasBaseline = baseline.length > 0;

  const actualName = "צריכה בפועל";
  const baselineName = "בסיס צפוי";

  return {
    title: { text: "פרופיל צריכה יומי" },
    tooltip: { trigger: "axis" },
    // Legend separated from the title (bottom) so the two-line labels don't collide with the
    // heading — same fix as `e6802bd` for the vibration/UPS charts.
    legend: hasBaseline ? { data: [actualName, baselineName], bottom: 0 } : undefined,
    grid: { containLabel: true },
    // max: 24 (not 23) so the evening off-hours markArea's right edge ([22, 24]) renders fully
    // inside the plot instead of being clipped — same bug class as `7e6a827`.
    xAxis: { type: "value", name: "שעה", min: 0, max: 24 },
    // RTL layout: value axis reads right-to-left alongside the Hebrew labels.
    yAxis: { type: "value", name: "kW", position: "right" },
    series: [
      {
        name: actualName,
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
      // Expected-baseline overlay: a muted, dashed line (no area fill, no symbols) so the gap
      // between actual and expected — the off-hours excess — reads at a glance. Omitted entirely
      // when the backend sent no baseline, so the chart degrades to the single actual line.
      ...(hasBaseline
        ? [
            {
              name: baselineName,
              type: "line" as const,
              smooth: true,
              symbol: "none" as const,
              lineStyle: { type: "dashed" as const, color: BASELINE_GREY },
              itemStyle: { color: BASELINE_GREY },
              data: baseline.map((p) => [p.hour, p.kw]),
            },
          ]
        : []),
    ],
  };
}

/** One bar's tooltip line: `branch · region · size · kwh/point` (+ `חריג` when flagged). Exported
 * for direct unit-testing without a live ECharts instance. */
export function comparisonTooltipFormatter(data: {
  branchName: string;
  region: string;
  size: BranchSize;
  value: number;
  isOutlier: boolean;
}): string {
  const parts = [
    data.branchName,
    data.region,
    SIZE_LABEL_HE[data.size] ?? data.size,
    `${data.value} kWh/נקודה`,
  ];
  if (data.isOutlier) parts.push("חריג");
  return parts.join(" · ");
}

/**
 * `השוואת סניפים — צריכה מנורמלת`: one horizontal bar per branch (size-normalized kWh/point). The
 * bar FILL encodes the branch's size band (light→dark blue for small→medium→large), while an
 * outlier (`is_outlier`, per `app.energy.model`'s documented margin) keeps a SEPARATE red/orange
 * emphasis border — so size and outlier-ness are both legible at once. Each bar carries a
 * per-item tooltip (`branch · region · size · kwh/point`, + `חריג` if flagged). Rows are rendered
 * in the given order — the API already sorts desc by `kwh_per_point`, so the builder doesn't
 * re-sort.
 */
export function buildComparisonOption(rows: EnergyComparisonRow[]): EChartsCoreOption {
  return {
    title: { text: "השוואת סניפים — צריכה מנורמלת" },
    tooltip: {
      trigger: "item",
      formatter: (params: { data?: unknown }) =>
        comparisonTooltipFormatter(
          params.data as {
            branchName: string;
            region: string;
            size: BranchSize;
            value: number;
            isOutlier: boolean;
          },
        ),
    },
    grid: { containLabel: true },
    xAxis: { type: "value", name: "kWh/נקודה" },
    // RTL layout: category labels on the right read naturally alongside the horizontal bars.
    yAxis: { type: "category", data: rows.map((r) => r.branch_name), position: "right" },
    series: [
      {
        type: "bar",
        data: rows.map((r) => ({
          value: r.kwh_per_point,
          // Carried on the datum so the item tooltip formatter can render the full context.
          branchName: r.branch_name,
          region: r.region,
          size: r.size,
          isOutlier: r.is_outlier,
          itemStyle: {
            color: SIZE_SHADE[r.size] ?? NEUTRAL_BLUE,
            borderColor: r.is_outlier ? OUTLIER_ORANGE : "transparent",
            borderWidth: r.is_outlier ? 3 : 0,
          },
        })),
      },
    ],
  };
}
