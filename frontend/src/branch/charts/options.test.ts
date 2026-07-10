import { expect, test } from "vitest";
import type { PhaseBalance, UpsImpedanceSeries, VibrationSeries } from "../../api/types";
import { buildPhaseBalanceOption, buildUpsImpedanceOption, buildVibrationOption } from "./options";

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

test("buildVibrationOption: includes a dashed markLine at y=4.5 labeled סף אזהרה", () => {
  const data = [vibrationSeries("מדחס 1", [3, 3.2])];
  const option = buildVibrationOption(data);
  const series = option.series as Record<string, any>[];
  const markLine = series[0].markLine;
  expect(markLine).toBeDefined();
  expect(markLine.lineStyle.type).toBe("dashed");
  expect(markLine.data).toHaveLength(1);
  expect(markLine.data[0].yAxis).toBe(4.5);
  expect(markLine.data[0].label.formatter).toBe("סף אזהרה");
});

test("buildVibrationOption: exactly one series is red when its latest value exceeds 4.5", () => {
  const data = [vibrationSeries("מדחס גבוה", [3, 5.0]), vibrationSeries("מדחס נמוך", [3, 4.0])];
  const option = buildVibrationOption(data);
  const series = option.series as Record<string, any>[];
  const redSeries = series.filter((s) => s.itemStyle?.color === "#dc2626" || s.lineStyle?.color === "#dc2626");
  expect(redSeries).toHaveLength(1);
  expect(redSeries[0].name).toBe("מדחס גבוה");
});

test("buildVibrationOption: title and yAxis name are set verbatim", () => {
  const option = buildVibrationOption([vibrationSeries("מדחס 1", [3])]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("רעידות מדחס — מגמת 14 יום");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("mm/s");
});

test("buildUpsImpedanceOption: markLine equals each series' replace_line", () => {
  const data = [upsSeries({ equipment_label: "UPS-1", replace_line: 9.2 }), upsSeries({ equipment_label: "UPS-2", replace_line: 10.0 })];
  const option = buildUpsImpedanceOption(data);
  const series = option.series as Record<string, any>[];
  expect(series).toHaveLength(2);
  expect(series[0].markLine.data[0].yAxis).toBe(9.2);
  expect(series[1].markLine.data[0].yAxis).toBe(10.0);
});

test("buildUpsImpedanceOption: title and yAxis name are set verbatim", () => {
  const option = buildUpsImpedanceOption([upsSeries()]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("עכבת סוללות UPS — 6 חודשים");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("mΩ");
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

test("buildPhaseBalanceOption: title is set verbatim and categories are L1/L2/L3", () => {
  const pb: PhaseBalance = { l1: 90, l2: 80, l3: 85, ts: "2026-07-08T10:00:00Z" };
  const option = buildPhaseBalanceOption(pb);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("איזון פאזות — עומס נוכחי");
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.data).toEqual(["L1", "L2", "L3"]);
});
