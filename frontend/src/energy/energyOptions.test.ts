import { expect, test } from "vitest";
import type { EnergyComparisonRow, EnergyProfileHour } from "../api/types";
import {
  buildComparisonOption,
  buildEnergyProfileOption,
  comparisonTooltipFormatter,
} from "./energyOptions";

function profile(hours: number): EnergyProfileHour[] {
  return Array.from({ length: hours }, (_, h) => ({ hour: h, kw: 30 + h }));
}

function comparisonRow(overrides: Partial<EnergyComparisonRow> = {}): EnergyComparisonRow {
  return {
    branch_id: 1,
    branch_name: "סניף חיפה",
    region: "צפון",
    size: "medium",
    kwh_per_point: 3.2,
    is_outlier: false,
    ...overrides,
  };
}

test("buildEnergyProfileOption: title is set verbatim", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("פרופיל צריכה יומי");
});

test("buildEnergyProfileOption: 24 points plotted as [hour, kw] pairs", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data).toHaveLength(24);
  expect(series.data[0]).toEqual([0, 30]);
  expect(series.data[23]).toEqual([23, 53]);
});

test("buildEnergyProfileOption: is an area series", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.type).toBe("line");
  expect(series.areaStyle).toBeDefined();
});

test("buildEnergyProfileOption: no markArea when off-hours excess is zero", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.markArea).toBeUndefined();
});

test("buildEnergyProfileOption: red markArea covering both off-hours windows when excess > 0", () => {
  const option = buildEnergyProfileOption(profile(24), 12.4);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.markArea).toBeDefined();
  expect(series.markArea.data).toHaveLength(2);
  // 00:00–06:30 and 22:00–24:00, matching backend rules._OFF_HOURS_START/_END verbatim.
  expect(series.markArea.data[0]).toEqual([{ xAxis: 0 }, { xAxis: 6.5 }]);
  expect(series.markArea.data[1]).toEqual([{ xAxis: 22 }, { xAxis: 24 }]);
  expect(series.markArea.itemStyle.color).toMatch(/rgba\(220, 38, 38/);
});

test("buildEnergyProfileOption: markArea segments fit fully within the xAxis's own [min, max] bounds", () => {
  const option = buildEnergyProfileOption(profile(24), 12.4);
  const xAxis = option.xAxis as Record<string, any>;
  const series = (option.series as Record<string, any>[])[0];
  const segments = series.markArea.data as [{ xAxis: number }, { xAxis: number }][];
  for (const [start, end] of segments) {
    expect(start.xAxis).toBeGreaterThanOrEqual(xAxis.min);
    expect(end.xAxis).toBeLessThanOrEqual(xAxis.max);
  }
  // The evening off-hours segment specifically must not be clipped by xAxis.max.
  expect(segments[1]).toEqual([{ xAxis: 22 }, { xAxis: 24 }]);
  expect(xAxis.max).toBeGreaterThanOrEqual(24);
});

test("buildEnergyProfileOption: empty profile renders zero points without throwing", () => {
  const option = buildEnergyProfileOption([], 0);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data).toHaveLength(0);
});

test("buildEnergyProfileOption: yAxis reads kW on the right (RTL)", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.name).toBe("kW");
  expect(yAxis.position).toBe("right");
});

test("buildEnergyProfileOption: baseline overlay adds a second dashed muted line when present", () => {
  const baseline: EnergyProfileHour[] = Array.from({ length: 24 }, (_, h) => ({ hour: h, kw: 28 }));
  const option = buildEnergyProfileOption(profile(24), 0, baseline);
  const series = option.series as Record<string, any>[];
  expect(series).toHaveLength(2);
  expect(series[1].data).toHaveLength(24);
  expect(series[1].data[0]).toEqual([0, 28]);
  expect(series[1].lineStyle.type).toBe("dashed");
  expect(series[1].areaStyle).toBeUndefined();
  const legend = option.legend as Record<string, any>;
  expect(legend.data).toEqual(["צריכה בפועל", "בסיס צפוי"]);
});

