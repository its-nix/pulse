import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { SituationOut } from "./api/types";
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
 * `/api/me` and `/api/situation` calls made the second `.json()` throw silently, so
 * SituationView never rendered its data even though the test passed via Header assertions alone.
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

const NATIONAL_MANAGER_ME = {
  username: "arik",
  display_name: "אריק — מנהל אחזקה ארצי",
  role: "national_manager",
  region: null,
};

function makeSituation(overrides: Partial<SituationOut> = {}): SituationOut {
  return {
    scope: { level: "national", id: "national" },
    breadcrumb: [{ label: "תמונת מצב ארצית", scope: "national" }],
    verdict: {
      title: "הצי הארצי",
      score: 91.4,
      band: "green",
      trend_delta: null,
      trend_label: "יציב",
      sentence: "הצי הארצי תקין.",
      meta: { branches: "42" },
      kpis: [],
    },
    feed: [],
    rail: { children_title: "פירוק לפי אזור", children: [], work: { open: 0, in_progress: 0, done: 0, mode: "aggregate" } },
    branches: [],
    ...overrides,
  };
}

/** Sets the browser's starting URL before `<App />` mounts its (real, non-Memory) BrowserRouter. */
function setInitialUrl(path: string) {
  window.history.pushState({}, "", path);
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

test("unauthenticated: renders the login form", async () => {
  // mount /api/me -> 401
  stubFetch({ status: 401, body: { detail: "not_authenticated" } });
  render(<App />);
  expect(
    await screen.findByRole("button", { name: "התחברות" }),
  ).toBeInTheDocument();
});

test("authenticated: renders the shell with display name, logout, and the situation data", async () => {
  stubFetchByUrl({
    "/api/me": { status: 200, body: NATIONAL_MANAGER_ME },
    "/api/situation": { status: 200, body: makeSituation() },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);
  expect(
    await screen.findByText("אריק — מנהל אחזקה ארצי"),
  ).toBeInTheDocument();
  expect(screen.getByText(/בנק הפועלים/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "התנתקות" })).toBeInTheDocument();

  // Plan 10 Task 12: `/` now redirects into the situation view rather than rendering the
  // retired OverviewPage — proves the shell + SituationView integration actually renders.
  expect(await screen.findByText("הצי הארצי תקין.")).toBeInTheDocument();
  expect(window.location.pathname).toBe("/situation");
});

test("public demo: a visitor lands signed in under the neutral branding with the data notice", async () => {
  stubFetchByUrl({
    "/api/me": { status: 401, body: { detail: "not_authenticated" } },
    "/api/public-demo/login": {
      status: 200,
      body: { username: "galit.exec", display_name: "גלית — הנהלה", role: "executive", region: null },
    },
    "/api/public-demo": { status: 200, body: { enabled: true } },
    "/api/branding": {
      status: 200,
      body: {
        product_name: "Pulse",
        org_name: "בנק לדוגמה",
        partner_logo: false,
        data_notice: "כל הנתונים בהדגמה זו מדומים",
      },
    },
    "/api/situation": { status: 200, body: makeSituation() },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);
  expect(await screen.findByText("גלית — הנהלה")).toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("כל הנתונים בהדגמה זו מדומים");
  expect(screen.getByText("Pulse")).toBeInTheDocument();
  expect(screen.queryByText(/בנק הפועלים/)).not.toBeInTheDocument();
  expect(document.title).toBe("Pulse — בנק לדוגמה");
});

test("/branch?id=5 redirects to /situation?scope=branch:5", async () => {
  setInitialUrl("/branch?id=5");
  stubFetchByUrl({
    "/api/me": { status: 200, body: NATIONAL_MANAGER_ME },
    "/api/situation": { status: 200, body: makeSituation({ scope: { level: "branch", id: "5" } }) },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);

  await waitFor(() => {
    expect(window.location.pathname).toBe("/situation");
    expect(window.location.search).toBe(`?scope=${encodeURIComponent("branch:5")}`);
  });
});

test("/branch with no ?id= redirects to /situation (role-defaulted landing)", async () => {
  setInitialUrl("/branch");
  stubFetchByUrl({
    "/api/me": { status: 200, body: NATIONAL_MANAGER_ME },
    "/api/situation": { status: 200, body: makeSituation() },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);

  await waitFor(() => {
    expect(window.location.pathname).toBe("/situation");
  });
});

test("/alerts redirects to /situation (the feed subsumes the alerts center)", async () => {
  setInitialUrl("/alerts");
  stubFetchByUrl({
    "/api/me": { status: 200, body: NATIONAL_MANAGER_ME },
    "/api/situation": { status: 200, body: makeSituation() },
    "/api/alerts/badge": { status: 200, body: { open: 0 } },
  });
  render(<App />);

  await waitFor(() => {
    expect(window.location.pathname).toBe("/situation");
  });
  expect(await screen.findByText("הצי הארצי תקין.")).toBeInTheDocument();
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir")).toBe("rtl");
});
