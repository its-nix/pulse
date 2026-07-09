import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";

function stubFetch({
  status,
  body,
}: {
  status: number;
  body: Record<string, unknown>;
}) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("unauthenticated: renders the login form", async () => {
  // mount /api/me -> 401
  stubFetch({ status: 401, body: { detail: "not_authenticated" } });
  render(<App />);
  expect(
    await screen.findByRole("button", { name: "התחברות" }),
  ).toBeInTheDocument();
});

test("authenticated: renders the shell with display name and logout", async () => {
  stubFetch({
    status: 200,
    body: {
      username: "arik",
      display_name: "אריק — מנהל אחזקה ארצי",
      role: "national_manager",
      region: null,
    },
  });
  render(<App />);
  expect(
    await screen.findByText("אריק — מנהל אחזקה ארצי"),
  ).toBeInTheDocument();
  expect(screen.getByText(/סניפי בנק הפועלים/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "התנתקות" })).toBeInTheDocument();
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir")).toBe("rtl");
});
