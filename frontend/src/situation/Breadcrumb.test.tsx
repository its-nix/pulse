import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { CrumbOut } from "../api/types";
import Breadcrumb from "./Breadcrumb";

const crumbs: CrumbOut[] = [
  { label: "תמונת מצב ארצית", scope: "national" },
  { label: "צפון", scope: "region:צפון" },
  { label: "סניף רחובות ב'", scope: "branch:5" },
];

test("renders the full crumb chain", () => {
  render(<Breadcrumb crumbs={crumbs} onNavigate={vi.fn()} />);

  expect(screen.getByText("תמונת מצב ארצית")).toBeInTheDocument();
  expect(screen.getByText("צפון")).toBeInTheDocument();
  expect(screen.getByText("סניף רחובות ב'")).toBeInTheDocument();
});

test("the last crumb is the current scope: not a button/link", () => {
  render(<Breadcrumb crumbs={crumbs} onNavigate={vi.fn()} />);

  expect(screen.queryByRole("button", { name: "סניף רחובות ב'" })).not.toBeInTheDocument();
  const last = screen.getByText("סניף רחובות ב'");
  expect(last.tagName).not.toBe("BUTTON");
});

test("clicking an earlier crumb calls onNavigate with that crumb's scope", () => {
  const onNavigate = vi.fn();
  render(<Breadcrumb crumbs={crumbs} onNavigate={onNavigate} />);

  fireEvent.click(screen.getByRole("button", { name: "צפון" }));
  expect(onNavigate).toHaveBeenCalledWith("region:צפון");

  fireEvent.click(screen.getByRole("button", { name: "תמונת מצב ארצית" }));
  expect(onNavigate).toHaveBeenCalledWith("national");
});
