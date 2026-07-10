/**
 * Pure ECharts option builders for the branch operational charts (PRD §4.2, Plan 4 Task 4).
 * No canvas/DOM dependency — these only build plain option objects, so they're unit-testable
 * without jsdom's lack of canvas support.
 */
import type { EChartsCoreOption } from "echarts/core";
import type { PhaseBalance, UpsImpedanceSeries, VibrationSeries } from "../../api/types";

const RED = "#dc2626";
const VIBRATION_WARN_THRESHOLD = 4.5;
const PHASE_WARN_THRESHOLD = 85;

/** `רעידות מדחס — מגמת 14 יום`: one line per compressor, dashed markLine at the 4.5 mm/s warning. */
export function buildVibrationOption(series: VibrationSeries[]): EChartsCoreOption {
  const buckets = series[0]?.points.map((p) => p.bucket) ?? [];

  return {
    title: { text: "רעידות מדחס — מגמת 14 יום" },
    tooltip: { trigger: "axis" },
    legend: { top: 24 },
    grid: { top: 64, containLabel: true },
    xAxis: { type: "category", data: buckets },
    yAxis: { type: "value", name: "mm/s" },
    series: series.map((s) => {
      const latest = s.points.at(-1)?.value;
      const isRed = latest !== undefined && latest > VIBRATION_WARN_THRESHOLD;
      return {
        name: s.equipment_label,
        type: "line",
        smooth: true,
        data: s.points.map((p) => p.value),
        ...(isRed ? { itemStyle: { color: RED }, lineStyle: { color: RED } } : {}),
        markLine: {
          symbol: "none",
          lineStyle: { type: "dashed" },
          data: [{ yAxis: VIBRATION_WARN_THRESHOLD, label: { formatter: "סף אזהרה" } }],
        },
      };
    }),
  };
}

/** `עכבת סוללות UPS — 6 חודשים`: one line per UPS over months, per-series markLine at its replace_line. */
export function buildUpsImpedanceOption(series: UpsImpedanceSeries[]): EChartsCoreOption {
  const months = series[0]?.points.map((p) => p.month) ?? [];

  return {
    title: { text: "עכבת סוללות UPS — 6 חודשים" },
    tooltip: { trigger: "axis" },
    legend: { top: 24 },
    grid: { top: 64, containLabel: true },
    xAxis: { type: "category", data: months },
    yAxis: { type: "value", name: "mΩ" },
    series: series.map((s) => ({
      name: s.equipment_label,
      type: "line",
      smooth: true,
      data: s.points.map((p) => p.value),
      markLine: {
        symbol: "none",
        lineStyle: { type: "dashed" },
        data: [{ yAxis: s.replace_line, label: { formatter: "קו החלפה" } }],
      },
    })),
  };
}

/** `איזון פאזות — עומס נוכחי`: horizontal bars for L1/L2/L3 load %, markLine at the 85% threshold. */
export function buildPhaseBalanceOption(pb: PhaseBalance): EChartsCoreOption {
  const values = [pb.l1, pb.l2, pb.l3];

  return {
    title: { text: "איזון פאזות — עומס נוכחי" },
    tooltip: { trigger: "axis" },
    grid: { containLabel: true },
    xAxis: { type: "value", name: "%" },
    yAxis: { type: "category", data: ["L1", "L2", "L3"] },
    series: [
      {
        type: "bar",
        data: values.map((v) => (v > PHASE_WARN_THRESHOLD ? { value: v, itemStyle: { color: RED } } : v)),
        markLine: {
          symbol: "none",
          lineStyle: { type: "dashed" },
          data: [{ xAxis: PHASE_WARN_THRESHOLD, label: { formatter: "סף 85%" } }],
        },
      },
    ],
  };
}