test("buildEnergyProfileOption: no baseline series (and no legend) when baseline is absent", () => {
  const option = buildEnergyProfileOption(profile(24), 0);
  const series = option.series as Record<string, any>[];
  expect(series).toHaveLength(1);
  expect(option.legend).toBeUndefined();
});

test("buildComparisonOption: title is set verbatim", () => {
  const option = buildComparisonOption([comparisonRow()]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("השוואת סניפים — צריכה מנורמלת");
});

test("buildComparisonOption: one bar per row, matching the category axis labels", () => {
  const rows = [
    comparisonRow({ branch_id: 1, branch_name: "סניף חיפה" }),
    comparisonRow({ branch_id: 2, branch_name: "סניף תל אביב" }),
  ];
  const option = buildComparisonOption(rows);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.type).toBe("bar");
  expect(series.data).toHaveLength(2);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.data).toEqual(["סניף חיפה", "סניף תל אביב"]);
});

test("buildComparisonOption: bar fill encodes the size band (light→dark blue for small→large)", () => {
  const rows = [
    comparisonRow({ branch_id: 1, size: "small" }),
    comparisonRow({ branch_id: 2, size: "medium" }),
    comparisonRow({ branch_id: 3, size: "large" }),
  ];
  const option = buildComparisonOption(rows);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data[0].itemStyle.color).toBe("#93c5fd");
  expect(series.data[1].itemStyle.color).toBe("#3b82f6");
  expect(series.data[2].itemStyle.color).toBe("#1e3a8a");
});

test("buildComparisonOption: outlier keeps a separate orange emphasis border, size fill intact", () => {
  const rows = [
    comparisonRow({ branch_id: 1, size: "large", is_outlier: true }),
    comparisonRow({ branch_id: 2, size: "large", is_outlier: false }),
  ];
  const option = buildComparisonOption(rows);
  const series = (option.series as Record<string, any>[])[0];
  // Both large → same fill; the outlier is distinguished by the border, not by losing its size shade.
  expect(series.data[0].itemStyle.color).toBe("#1e3a8a");
  expect(series.data[1].itemStyle.color).toBe("#1e3a8a");
  expect(series.data[0].itemStyle.borderColor).toBe("#ea580c");
  expect(series.data[0].itemStyle.borderWidth).toBeGreaterThan(0);
  expect(series.data[1].itemStyle.borderColor).toBe("transparent");
  expect(series.data[1].itemStyle.borderWidth).toBe(0);
});

test("buildComparisonOption: per-item tooltip formatter shows branch · region · size · kwh/point", () => {
  const option = buildComparisonOption([comparisonRow()]);
  const tooltip = option.tooltip as Record<string, any>;
  expect(tooltip.trigger).toBe("item");
  const series = (option.series as Record<string, any>[])[0];
  const text = tooltip.formatter({ data: series.data[0] });
  expect(text).toContain("סניף חיפה");
  expect(text).toContain("צפון");
  expect(text).toContain("בינוני");
  expect(text).toContain("3.2 kWh/נקודה");
  expect(text).not.toContain("חריג");
});

test("comparisonTooltipFormatter: appends חריג only for outliers, maps size to Hebrew", () => {
  expect(
    comparisonTooltipFormatter({
      branchName: "סניף א",
      region: "צפון",
      size: "large",
      value: 5,
      isOutlier: true,
    }),
  ).toBe("סניף א · צפון · גדול · 5 kWh/נקודה · חריג");
});

test("buildComparisonOption: preserves the given (API-sorted-desc) order rather than re-sorting", () => {
  const rows = [
    comparisonRow({ branch_id: 1, branch_name: "גבוה", kwh_per_point: 9 }),
    comparisonRow({ branch_id: 2, branch_name: "נמוך", kwh_per_point: 1 }),
  ];
  const option = buildComparisonOption(rows);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data.map((d: any) => d.value)).toEqual([9, 1]);
});

test("buildComparisonOption: empty rows produce zero bars without throwing", () => {
  const option = buildComparisonOption([]);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data).toHaveLength(0);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.data).toEqual([]);
});
