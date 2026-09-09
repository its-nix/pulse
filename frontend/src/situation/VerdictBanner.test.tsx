import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { VerdictOut } from "../api/types";
import VerdictBanner from "./VerdictBanner";

// Pure presentational component (HealthRing is plain SVG, no router/context deps) — render
// directly with no providers, mirroring the SituationView.test.tsx fixture shape for VerdictOut.
function makeVerdict(overrides: Partial<VerdictOut> = {}): VerdictOut {
  return {
    title: "סניף רחובות ב'",
    score: 71,
    band: "orange",
    trend_delta: -12,
    trend_label: "דורש טיפול ▾ ירד מ‑83 השבוע",
    sentence: "הבעיה הדחופה: כשל מיסב צפוי במדחס 2 בעוד ~9 ימים.",
    meta: { גודל: "בינוני", "נקודות ניטור": "33" },
    kpis: [],
    ...overrides,
  };
}

test("renders the title heading and the sentence", () => {
  render(<VerdictBanner verdict={makeVerdict()} />);

  expect(screen.getByRole("heading", { name: "סניף רחובות ב'" })).toBeInTheDocument();
  expect(screen.getByText(/הבעיה הדחופה/)).toBeInTheDocument();
});

test("renders the HealthRing showing the score", () => {
  render(<VerdictBanner verdict={makeVerdict({ score: 71 })} />);

  expect(screen.getByLabelText("ציון בריאות 71.0")).toBeInTheDocument();
});

test("renders trend_label when present", () => {
  render(<VerdictBanner verdict={makeVerdict({ trend_label: "יציב ▴" })} />);

  expect(screen.getByText("יציב ▴")).toBeInTheDocument();
});

test("omits the trend line when trend_label is null", () => {
  render(<VerdictBanner verdict={makeVerdict({ trend_label: null })} />);

  expect(screen.queryByText("יציב ▴")).not.toBeInTheDocument();
});

test("renders the numeric trend_delta next to the label", () => {
  render(<VerdictBanner verdict={makeVerdict({ trend_label: "יציב ▴", trend_delta: -12 })} />);

  expect(screen.getByText("יציב ▴")).toBeInTheDocument();
  expect(screen.getByText("(-12 נק')")).toBeInTheDocument();
});

test("positive trend_delta gets a leading + sign", () => {
  render(<VerdictBanner verdict={makeVerdict({ trend_label: "עלה ▴", trend_delta: 7 })} />);

  expect(screen.getByText("(+7 נק')")).toBeInTheDocument();
});

test("no numeric delta shown when trend_delta is null", () => {
  render(<VerdictBanner verdict={makeVerdict({ trend_label: "יציב", trend_delta: null })} />);

  expect(screen.getByText("יציב")).toBeInTheDocument();
  expect(screen.queryByText(/נק'/)).not.toBeInTheDocument();
});

test("aggregate fixture: KPI values render with tone-driven color classes", () => {
  render(
    <VerdictBanner
      verdict={makeVerdict({
        band: "green",
        kpis: [
          { label: "קריטי פתוח", value: "1", tone: "red", detail: null },
          { label: "אזהרות", value: "7", tone: "orange", detail: null },
          { label: "חיסכון החודש", value: "₪284K", tone: "neutral", detail: null },
        ],
      })}
    />,
  );

  expect(screen.getByText("1")).toHaveClass("text-red-600");
  expect(screen.getByText("7")).toHaveClass("text-orange-600");
  expect(screen.getByText("₪284K")).toHaveClass("text-slate-900");
});

test("leaf fixture (kpis empty): renders no KPI row", () => {
  render(<VerdictBanner verdict={makeVerdict({ kpis: [] })} />);

  expect(screen.queryByText("קריטי פתוח")).not.toBeInTheDocument();
});

test("band drives the text color class (green band trend label)", () => {
  render(<VerdictBanner verdict={makeVerdict({ band: "green", trend_label: "יציב" })} />);

  expect(screen.getByText("יציב")).toHaveClass("text-emerald-700");
});

// --- band action + KPI method (ICP review 2026-09-08) ---

test("each band states the action that differs between bands", () => {
  const { rerender } = render(<VerdictBanner verdict={makeVerdict({ band: "green" })} />);
  const green = screen.getByTestId("band-action").textContent;

  rerender(<VerdictBanner verdict={makeVerdict({ band: "orange" })} />);
  const orange = screen.getByTestId("band-action").textContent;

  rerender(<VerdictBanner verdict={makeVerdict({ band: "red" })} />);
  const red = screen.getByTestId("band-action").textContent;

  // The whole point: a score the operator cannot triage is worse than nothing, so the three
  // bands must not say the same thing.
  expect(new Set([green, orange, red]).size).toBe(3);
  expect(red).toMatch(/מיידית/);
});

test("a KPI carrying a method renders it under the number", () => {
  render(
    <VerdictBanner
      verdict={makeVerdict({
        kpis: [
          {
            label: "חיסכון החודש",
            value: "₪12,600",
            tone: "neutral",
            detail: "אחזקה ₪4,200 · נזק שנמנע ₪7,500",
          },
        ],
      })}
    />,
  );

  expect(screen.getByTestId("kpi-detail-חיסכון החודש")).toHaveTextContent(
    "אחזקה ₪4,200 · נזק שנמנע ₪7,500",
  );
});

test("a KPI with no method renders none rather than an empty line", () => {
  render(
    <VerdictBanner
      verdict={makeVerdict({ kpis: [{ label: "קריטי פתוח", value: "1", tone: "red", detail: null }] })}
    />,
  );

  expect(screen.queryByTestId("kpi-detail-קריטי פתוח")).not.toBeInTheDocument();
});
