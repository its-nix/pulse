import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import TabNav from "./TabNav";

test("renders all five tabs with verbatim labels", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <TabNav />
    </MemoryRouter>,
  );
  for (const label of ["תמונת מצב", "מסך סניף", "התראות", "תובנות AI", "אנרגיה"]) {
    expect(screen.getByRole("link", { name: new RegExp(label) })).toBeInTheDocument();
  }
});

test("active tab gets the red underline class, others do not", () => {
  render(
    <MemoryRouter initialEntries={["/insights"]}>
      <TabNav />
    </MemoryRouter>,
  );
  expect(screen.getByRole("link", { name: "תובנות AI" }).className).toMatch(
    /border-red-600/,
  );
  expect(screen.getByRole("link", { name: "תמונת מצב" }).className).not.toMatch(
    /border-red-600/,
  );
});

test("alerts counter badge hidden when count is 0 (default)", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <TabNav />
    </MemoryRouter>,
  );
  const alertsLink = screen.getByRole("link", { name: /התראות/ });
  expect(alertsLink.textContent).toBe("התראות");
});

test("alerts counter badge shows the count when > 0", () => {
  render(
    <MemoryRouter initialEntries={["/"]}>
      <TabNav alertsCount={3} />
    </MemoryRouter>,
  );
  const alertsLink = screen.getByRole("link", { name: /התראות/ });
  expect(alertsLink.textContent).toBe("התראות3");
});
