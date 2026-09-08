import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { FeedItemOut } from "../api/types";
import FeedItem from "./FeedItem";

function makeItem(overrides: Partial<FeedItemOut> = {}): FeedItemOut {
  return {
    id: "alert:1",
    kind: "alert",
    severity: "critical",
    title: "כשל מיסב צפוי",
    context: "מיזוג אוויר · מדחס 2",
    narration: null,
    recommended_action: null,
    eta_label: null,
    confidence: null,
    value_ils: null,
    score: null,
    band: null,
    target_scope: null,
    evidence: null,
    primary_action: null,
    lens: null,
    ...overrides,
  };
}

// --- forecast variant --------------------------------------------------------------

test("forecast item renders eta_label and the dashed recommended_action box", () => {
  const item = makeItem({
    id: "finding:7",
    kind: "forecast",
    severity: "critical",
    eta_label: "בעוד ~9 ימים",
    recommended_action: "תזמן טיפול מונע",
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);

  expect(screen.getByText("בעוד ~9 ימים")).toBeInTheDocument();
  expect(screen.getByText("פעולה מומלצת: תזמן טיפול מונע").className).toMatch(/border-dashed/);
});

test("forecast/alert item's evidence link calls onEvidence with item.evidence", () => {
  const onEvidence = vi.fn();
  const item = makeItem({
    kind: "forecast",
    evidence: { branch_id: 5, system: "hvac" },
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={onEvidence} />);

  screen.getByText("הצג נתונים ↗").click();
  expect(onEvidence).toHaveBeenCalledWith({ branch_id: 5, system: "hvac" });
});

test("leaf item's primary_action button calls onAction with the action", () => {
  const onAction = vi.fn();
  const item = makeItem({
    primary_action: { kind: "service_call", label: "פתח קריאת שירות", alert_id: 1, branch_id: 5 },
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={onAction} onEvidence={vi.fn()} />);

  screen.getByText("פתח קריאת שירות").click();
  expect(onAction).toHaveBeenCalledWith({ kind: "service_call", label: "פתח קריאת שירות", alert_id: 1, branch_id: 5 });
});

// --- alert with null primary_action (executive read-only) -------------------------

test("alert item with primary_action=null renders no action button", () => {
  const item = makeItem({ primary_action: null });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);

  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

// --- scope variant -------------------------------------------------------------

test("scope item renders the score badge and calls onDrill(target_scope) on the drill link", () => {
  const onDrill = vi.fn();
  const item = makeItem({
    id: "branch:12",
    kind: "scope",
    severity: "warning",
    title: "סניף חיפה",
    context: "לחץ סינון גבוה במחליף חום · צפון",
    score: 68,
    band: "orange",
    target_scope: "branch:12",
  });
  render(<FeedItem item={item} onDrill={onDrill} onAction={vi.fn()} onEvidence={vi.fn()} />);

  expect(screen.getByTestId("score-badge")).toHaveTextContent("68");
  screen.getByText("היכנס לסניף ↗").click();
  expect(onDrill).toHaveBeenCalledWith("branch:12");
});

// --- pattern variant -------------------------------------------------------------

test("pattern item renders ₪value and calls onAction (convert) on the purple button", () => {
  const onAction = vi.fn();
  const item = makeItem({
    id: "insight:3",
    kind: "pattern",
    severity: "info",
    title: "רכש מרוכז למסננים",
    context: "רכישה מרוכזת של מסנני HVAC בכל הצי · רכש",
    value_ils: 18000,
    primary_action: { kind: "convert_insight", label: "המר לתוכנית עבודה", insight_id: 3 },
    lens: "insights",
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={onAction} onEvidence={vi.fn()} />);

  expect(screen.getByText("₪18000")).toBeInTheDocument();
  screen.getByText("המר לתוכנית עבודה").click();
  expect(onAction).toHaveBeenCalledWith({
    kind: "convert_insight",
    label: "המר לתוכנית עבודה",
    insight_id: 3,
    lens: "insights",
  });
});

test("pattern item's הצג פירוט link calls onAction with kind open_insight_lens and the item's lens", () => {
  const onAction = vi.fn();
  const item = makeItem({
    id: "insight:3",
    kind: "pattern",
    severity: "info",
    title: "רכש מרוכז למסננים",
    primary_action: { kind: "convert_insight", label: "המר לתוכנית עבודה", insight_id: 3 },
    lens: "insights",
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={onAction} onEvidence={vi.fn()} />);

  screen.getByText("הצג פירוט ↗").click();
  expect(onAction).toHaveBeenCalledWith({
    kind: "open_insight_lens",
    label: "פירוט",
    insight_id: 3,
    lens: "insights",
  });
});

test("energy-category pattern item's הצג פירוט link carries lens=energy", () => {
  const onAction = vi.fn();
  const item = makeItem({
    id: "insight:9",
    kind: "pattern",
    severity: "info",
    title: "חיסכון באנרגיה",
    primary_action: { kind: "convert_insight", label: "המר לתוכנית עבודה", insight_id: 9 },
    lens: "energy",
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={onAction} onEvidence={vi.fn()} />);

  screen.getByText("הצג פירוט ↗").click();
  expect(onAction).toHaveBeenCalledWith({
    kind: "open_insight_lens",
    label: "פירוט",
    insight_id: 9,
    lens: "energy",
  });
});

test("pattern item with null primary_action still exposes the הצג פירוט deep-link", () => {
  const onAction = vi.fn();
  const item = makeItem({
    id: "insight:3",
    kind: "pattern",
    severity: "info",
    title: "רכש מרוכז למסננים",
    primary_action: null,
    lens: "insights",
  });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={onAction} onEvidence={vi.fn()} />);

  expect(screen.queryByText("המר לתוכנית עבודה")).not.toBeInTheDocument();
  screen.getByText("הצג פירוט ↗").click();
  expect(onAction).toHaveBeenCalledWith({
    kind: "open_insight_lens",
    label: "פירוט",
    insight_id: null,
    lens: "insights",
  });
});

// --- data-testid ------------------------------------------------------------------

test("card carries data-testid keyed by item.id", () => {
  const item = makeItem({ id: "alert:42" });
  render(<FeedItem item={item} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);
  expect(screen.getByTestId("feed-item-alert:42")).toBeInTheDocument();
});

// --- forecast confidence (ICP review 2026-09-08) ---
// The engine always computed the regression's fit quality and the UI discarded it. The
// operations buyer asked for the horizon AND its accuracy on the alert itself.

test("forecast shows its fit confidence as a percentage beside the ETA", () => {
  render(
    <FeedItem
      item={makeItem({ kind: "forecast", eta_label: "בעוד ~9 ימים", confidence: 0.87 })}
      onDrill={vi.fn()}
      onAction={vi.fn()}
      onEvidence={vi.fn()}
    />,
  );

  expect(screen.getByText("בעוד ~9 ימים")).toBeInTheDocument();
  expect(screen.getByTestId("forecast-confidence")).toHaveTextContent("ודאות 87%");
});

test("a weak fit is visually distinguished from a strong one", () => {
  const { rerender } = render(
    <FeedItem
      item={makeItem({ kind: "forecast", confidence: 0.95 })}
      onDrill={vi.fn()}
      onAction={vi.fn()}
      onEvidence={vi.fn()}
    />,
  );
  expect(screen.getByTestId("forecast-confidence").className).toContain("text-slate-500");

  rerender(
    <FeedItem
      item={makeItem({ kind: "forecast", confidence: 0.6 })}
      onDrill={vi.fn()}
      onAction={vi.fn()}
      onEvidence={vi.fn()}
    />,
  );
  expect(screen.getByTestId("forecast-confidence").className).toContain("text-amber-600");
});

test("an alert shows no confidence — a threshold breach has no fit to report", () => {
  render(
    <FeedItem
      item={makeItem({ kind: "alert", confidence: null })}
      onDrill={vi.fn()}
      onAction={vi.fn()}
      onEvidence={vi.fn()}
    />,
  );

  expect(screen.queryByTestId("forecast-confidence")).not.toBeInTheDocument();
});

test("a forecast with no stored fit renders its ETA and no confidence", () => {
  render(
    <FeedItem
      item={makeItem({ kind: "forecast", eta_label: "בעוד ~4 ימים", confidence: null })}
      onDrill={vi.fn()}
      onAction={vi.fn()}
      onEvidence={vi.fn()}
    />,
  );

  expect(screen.getByText("בעוד ~4 ימים")).toBeInTheDocument();
  expect(screen.queryByTestId("forecast-confidence")).not.toBeInTheDocument();
});
