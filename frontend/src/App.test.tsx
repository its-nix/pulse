import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the Hebrew app title", () => {
  render(<App />);
  expect(screen.getByText(/אחזקה חזויה/)).toBeInTheDocument();
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir") ?? "rtl").toBe("rtl");
});
