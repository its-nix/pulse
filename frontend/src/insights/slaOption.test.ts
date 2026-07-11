import { expect, test } from "vitest";
import type { SlaGroup } from "../api/types";
import { buildSlaOption } from "./slaOption";

function group(overrides: Partial<SlaGroup> = {}): SlaGroup {
  return {
    key: 1,
    label: "קבלן א׳",
    on_time: 8,
    total: 10,
    pct: 80,
    meets_target: false,
    ...overrides,
  };
}

test("buildSlaOption: one bar per group, matching the category axis labels", () => {
  const data = [group({ key: 1, label: "קבלן א׳" }), group({ key: 2, label: "קבלן ב׳" })];
  const option = buildSlaOption(data);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.type).toBe("bar");
  expect(series.data).toHaveLength(2);
  const yAxis = option.yAxis as Record<string, any>;
  expect(yAxis.data).toEqual(["קבלן א׳", "קבלן ב׳"]);
});

test("buildSlaOption: bar value is pct", () => {
  const data = [group({ pct: 73.5 })];
  const option = buildSlaOption(data);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data[0].value).toBe(73.5);
});

test("buildSlaOption: dashed markLine at x=90 labeled יעד 90%", () => {
  const option = buildSlaOption([group()]);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.markLine.lineStyle.type).toBe("dashed");
  expect(series.markLine.data).toHaveLength(1);
  expect(series.markLine.data[0].xAxis).toBe(90);
  expect(series.markLine.data[0].label.formatter).toBe("יעד 90%");
});

test("buildSlaOption: bar color is green when meets_target, red otherwise", () => {
  const data = [group({ key: 1, meets_target: true }), group({ key: 2, meets_target: false })];
  const option = buildSlaOption(data);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data[0].itemStyle.color).toBe("#16a34a");
  expect(series.data[1].itemStyle.color).toBe("#dc2626");
});

test("buildSlaOption: title is set verbatim, xAxis is a 0-100 percentage axis", () => {
  const option = buildSlaOption([group()]);
  const title = option.title as Record<string, any>;
  expect(title.text).toBe("עמידת קבלנים ב-SLA");
  const xAxis = option.xAxis as Record<string, any>;
  expect(xAxis.max).toBe(100);
});

test("buildSlaOption: empty data produces zero bars without throwing", () => {
  const option = buildSlaOption([]);
  const series = (option.series as Record<string, any>[])[0];
  expect(series.data).toHaveLength(0);
});
