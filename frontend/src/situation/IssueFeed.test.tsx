import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { FeedItemOut } from "../api/types";
import IssueFeed from "./IssueFeed";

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

test("header shows the item count", () => {
  const items = [makeItem({ id: "alert:1" }), makeItem({ id: "alert:2" })];
  render(<IssueFeed items={items} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);
  expect(screen.getByText("מה דורש ממני טיפול (2)")).toBeInTheDocument();
});

test("renders one FeedItem per item", () => {
  const items = [makeItem({ id: "alert:1" }), makeItem({ id: "alert:2" }), makeItem({ id: "alert:3" })];
  render(<IssueFeed items={items} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);
  expect(screen.getByTestId("feed-item-alert:1")).toBeInTheDocument();
  expect(screen.getByTestId("feed-item-alert:2")).toBeInTheDocument();
  expect(screen.getByTestId("feed-item-alert:3")).toBeInTheDocument();
});

test("empty items renders the Hebrew empty state with header count 0", () => {
  render(<IssueFeed items={[]} onDrill={vi.fn()} onAction={vi.fn()} onEvidence={vi.fn()} />);
  expect(screen.getByText("מה דורש ממני טיפול (0)")).toBeInTheDocument();
  const empty = screen.getByText("אין פריטים הדורשים טיפול");
  expect(empty.className).toMatch(/border-dashed/);
  expect(screen.queryByTestId(/^feed-item-/)).not.toBeInTheDocument();
});
