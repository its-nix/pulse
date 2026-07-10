import { expect, test } from "vitest";
import type { PhaseBalance, UpsImpedanceSeries, VibrationSeries } from "../../api/types";
import type { LiveSample } from "../useLiveTelemetry";
import { buildLiveCurrentOption, buildPhaseBalanceOption, buildUpsImpedanceOption, buildVibrationOption } from "./options";

function vibrationSeries(label: string, values: number[]): VibrationSeries {
  return {
    equipment_label: label,
    points: values.map((value, i) => ({ bucket: `2026-07-0${i + 1}T00:00:00Z`, value })),
  };
}

function upsSeries(overrides: Partial<UpsImpedanceSeries> = {}): UpsImpedanceSeries {
  return {
    equipment_label: "UPS-1",
    baseline: 8.0,
    replace_line: 9.2,
    warn: false,
    points: [
      { month: "2026-02", value: 8.1 },
      { month: "2026-03", value: 8.3 },
    ],
    ...overrides,
  };
}

test("buildVibrationOption: N series in produces N line series out", () => {
  const data = [vibrationSeries("מדחס 1", [3, 3.2]), vibrationSeries("מדחס 2", [2, 2.1])];
  const option = buildVibrationOption(data);
  expect(option.series).toHaveLength(2);
  for (const s of option.series as Record<string, unknown>[]) {
    expect(s.type).toBe("line");
  }
});

test("buildVibrationOption: uses a shared time axis and plots [bucket, value] pairs per series", () => {
  const data = [vibrationSeries("מדחס 1", [3, 3.2]), vibrationSeries("מדחס 2", [2, 2.1])];
  const option = buildVibrationOption(data);
  const xAxis = option.xAxis as Record<string, any>;
  expect(xAxis.type).toBe("time");
  const series = option.series as Record<string, any>[];
  expect(series[0].data).toEqual([
    ["2026-07-01T00:00:00Z", 3],
    ["2026-07-02T00:00:00Z", 3.2],
  ]);
  expect(series[1].data).toEqual([
    ["2026-07-01T00:00:00Z", 2],
    ["2026-07-02T00:00:00Z", 2.1],
  ]);
});

test("buildVibrationOption: gapped/offset series are not shifted relative to each other", () => {
  const dense = vibrationSeries("מדחס צפוף", [3, 3.1, 3.2]);
  const sparse: VibrationSeries = {
    equipment_label: "מדחס דליל",
    points: [{ bucket: "2026-07-03T00:00:00Z", value: 9.9 }],
  };
  const option = buildVibrationOption([dense, sparse]);
  const series = option.series as Record<string, any>[];
  // The sparse series keeps its own real bucket rather than being reindexed to dense's first bucket.
  expect(series[1].data).toEqual([["2026-07-03T00:00:00Z", 9.9]]);
});

test("buildVibrationOption: includes a dashed markLine at y=4.5 labeled סף אזהרה on the first series only", () => {
  const data = [vibrationSeries("מדחס 1", [3, 3.2]), vibrationSeries("מדחס 2", [2, 2.1])];
  const option = buildVibrationOption(data);
  const series = option.series as Record<string, any>[];
  const markLine = series[0].markLine;
  expect(markLine).toBeDefined();
  expect(markLine.lineStyle.type).toBe("dashed");
  expect(markLine.data).toHaveLength(1);
  expect(markLine.data[0].yAxis).toBe(4.5);
  expect(markLine.data[0].label.formatter).toBe("סף אזהרה");
  // Only the first series carries the markLine — otherwise N compressors would stack N lines/labels.
  expect(series[1].markLine).toBeUndefined();
});

test("buildVibrationOption: exactly one series is red when its latest value exceeds 4.5", () => {
  const data = [vibrationSeries("מדחס גבוה", [3, 5.0]), vibrationSeries("מדחס נמוך", [3, 4.0])];
  const option = buildVibrationOption(data);
  const series = option.series as Record<string, any>[];
  const redSeries = series.filter((s) => s.itemStyle?.color === "#dc2626" || s.lineStyle?.color === "#dc2626");
  expect(redSeries).toHaveLength(1);
  expect(redSeries[0].name).toBe("מדחס גבוה");
});

test("buildVibrationOption: latest value exactly at the 4.5 threshold is NOT red (boundary)", () => {
  const data = [vibrationSeries("מדחס גבולי", [3, 4.5])];
  const option = buildVibrationOption(data);
  const series = option.series as Record<string, any>[];
  expect(series[0].itemStyle?.color).not.toBe("#dc2626");
  expect(series[0].lineStyle?.color).not.toBe("#dc2626");
});

