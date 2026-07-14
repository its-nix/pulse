import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import TabNav from "./TabNav";

test("renders exactly the three collapsed tabs with verbatim labels", () => {
  render(
    <MemoryRouter initialEntries={["/situation"]}>
      <TabNav />
    </MemoryRouter>,
  );
  for (const label of ["תמונת מצב", "תובנות AI", "אנרגיה"]) {
    expect(screen.getByRole("link", { name: label })).toBeInTheDocument();
  }
  expect(screen.getAllByRole("link")).toHaveLength(3);
});

test("the three tabs link to /situation, /insights, /energy", () => {
  render(
    <MemoryRouter initialEntries={["/situation"]}>
      <TabNav />
    </MemoryRouter>,
  );
  expect(screen.getByRole("link", { name: "תמונת מצב" })).toHaveAttribute("href", "/situation");
  expect(screen.getByRole("link", { name: "תובנות AI" })).toHaveAttribute("href", "/insights");
  expect(screen.getByRole("link", { name: "אנרגיה" })).toHaveAttribute("href", "/energy");
});

test("the retired מסך סניף and התראות tabs are gone", () => {
  render(
    <MemoryRouter initialEntries={["/situation"]}>
      <TabNav />
    </MemoryRouter>,
  );
  expect(screen.queryByRole("link", { name: "מסך סניף" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "התראות" })).not.toBeInTheDocument();
});

test("active tab gets the red underline class, others do not", () => {
  render(
    <MemoryRouter initialEntries={["/insights"]}>
      <TabNav />
    </MemoryRouter>,
  );
  expect(screen.getByRole("link", { name: "תובנות AI" }).className).toMatch(
    /border-blue-600/,
  );
  expect(screen.getByRole("link", { name: "תמונת מצב" }).className).not.toMatch(
    /border-blue-600/,
  );
});

test("accepts an unused alertsCount prop without rendering a badge (Header.tsx pass-through compat)", () => {
  render(
    <MemoryRouter initialEntries={["/situation"]}>
      <TabNav alertsCount={3} />
    </MemoryRouter>,
  );
  expect(screen.getByRole("link", { name: "תמונת מצב" }).textContent).toBe("תמונת מצב");
});
