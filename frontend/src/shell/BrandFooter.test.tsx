import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import BrandFooter from "./BrandFooter";

test("renders the NIX brand line: 'נבנה על ידי' + the NIX wordmark image", () => {
  render(<BrandFooter />);
  expect(screen.getByText("נבנה על ידי")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "NIX" })).toBeInTheDocument();
});