test("buildVibrationOption: title, yAxis name, and RTL yAxis position are set verbatim", () => {
  const option = buildVibrationOption([vibrationSeries("מדחס 1", [3])]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("רעידות מדחס — מגמת 14 יום");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("mm/s");
  expect(yAxis.position).toBe("right");
});

test("buildVibrationOption: yAxis.max is a function ensuring ≥5 for small data (threshold visibility)", () => {
  const option = buildVibrationOption([vibrationSeries("מדחס 1", [1.5, 2.0, 2.5])]);
  const yAxis = option.yAxis as Record<string, any>;
  expect(typeof yAxis.max).toBe("function");
  // Test with small max (2.5): should ensure at least 5
  const resultSmall = yAxis.max({ max: 2.5 });
  expect(resultSmall).toBeGreaterThanOrEqual(5);
  // Test with larger max (4): should scale up
  const resultLarge = yAxis.max({ max: 4 });
  expect(resultLarge).toBeGreaterThan(4);
});

test("buildUpsImpedanceOption: markLine equals each series' replace_line", () => {
  const data = [upsSeries({ equipment_label: "UPS-1", replace_line: 9.2 }), upsSeries({ equipment_label: "UPS-2", replace_line: 10.0 })];
  const option = buildUpsImpedanceOption(data);
  const series = option.series as Record<string, any>[];
  expect(series).toHaveLength(2);
  expect(series[0].markLine.data[0].yAxis).toBe(9.2);
  expect(series[1].markLine.data[0].yAxis).toBe(10.0);
});

test("buildUpsImpedanceOption: title, yAxis name, and RTL yAxis position are set verbatim", () => {
  const option = buildUpsImpedanceOption([upsSeries()]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("עכבת סוללות UPS — 6 חודשים");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("mΩ");
  expect(yAxis.position).toBe("right");
});

test("buildUpsImpedanceOption: xAxis is the sorted union of all series' months", () => {
  const data = [
    upsSeries({ equipment_label: "UPS-1", points: [{ month: "2026-02", value: 8.1 }, { month: "2026-04", value: 8.4 }] }),
    upsSeries({ equipment_label: "UPS-2", points: [{ month: "2026-03", value: 7.0 }] }),
  ];
  const option = buildUpsImpedanceOption(data);
  const xAxis = option.xAxis as Record<string, any>;
  expect(xAxis.data).toEqual(["2026-02", "2026-03", "2026-04"]);
});

test("buildUpsImpedanceOption: each series is aligned to the union axis by month key, null where missing", () => {
  const data = [
    upsSeries({ equipment_label: "UPS-1", points: [{ month: "2026-02", value: 8.1 }, { month: "2026-04", value: 8.4 }] }),
    upsSeries({ equipment_label: "UPS-2", points: [{ month: "2026-03", value: 7.0 }] }),
  ];
  const option = buildUpsImpedanceOption(data);
  const series = option.series as Record<string, any>[];
  // union axis: ["2026-02", "2026-03", "2026-04"]
  expect(series[0].data).toEqual([8.1, null, 8.4]);
  expect(series[1].data).toEqual([null, 7.0, null]);
});

test("buildLiveCurrentOption: animation is disabled and yAxis is a fixed [0, maxAmps] range", () => {
  const buffer: LiveSample[] = [{ ts: "2026-07-08T10:00:00Z", amps: 50 }];
  const option = buildLiveCurrentOption(buffer, 240);
  expect(option.animation).toBe(false);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.min).toBe(0);
  expect(yAxis.max).toBe(240);
  expect(yAxis.position).toBe("right");
});

test("buildLiveCurrentOption: series data is [ts, amps] pairs from the buffer, an area line", () => {
  const buffer: LiveSample[] = [
    { ts: "2026-07-08T10:00:00Z", amps: 50 },
    { ts: "2026-07-08T10:00:02Z", amps: 55.5 },
  ];
  const option = buildLiveCurrentOption(buffer, 240);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.type).toBe("line");
  expect(series.areaStyle).toBeDefined();
  expect(series.data).toEqual([
    ["2026-07-08T10:00:00Z", 50],
    ["2026-07-08T10:00:02Z", 55.5],
  ]);
});

test("buildLiveCurrentOption: title and yAxis name are set verbatim", () => {
  const option = buildLiveCurrentOption([], 240);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("זרם רגעי — לוח ראשי (חי)");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("A");
});

test("buildLiveCurrentOption: max stays fixed regardless of buffer values (no auto-rescale)", () => {
  const buffer: LiveSample[] = [{ ts: "2026-07-08T10:00:00Z", amps: 1000 }];
  const option = buildLiveCurrentOption(buffer, 240);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.max).toBe(240);
});

test("buildPhaseBalanceOption: bar red rule at >85, markLine at x=85", () => {
  const pb: PhaseBalance = { l1: 90, l2: 80, l3: 85, ts: "2026-07-08T10:00:00Z" };
  const option = buildPhaseBalanceOption(pb);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.type).toBe("bar");
  expect(series.data).toHaveLength(3);
  // l1=90 -> red, l2=80 -> default, l3=85 -> not > 85 so not red
  const colors = series.data.map((d: any) => (typeof d === "object" ? d.itemStyle?.color : undefined));
  expect(colors[0]).toBe("#dc2626");
  expect(colors[1]).not.toBe("#dc2626");
  expect(colors[2]).not.toBe("#dc2626");

  expect(series.markLine.data[0].xAxis).toBe(85);
  expect(series.markLine.data[0].label.formatter).toBe("סף 85%");
});

test("buildPhaseBalanceOption: title is set verbatim, categories are L1/L2/L3, yAxis reads RTL on the right", () => {
  const pb: PhaseBalance = { l1: 90, l2: 80, l3: 85, ts: "2026-07-08T10:00:00Z" };
  const option = buildPhaseBalanceOption(pb);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("איזון פאזות — עומס נוכחי");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.data).toEqual(["L1", "L2", "L3"]);
  expect(yAxis.position).toBe("right");
});

test("buildPhaseBalanceOption: xAxis.max is 100 to contain the 85% warning threshold", () => {
  const pb: PhaseBalance = { l1: 60, l2: 50, l3: 55, ts: "2026-07-08T10:00:00Z" };
  const option = buildPhaseBalanceOption(pb);
  const xAxis = option.xAxis as Record<string, any>;
  expect(xAxis.max).toBe(100);
});
