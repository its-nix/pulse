import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { BranchCharts, BranchListItem, BranchPoint, BranchSummary } from "../api/types";
import BranchPage from "./BranchPage";

// jsdom has no canvas support, so ECharts' `init()` throws in this environment. The chart
// components (Task 4) are exercised for real in options.test.ts (pure option builders) and
// manually in the browser; here we only need to know BranchPage renders the charts section
// and passes data through, so the shared EChart wrapper is stubbed out with a plain div.
vi.mock("./charts/EChart", () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="echart-stub" data-option={JSON.stringify(option)} />
  ),
}));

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
type ChartsStub = BranchCharts | "404";
type PointsStub = BranchPoint[] | "404";

/** Matches the backend's empty-readings shape (`test_charts_empty_readings_returns_empty_not_500`). */
function makeCharts(overrides: Partial<BranchCharts> = {}): BranchCharts {
  return { vibration: [], ups_impedance: [], phase_balance: null, ...overrides };
}

function mockApi({
  branches = makeBranches(),
  summaries = {},
  charts = {},
  points = {},
}: {
  branches?: BranchListItem[];
  summaries?: Record<number, SummaryStub>;
  charts?: Record<number, ChartsStub>;
  points?: Record<number, PointsStub>;
} = {}) {
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches") return Promise.resolve(branches);
    const summaryMatch = path.match(/^\/api\/branches\/(\d+)\/summary$/);
    if (summaryMatch) {
      const id = Number(summaryMatch[1]);
      const stub = summaries[id];
      if (stub === "404") return Promise.reject(new ApiError(404, "not_found"));
      if (stub) return Promise.resolve(stub);
      return Promise.reject(new Error(`no summary stub configured for branch ${id}`));
    }
    const chartsMatch = path.match(/^\/api\/branches\/(\d+)\/charts$/);
    if (chartsMatch) {
      const id = Number(chartsMatch[1]);
      const stub = charts[id];
      if (stub === "404") return Promise.reject(new ApiError(404, "not_found"));
      // Default: empty charts (matches the backend's no-readings-yet shape) so tests that
      // don't care about charts don't need to stub them explicitly.
      return Promise.resolve(stub ?? makeCharts());
    }
    const pointsMatch = path.match(/^\/api\/branches\/(\d+)\/points$/);
    if (pointsMatch) {
      const id = Number(pointsMatch[1]);
      const stub = points[id];
      if (stub === "404") return Promise.reject(new ApiError(404, "not_found"));
      // Default: no points, so LiveCurrentChart's useLiveTelemetry never opens a real WebSocket
      // in tests that don't care about the live tier (jsdom does implement WebSocket, so an
      // unstubbed non-empty point list would otherwise attempt a real network connection).
      return Promise.resolve(stub ?? []);
    }
    // Work-plan module (Plan 6 Task 6): tests that don't care about it get a stable empty plan
    // rather than an unhandled-path rejection (WorkPlanModule.test.tsx covers it in depth).
    if (/^\/api\/branches\/\d+\/work-plan(\?.*)?$/.test(path)) {
      return Promise.resolve({
        day: "2026-07-08",
        strip: [],
        chips: { done: 0, in_progress: 0, planned: 0 },
        groups: [],
      });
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

afterEach(() => {
  vi.useRealTimers();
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
    if (/^\/api\/branches\/\d+\/charts$/.test(path)) return Promise.resolve(makeCharts());
    if (/^\/api\/branches\/\d+\/points$/.test(path)) return Promise.resolve([]);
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

test("renders the four operational charts once /charts data has loaded", async () => {
  const chartsData = makeCharts({
    vibration: [{ equipment_label: "מדחס 1", points: [{ bucket: "2026-07-01T00:00:00Z", value: 3.1 }] }],
    ups_impedance: [
      {
        equipment_label: "UPS-1",
        baseline: 8.0,
        replace_line: 9.2,
        warn: true,
        points: [{ month: "2026-06", value: 9.5 }],
      },
    ],
    phase_balance: { l1: 90, l2: 80, l3: 82, ts: "2026-07-08T10:00:00Z" },
  });
  mockApi({ summaries: { 1: makeSummary() }, charts: { 1: chartsData } });
  renderPage(["/branch?id=1"]);

  await screen.findByText("סניף חיפה");

  const stubs = await screen.findAllByTestId("echart-stub");
  expect(stubs).toHaveLength(4); // vibration, live current, UPS impedance, phase balance
  expect(screen.getByText("מגמה חורגת")).toBeInTheDocument();
  // No warp_factor on any series in this fixture => no warp badge anywhere.
  expect(screen.queryByText(/מואץ/)).not.toBeInTheDocument();
  // No live points stubbed => useLiveTelemetry never opens a socket => stays disconnected.
  expect(screen.getByText("מנותק — נתון אחרון")).toBeInTheDocument();
});

// Plan 7 Task 3: vibration/UPS-impedance charts show a warp badge when the charts payload
// marks a series' equipment as under an active (accelerated) demo scenario.
test("shows a warp badge on the vibration chart when a series carries a non-null warp_factor", async () => {
  const chartsData = makeCharts({
    vibration: [
      {
        equipment_label: "מדחס 1",
        warp_factor: 2016,
        points: [{ bucket: "2026-07-01T00:00:00Z", value: 3.1 }],
      },
      {
        equipment_label: "מדחס 2",
        warp_factor: null,
        points: [{ bucket: "2026-07-01T00:00:00Z", value: 2.5 }],
      },
    ],
  });
  mockApi({ summaries: { 1: makeSummary() }, charts: { 1: chartsData } });
  renderPage(["/branch?id=1"]);

  await screen.findByText("סניף חיפה");
  await screen.findAllByTestId("echart-stub");

  // One badge per chart even though only one of the two series is tagged.
  expect(screen.getAllByText("מואץ ×2016 (הדגמה)")).toHaveLength(1);
});

test("shows a warp badge on the UPS impedance chart when a series carries a non-null warp_factor", async () => {
  const chartsData = makeCharts({
    ups_impedance: [
      {
        equipment_label: "UPS-1",
        baseline: 8.0,
        replace_line: 9.2,
        warn: false,
        warp_factor: 500,
        points: [{ month: "2026-06", value: 8.4 }],
      },
    ],
  });
  mockApi({ summaries: { 1: makeSummary() }, charts: { 1: chartsData } });
  renderPage(["/branch?id=1"]);

  await screen.findByText("סניף חיפה");
  await screen.findAllByTestId("echart-stub");

  expect(screen.getByText("מואץ ×500 (הדגמה)")).toBeInTheDocument();
});

test("no warp badge on either chart when every series' warp_factor is null", async () => {
  const chartsData = makeCharts({
    vibration: [
      {
        equipment_label: "מדחס 1",
        warp_factor: null,
        points: [{ bucket: "2026-07-01T00:00:00Z", value: 3.1 }],
      },
    ],
    ups_impedance: [
      {
        equipment_label: "UPS-1",
        baseline: 8.0,
        replace_line: 9.2,
        warn: false,
        warp_factor: null,
        points: [{ month: "2026-06", value: 8.4 }],
      },
    ],
  });
  mockApi({ summaries: { 1: makeSummary() }, charts: { 1: chartsData } });
  renderPage(["/branch?id=1"]);

  await screen.findByText("סניף חיפה");
  await screen.findAllByTestId("echart-stub");

  expect(screen.queryByText(/מואץ/)).not.toBeInTheDocument();
});

test("phase balance chart shows 'אין נתונים' when phase_balance is null", async () => {
  mockApi({
    summaries: { 1: makeSummary() },
    charts: { 1: makeCharts({ phase_balance: null }) },
  });
  renderPage(["/branch?id=1"]);

  await screen.findByText("סניף חיפה");
  expect(await screen.findByText("אין נתונים")).toBeInTheDocument();
});

/**
 * Flushes the microtask queue (not timers — vitest's fake timers only fake
 * setTimeout/setInterval, not native Promise scheduling, so this works the same with fake or
 * real timers active). Used instead of `findByText` in the fake-timer tests below: testing
 * library's `findBy*`/`waitFor` poll via real `setTimeout` internally, which never fires once
 * `vi.useFakeTimers()` is active unless explicitly advanced — mirrors overview.test.tsx's own
 * `flush()` helper for the same reason.
 */
async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

// P4 mandate (Plan 5 Global Constraints): branch-page summary+charts refetch on a 60s
// background interval, keeping last-good data on a failed refresh. Mirrors
// overview.test.tsx's "polls every 60s" / "a failed refetch keeps stale data" pair.
test("background-syncs summary+charts every 60s and stamps 'עודכן לאחרונה'", async () => {
  vi.useFakeTimers();
  mockApi({ summaries: { 1: makeSummary() } });
  renderPage(["/branch?id=1"]);
  await flush();

  expect(screen.getByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.getByText(/עודכן לאחרונה/)).toBeInTheDocument();

  const summaryCallsBefore = apiFetchMock.mock.calls.filter(
    (c) => c[0] === "/api/branches/1/summary",
  ).length;

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });

  const summaryCallsAfter = apiFetchMock.mock.calls.filter(
    (c) => c[0] === "/api/branches/1/summary",
  ).length;
  expect(summaryCallsAfter).toBeGreaterThan(summaryCallsBefore);
});

test("a failed background refresh keeps the last-good summary on screen and flags 'שגיאת רענון'", async () => {
  vi.useFakeTimers();
  let summaryCallCount = 0;
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches") return Promise.resolve(makeBranches());
    if (path === "/api/branches/1/summary") {
      summaryCallCount += 1;
      // First two calls (initial-load effect + the background-sync Promise.all) succeed;
      // the background sync's *next* tick fails.
      if (summaryCallCount <= 2) return Promise.resolve(makeSummary());
      return Promise.reject(new Error("network error"));
    }
    if (/^\/api\/branches\/\d+\/charts$/.test(path)) return Promise.resolve(makeCharts());
    if (/^\/api\/branches\/\d+\/points$/.test(path)) return Promise.resolve([]);
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
  renderPage(["/branch?id=1"]);
  await flush();

  expect(screen.getByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.queryByText("שגיאת רענון")).not.toBeInTheDocument();

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  // First background tick still succeeds (2nd summary call) — no error yet.
  expect(screen.queryByText("שגיאת רענון")).not.toBeInTheDocument();

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  // Second background tick fails — stale data stays, error note appears.
  expect(screen.getByText("סניף חיפה")).toBeInTheDocument();
  expect(screen.getByText("שגיאת רענון")).toBeInTheDocument();
});
