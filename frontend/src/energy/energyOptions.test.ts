import { expect, test } from "vitest";
import type { EnergyProfileHour } from "../api/types";
import { buildEnergyProfileOption } from "./energyOptions";

function profile(hours: number): EnergyProfileHour[] {
  return Array.from({ length: hours }, (_, h) => ({ hour: h, kw: 30 + h }));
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
