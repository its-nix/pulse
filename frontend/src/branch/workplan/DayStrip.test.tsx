import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { DayStripEntry } from "../../api/types";
import DayStrip from "./DayStrip";

function makeStrip(): DayStripEntry[] {
  return [
    { day: "2026-07-05", weekday_he: "יום א׳", count: 0 },
    { day: "2026-07-06", weekday_he: "יום ב׳", count: 1 },
    { day: "2026-07-07", weekday_he: "יום ג׳", count: 2 },
    { day: "2026-07-08", weekday_he: "יום ד׳", count: 3 },
    { day: "2026-07-09", weekday_he: "יום ה׳", count: 0 },
    { day: "2026-07-10", weekday_he: "יום ו׳", count: 0 },
    { day: "2026-07-11", weekday_he: "יום ש׳", count: 5 },
  ];
}

test("renders all 7 days with weekday_he and count", () => {
  render(<DayStrip strip={makeStrip()} selectedDay="2026-07-08" todayDay="2026-07-08" onSelect={vi.fn()} />);

  const tabs = screen.getAllByRole("tab");
  expect(tabs).toHaveLength(7);
  expect(screen.getByTestId("day-strip-2026-07-11")).toHaveTextContent("יום ש׳");
  expect(screen.getByTestId("day-strip-2026-07-11")).toHaveTextContent("5");
});

test("the selected day gets aria-selected + the red frame ring class; others do not", () => {
  render(<DayStrip strip={makeStrip()} selectedDay="2026-07-07" todayDay="2026-07-08" onSelect={vi.fn()} />);

  const selected = screen.getByTestId("day-strip-2026-07-07");
  expect(selected.getAttribute("aria-selected")).toBe("true");
  expect(selected.className).toMatch(/ring-red-400/);

  const other = screen.getByTestId("day-strip-2026-07-06");
  expect(other.getAttribute("aria-selected")).toBe("false");
  expect(other.className).not.toMatch(/ring-red-400/);
});

test("today is visually emphasized (distinct style + 'היום' marker) even when not selected", () => {
  render(<DayStrip strip={makeStrip()} selectedDay="2026-07-07" todayDay="2026-07-08" onSelect={vi.fn()} />);

  const today = screen.getByTestId("day-strip-2026-07-08");
  expect(today).toHaveTextContent("היום");
  expect(today.className).toMatch(/bg-amber-50/);
  // Not selected, so no red ring -> the two styles are independent.
  expect(today.className).not.toMatch(/ring-red-400/);

  const notToday = screen.getByTestId("day-strip-2026-07-06");
  expect(notToday).not.toHaveTextContent("היום");
});

test("today can still be selected (both styles apply, and it remains clickable)", () => {
  const onSelect = vi.fn();
  render(<DayStrip strip={makeStrip()} selectedDay="2026-07-08" todayDay="2026-07-08" onSelect={onSelect} />);

  const today = screen.getByTestId("day-strip-2026-07-08");
  expect(today.getAttribute("aria-selected")).toBe("true");
  expect(today.className).toMatch(/ring-red-400/);
  expect(today.className).toMatch(/bg-amber-50/);

  today.click();
  expect(onSelect).toHaveBeenCalledWith("2026-07-08");
});

test("clicking a day tile calls onSelect with that day's date", () => {
  const onSelect = vi.fn();
  render(<DayStrip strip={makeStrip()} selectedDay="2026-07-08" todayDay="2026-07-08" onSelect={onSelect} />);

  screen.getByTestId("day-strip-2026-07-05").click();
  expect(onSelect).toHaveBeenCalledWith("2026-07-05");
});
