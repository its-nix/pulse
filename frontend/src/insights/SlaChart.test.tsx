import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { SlaGroup } from "../api/types";
import SlaChart from "./SlaChart";

// jsdom has no canvas support (see branch.test.tsx's identical rationale) — the pure option
// builder is exercised for real in slaOption.test.ts; here only the wrapping component (export
// button, empty state) is under test, so the shared EChart wrapper is stubbed to a plain div.
vi.mock("../branch/charts/EChart", () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="echart-stub" data-option={JSON.stringify(option)} />
  ),
}));

function group(overrides: Partial<SlaGroup> = {}): SlaGroup {
  return { key: 1, label: "קבלן א׳", on_time: 8, total: 10, pct: 80, meets_target: false, ...overrides };
}

test("export button is rendered disabled with the phase-B tooltip", () => {
  render(<SlaChart data={[group()]} />);
  const exportBtn = screen.getByText("ייצוא") as HTMLButtonElement;
  expect(exportBtn).toBeDisabled();
  expect(exportBtn.title).toBe("ייצוא — שלב ב'");
});

test("renders the chart when data is non-empty", () => {
  render(<SlaChart data={[group()]} />);
  expect(screen.getByTestId("echart-stub")).toBeInTheDocument();
});

test("empty data shows an empty-state message instead of the chart", () => {
  render(<SlaChart data={[]} />);
  expect(screen.queryByTestId("echart-stub")).not.toBeInTheDocument();
  expect(screen.getByText("אין נתוני SLA להצגה")).toBeInTheDocument();
});
