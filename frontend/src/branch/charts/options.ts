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

/**
 * `רעידות מדחס — מגמת 14 יום`: one line per compressor, dashed markLine at the 4.5 mm/s warning.
 *
 * Each series plots its own `[bucket, value]` pairs against a shared time axis, so series with
 * gaps or offset buckets stay correctly aligned instead of being plotted by array index against
 * series[0]'s buckets. The bucket strings are ISO timestamps, which a time axis parses natively.
 * The warning markLine is attached to only the first series — one line per series would otherwise
 * stack N identical dashed lines/labels for N compressors.
 */
export function buildVibrationOption(series: VibrationSeries[]): EChartsCoreOption {
  return {
    title: { text: "רעידות מדחס — מגמת 14 יום" },
    tooltip: { trigger: "axis" },
    legend: { top: 24 },
    grid: { top: 64, containLabel: true },
    xAxis: { type: "time" },
    // RTL layout: value axis reads right-to-left alongside the Hebrew labels.
    yAxis: { type: "value", name: "mm/s", position: "right" },
    series: series.map((s, i) => {
      const latest = s.points.at(-1)?.value;
      const isRed = latest !== undefined && latest > VIBRATION_WARN_THRESHOLD;
      return {
        name: s.equipment_label,
        type: "line",
        smooth: true,
        data: s.points.map((p) => [p.bucket, p.value]),
        ...(isRed ? { itemStyle: { color: RED }, lineStyle: { color: RED } } : {}),
        ...(i === 0
          ? {
              markLine: {
                symbol: "none",
                lineStyle: { type: "dashed" },
                data: [{ yAxis: VIBRATION_WARN_THRESHOLD, label: { formatter: "סף אזהרה" } }],
              },
            }
          : {}),
      };
    }),
  };
}

/**
 * `עכבת סוללות UPS — 6 חודשים`: one line per UPS over months, per-series markLine at its replace_line.
 *
 * The category axis is built from the SORTED UNION of every series' months (not just series[0]),
 * and each series' data is re-indexed against that shared axis by month key — `null` where a UPS
 * has no reading for a given month — so per-series gaps or offsets don't shift points relative to
 * other series.
 */
export function buildUpsImpedanceOption(series: UpsImpedanceSeries[]): EChartsCoreOption {
  const months = Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.month)))).sort();

  return {
    title: { text: "עכבת סוללות UPS — 6 חודשים" },
    tooltip: { trigger: "axis" },
    legend: { top: 24 },
    grid: { top: 64, containLabel: true },
    xAxis: { type: "category", data: months },
    // RTL layout: value axis reads right-to-left alongside the Hebrew labels.
    yAxis: { type: "value", name: "mΩ", position: "right" },
    series: series.map((s) => {
      const byMonth = new Map(s.points.map((p) => [p.month, p.value]));
      return {
        name: s.equipment_label,
        type: "line",
        smooth: true,
        data: months.map((m) => byMonth.get(m) ?? null),
        markLine: {
          symbol: "none",
          lineStyle: { type: "dashed" },
          data: [{ yAxis: s.replace_line, label: { formatter: "קו החלפה" } }],
        },
      };
    }),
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
    // RTL layout: category labels on the right read naturally alongside the horizontal bars.
    yAxis: { type: "category", data: ["L1", "L2", "L3"], position: "right" },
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
