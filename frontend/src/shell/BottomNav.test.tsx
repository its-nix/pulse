import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";
import BottomNav from "./BottomNav";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <BottomNav />
    </MemoryRouter>,
  );
}

test("renders the three items with correct hrefs inside the bottom nav", () => {
  renderAt("/situation");
  const nav = screen.getByRole("navigation", { name: "ניווט תחתון" });
  expect(within(nav).getByRole("link", { name: "תמונת מצב" })).toHaveAttribute("href", "/situation");
  expect(within(nav).getByRole("link", { name: "תובנות AI" })).toHaveAttribute("href", "/insights");
  expect(within(nav).getByRole("link", { name: "אנרגיה" })).toHaveAttribute("href", "/energy");
  expect(within(nav).getAllByRole("link")).toHaveLength(3);
});

test("each item renders an inline (aria-hidden) svg icon", () => {
  renderAt("/situation");
  const nav = screen.getByRole("navigation", { name: "ניווט תחתון" });
  const icons = nav.querySelectorAll("svg[aria-hidden='true']");
  expect(icons).toHaveLength(3);
});

test("the active item gets the red text class, others are muted", () => {
  renderAt("/energy");
  const nav = screen.getByRole("navigation", { name: "ניווט תחתון" });
  expect(within(nav).getByRole("link", { name: "אנרגיה" }).className).toMatch(/text-blue-700/);
  expect(within(nav).getByRole("link", { name: "תמונת מצב" }).className).toMatch(/text-slate-500/);
  expect(within(nav).getByRole("link", { name: "תמונת מצב" }).className).not.toMatch(/text-blue-700/);
});
