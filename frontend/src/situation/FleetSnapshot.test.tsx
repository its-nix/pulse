import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { SnapshotOut } from "../api/types";
import FleetSnapshot from "./FleetSnapshot";

function makeSnapshot(overrides: Partial<SnapshotOut> = {}): SnapshotOut {
  return {
    band_distribution: { green: 30, orange: 8, red: 4 },
    breakdown_title: "פירוק לפי אזור",
    breakdown: [
      { label: "צפון", score: 94, band: "orange", count: 12 },
      { label: "מרכז", score: 97, band: "green", count: 0 },
    ],
    recent_activity: [
      { title: "עומס יתר במדחס", branch_name: "סניף חיפה", when_label: "לפני 2 שעות", kind: "קריטי" },
    ],
    coverage: { branches: 42, monitoring_points: 1380, gateways_online: 41 },
    ...overrides,
  };
}

test("renders the band distribution counts", () => {
  render(<FleetSnapshot snapshot={makeSnapshot()} />);

  // legend labels + their counts
  expect(screen.getByText("תקין:")).toBeInTheDocument();
  expect(screen.getByText("30")).toBeInTheDocument();
  expect(screen.getByText("דורש טיפול:")).toBeInTheDocument();
  expect(screen.getByText("8")).toBeInTheDocument();
  expect(screen.getByText("קריטי:")).toBeInTheDocument();
  expect(screen.getByText("4")).toBeInTheDocument();
});

test("renders the breakdown rows with band-colored scores", () => {
  render(<FleetSnapshot snapshot={makeSnapshot()} />);

  expect(screen.getByText("פירוק לפי אזור")).toBeInTheDocument();
  expect(screen.getByText("צפון")).toBeInTheDocument();
  expect(screen.getByText("94")).toHaveClass("text-orange-600");
  expect(screen.getByText("97")).toHaveClass("text-emerald-700");
  // a zero-issue row shows no count badge
  expect(screen.getByText("12")).toBeInTheDocument();
});

test("renders the coverage totals", () => {
  render(<FleetSnapshot snapshot={makeSnapshot()} />);

  expect(screen.getByText("42")).toBeInTheDocument(); // branches
  expect(screen.getByText("1380")).toBeInTheDocument(); // monitoring points
  expect(screen.getByText("41")).toBeInTheDocument(); // gateways online
});

test("renders the recent activity list", () => {
  render(<FleetSnapshot snapshot={makeSnapshot()} />);

  expect(screen.getByText("פעילות אחרונה")).toBeInTheDocument();
  expect(screen.getByText("עומס יתר במדחס")).toBeInTheDocument();
  expect(screen.getByText("לפני 2 שעות")).toBeInTheDocument();
  expect(screen.getByText("סניף חיפה · קריטי")).toBeInTheDocument();
});

test("empty recent activity shows the fallback line", () => {
  render(<FleetSnapshot snapshot={makeSnapshot({ recent_activity: [] })} />);

  expect(screen.getByText("אין פעילות חדשה")).toBeInTheDocument();
});
