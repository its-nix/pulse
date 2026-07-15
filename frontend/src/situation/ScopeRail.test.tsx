import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { RailOut } from "../api/types";
import ScopeRail from "./ScopeRail";

// ScopeRail's branch-scope box 2 mounts the real WorkPlanModule, which owns its own fetch
// (`GET /api/branches/{id}/work-plan`) + 60s poll — stub it so this test stays a pure render,
// mirroring the plan's explicit stub instruction.
vi.mock("../branch/workplan/WorkPlanModule", () => ({
  default: () => <div data-testid="workplan-stub" />,
}));

function makeRail(overrides: Partial<RailOut> = {}): RailOut {
  return {
    children_title: "פירוק לפי מערכת",
    children: [
      { label: "מיזוג אוויר", score: 71, band: "orange", target_scope: "equipment:1", count: null },
      { label: "לוח חשמל ואיכות רשת", score: 82, band: "orange", target_scope: "equipment:2", count: null },
      { label: "UPS וחשמל חירום", score: 100, band: "green", target_scope: "equipment:3", count: null },
      { label: "סביבה, מים ותאורה", score: 100, band: "green", target_scope: "equipment:4", count: null },
    ],
    work: { open: 8, in_progress: 14, done: 39, mode: "aggregate" },
    ...overrides,
  };
}

test("branch mode: renders the child tiles and mounts the WorkPlanModule stub", () => {
  render(<ScopeRail rail={makeRail()} scopeLevel="branch" branchId={5} onDrill={vi.fn()} />);

  expect(screen.getByText("מיזוג אוויר")).toBeInTheDocument();
  expect(screen.getByText("לוח חשמל ואיכות רשת")).toBeInTheDocument();
  expect(screen.getByText("UPS וחשמל חירום")).toBeInTheDocument();
  expect(screen.getByText("סביבה, מים ותאורה")).toBeInTheDocument();
  expect(screen.getByTestId("workplan-stub")).toBeInTheDocument();
});

test("aggregate mode: child tiles call onDrill with the tile's target_scope on click", () => {
  const onDrill = vi.fn();
  const rail = makeRail({
    children_title: "פירוק לפי אזור",
    children: [
      { label: "צפון", score: 94, band: "orange", target_scope: "region:צפון", count: 50 },
      { label: "מרכז", score: 97, band: "green", target_scope: "region:מרכז", count: 50 },
    ],
  });
  render(<ScopeRail rail={rail} scopeLevel="national" branchId={null} onDrill={onDrill} />);

  fireEvent.click(screen.getByText("צפון"));
  expect(onDrill).toHaveBeenCalledWith("region:צפון");
});

test("aggregate mode: renders the work-count trio (open/in_progress/done)", () => {
  render(
    <ScopeRail
      rail={makeRail({ work: { open: 8, in_progress: 14, done: 39, mode: "aggregate" } })}
      scopeLevel="national"
      branchId={null}
      onDrill={vi.fn()}
    />,
  );

  expect(screen.getByText("קריאות פתוחות")).toBeInTheDocument();
  expect(screen.getByText("8")).toBeInTheDocument();
  expect(screen.getByText("בביצוע")).toBeInTheDocument();
  expect(screen.getByText("14")).toBeInTheDocument();
  expect(screen.getByText("הושלמו")).toBeInTheDocument();
  expect(screen.getByText("39")).toBeInTheDocument();

  expect(screen.queryByTestId("workplan-stub")).not.toBeInTheDocument();
});

test("aggregate mode: shows an optional count suffix when non-null", () => {
  const rail = makeRail({
    children: [{ label: "צפון", score: 94, band: "orange", target_scope: "region:צפון", count: 50 }],
  });
  render(<ScopeRail rail={rail} scopeLevel="national" branchId={null} onDrill={vi.fn()} />);

  expect(screen.getByText("50 סניפים")).toBeInTheDocument();
});

test("a branch/system tile's count renders as an open-issue suffix, not סניפים", () => {
  const rail = makeRail({
    children: [{ label: "מיזוג אוויר", score: 71, band: "orange", target_scope: "branch:5", count: 3 }],
  });
  render(<ScopeRail rail={rail} scopeLevel="branch" branchId={5} onDrill={vi.fn()} />);

  expect(screen.getByText("3 פתוחות")).toBeInTheDocument();
  expect(screen.queryByText("3 סניפים")).not.toBeInTheDocument();
});

test("child tile score pill uses the band color class", () => {
  const rail = makeRail({
    children: [{ label: "מיזוג אוויר", score: 71, band: "orange", target_scope: "equipment:1", count: null }],
  });
  render(<ScopeRail rail={rail} scopeLevel="branch" branchId={5} onDrill={vi.fn()} />);

  expect(screen.getByText("71")).toHaveClass("text-orange-600");
});

test("a tile with score=null shows no score pill", () => {
  const rail = makeRail({
    children: [{ label: "מיזוג אוויר", score: null, band: null, target_scope: "equipment:1", count: null }],
  });
  render(<ScopeRail rail={rail} scopeLevel="branch" branchId={5} onDrill={vi.fn()} />);

  expect(screen.getByText("מיזוג אוויר")).toBeInTheDocument();
  expect(screen.queryByText(/^\d+$/)).not.toBeInTheDocument();
});

test("box 1 is omitted when rail.children is empty (leaf scope)", () => {
  const rail = makeRail({ children_title: "ציוד", children: [] });
  render(<ScopeRail rail={rail} scopeLevel="equipment" branchId={5} onDrill={vi.fn()} />);

  expect(screen.queryByText("ציוד")).not.toBeInTheDocument();
});
