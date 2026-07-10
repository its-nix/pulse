import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import type { RecentAlert } from "../api/types";
import RecentAlerts from "./RecentAlerts";

const NOW = new Date("2026-07-10T12:00:00Z");

function renderAlerts(alerts: RecentAlert[]) {
  return render(
    <MemoryRouter>
      <RecentAlerts alerts={alerts} />
    </MemoryRouter>,
  );
}

test("empty state shows the Hebrew 'no open alerts' message", () => {
  renderAlerts([]);
  expect(screen.getByText("אין התראות פתוחות")).toBeInTheDocument();
});

test("renders severity dot, title, branch, and links each row to /alerts", () => {
  renderAlerts([
    { id: 1, branch_name: "סניף חיפה", title: "עליית רעידות במדחס", severity: "critical", opened_at: NOW.toISOString() },
  ]);

  const link = screen.getByRole("link");
  expect(link).toHaveAttribute("href", "/alerts");
  expect(link.textContent).toContain("עליית רעידות במדחס");
  expect(link.textContent).toContain("סניף חיפה");
});

test("renders multiple alerts in the given order", () => {
  renderAlerts([
    { id: 1, branch_name: "סניף א", title: "התראה א", severity: "critical", opened_at: "2026-07-10T11:00:00Z" },
    { id: 2, branch_name: "סניף ב", title: "התראה ב", severity: "warning", opened_at: "2026-07-10T11:30:00Z" },
  ]);

  const links = screen.getAllByRole("link");
  expect(links).toHaveLength(2);
  expect(links[0].textContent).toContain("התראה א");
  expect(links[1].textContent).toContain("התראה ב");
});
