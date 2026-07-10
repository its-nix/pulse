import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import type { Overview } from "./api/types";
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

/**
 * Routes each fetch() call to a fresh Response based on the request URL. A single shared
 * Response (as `stubFetch` above uses) can only have its body read once — reusing it across
 * `/api/me` and `/api/overview` calls made the second `.json()` throw silently, so
 * OverviewPage never rendered its data even though the test passed via Header assertions alone.
 */
function stubFetchByUrl(handlers: Record<string, { status: number; body: unknown }>) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      const match = Object.keys(handlers).find((key) => url.includes(key));
      if (!match) throw new Error(`no fetch stub configured for ${url}`);
      const { status, body } = handlers[match];
      return Promise.resolve(
        new Response(JSON.stringify(body), {
          status,
          headers: { "Content-Type": "application/json" },
        }),
      );
    }),
  );
}

function emptyOverview(): Overview {
  return {
    kpis: {
      national_score: 0,
      national_band: "green",
      open_critical: 0,
      open_warning: 0,
      gateways_online: 0,
      gateways_total: 100,
      realized_savings_ils: 0,
    },
    regions: [],
    priority_branches: [],
    recent_alerts: [],
  };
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

test("authenticated: renders the shell with display name, logout, and the overview data", async () => {
  stubFetchByUrl({
    "/api/me": {
      status: 200,
      body: {
        username: "arik",
        display_name: "אריק — מנהל אחזקה ארצי",
        role: "national_manager",
        region: null,
      },
    },
    "/api/overview": { status: 200, body: emptyOverview() },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);
  expect(
    await screen.findByText("אריק — מנהל אחזקה ארצי"),
  ).toBeInTheDocument();
  expect(screen.getByText(/סניפי בנק הפועלים/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "התנתקות" })).toBeInTheDocument();

  // Proves the shell + OverviewPage integration actually renders (not just the Header),
  // which the previous single-Response mock silently skipped.
  expect(await screen.findByText(/עודכן לאחרונה/)).toBeInTheDocument();
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir")).toBe("rtl");
});
