import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import type { BranchListItem, BranchSummary } from "../api/types";
import BranchPage from "./BranchPage";

// Mocking apiFetch at the module boundary (see overview.test.tsx for the same pattern): a
// single mock dispatches by request path so each test can stub /api/branches and
// /api/branches/:id/summary independently, including 404 rejections via the real ApiError
// class re-exported below.
const apiFetchMock = vi.hoisted(() => vi.fn());

vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
  ApiError: class ApiError extends Error {
    constructor(
      public status: number,
      public detail: string,
    ) {
      super(`${status}: ${detail}`);
    }
  },
}));

// eslint-disable-next-line import/first -- must follow vi.mock so the mocked class is used
import { ApiError } from "../api/client";

function makeBranches(): BranchListItem[] {
  return [
    { id: 1, name: "סניף חיפה", region: "צפון", size: "medium", gateway_online: true, points: 42 },
    { id: 2, name: "סניף תל אביב", region: "מרכז", size: "large", gateway_online: false, points: 60 },
  ];
}

function makeSummary(overrides: Partial<BranchSummary> = {}): BranchSummary {
  return {
    branch: {
      id: 1,
      name: "סניף חיפה",
      region: "צפון",
      size: "medium",
      gateway_online: true,
      address: "רחוב הרצל 1",
    },
    health: {
      score: 91.4,
      band: "green",
      systems: {
        hvac: { score: 95, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
        electrical: { score: 88, band: "orange", open_critical: 0, open_warning: 1, open_trend: 0 },
        ups: { score: 99, band: "green", open_critical: 0, open_warning: 0, open_trend: 0 },
        environment: { score: 60, band: "red", open_critical: 1, open_warning: 0, open_trend: 0 },
      },
    },
    meta: { points: 42, phase_nominal_amps: 125, last_reading_ts: "2026-07-08T10:15:30Z" },
    system_notes: { hvac: "תקין", electrical: "במעקב", ups: "תקין", environment: "דורש טיפול" },
    ...overrides,
  };
}

type SummaryStub = BranchSummary | "404";

function mockApi({
  branches = makeBranches(),
  summaries = {},
}: {
  branches?: BranchListItem[];
  summaries?: Record<number, SummaryStub>;
} = {}) {
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches") return Promise.resolve(branches);
    const match = path.match(/^\/api\/branches\/(\d+)\/summary$/);
    if (match) {
      const id = Number(match[1]);
      const stub = summaries[id];
      if (stub === "404") return Promise.reject(new ApiError(404, "not_found"));
      if (stub) return Promise.resolve(stub);
      return Promise.reject(new Error(`no summary stub configured for branch ${id}`));
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

/** Renders BranchPage under a router with a visible location probe for navigation assertions. */
function renderPage(initialEntries: string[]) {
  function LocationProbe() {
    const location = useLocation();
    return <div data-testid="location">{location.pathname + location.search}</div>;
  }

  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <LocationProbe />
      <Routes>
        <Route path="/branch" element={<BranchPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

test("renders summary: branch name, health score, and the four verbatim system labels + notes", async () => {
  mockApi({ summaries: { 1: makeSummary() } });
  renderPage(["/branch?id=1"]);

  expect(await screen.findByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.getByText("91.4")).toBeInTheDocument();

  for (const label of ["מיזוג אוויר", "לוח חשמל ואיכות רשת", "UPS וחשמל חירום", "סביבה, מים ותאורה"]) {
    expect(screen.getByText(label)).toBeInTheDocument();
  }
  expect(within(screen.getByTestId("system-tile-hvac")).getByText("תקין")).toBeInTheDocument();
  expect(within(screen.getByTestId("system-tile-electrical")).getByText("במעקב")).toBeInTheDocument();
  expect(within(screen.getByTestId("system-tile-environment")).getByText("דורש טיפול")).toBeInTheDocument();
});

test("selector lists scoped branches and changing it navigates to the new id", async () => {
  mockApi({
    summaries: {
      1: makeSummary(),
      2: makeSummary({
        branch: { ...makeSummary().branch, id: 2, name: "סניף תל אביב" },
      }),
    },
  });
  renderPage(["/branch?id=1"]);
  await screen.findByText("סניף חיפה");

  const select = screen.getByLabelText("בחר סניף") as HTMLSelectElement;
  const options = within(select).getAllByRole("option");
  expect(options.map((o) => o.textContent)).toEqual(["סניף חיפה — צפון", "סניף תל אביב — מרכז"]);

  await act(async () => {
    fireEvent.change(select, { target: { value: "2" } });
  });

  expect(screen.getByTestId("location").textContent).toBe("/branch?id=2");
  expect(await screen.findByText("סניף תל אביב")).toBeInTheDocument();
});

test("no id in the URL auto-navigates (replace) to the first branch from the list", async () => {
  mockApi({ summaries: { 1: makeSummary() } });
  renderPage(["/branch"]);

  expect(await screen.findByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.getByTestId("location").textContent).toBe("/branch?id=1");
});

test("a 404 from the summary endpoint shows the not-found state instead of crashing", async () => {
  mockApi({ summaries: { 1: "404" } });
  renderPage(["/branch?id=1"]);

  expect(await screen.findByText("סניף לא נמצא")).toBeInTheDocument();
});

test("network error shows retry banner and retry refetches", async () => {
  // First call fails with a network error (non-404), then succeeds
  let callCount = 0;
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches") return Promise.resolve(makeBranches());
    const match = path.match(/^\/api\/branches\/(\d+)\/summary$/);
    if (match) {
      callCount++;
      if (callCount === 1) {
        return Promise.reject(new Error("network error"));
      }
      return Promise.resolve(makeSummary());
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
  renderPage(["/branch?id=1"]);

  // Error banner should appear
  expect(await screen.findByText("שגיאה בטעינת הנתונים")).toBeInTheDocument();
  const retryButton = screen.getByRole("button", { name: "נסה שוב" });
  expect(retryButton).toBeInTheDocument();

  // Click retry
  await act(async () => {
    fireEvent.click(retryButton);
  });

  // Summary should now render
  expect(await screen.findByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.queryByText("שגיאה בטעינת הנתונים")).not.toBeInTheDocument();
});
