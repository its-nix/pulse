import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Overview } from "../api/types";
import OverviewPage from "./OverviewPage";

// Rendering OverviewPage directly (not the full App) with apiFetch mocked at the module
// boundary, rather than mocking global fetch + wrapping in AuthProvider: OverviewPage doesn't
// consume AuthContext itself (only the app shell around it does), so pulling AuthProvider in
// would mean stubbing a second endpoint (/api/me) for no assertion value. A MemoryRouter is
// still required because RegionMap/PriorityBranches call useNavigate(). 401-triggers-login is
// AuthContext/App's responsibility (already covered by LoginPage.test.tsx and App.test.tsx);
// here we verify OverviewPage's own contract: a failed refetch keeps stale data on screen with
// a "שגיאת רענון" note, per the task brief's more specific requirement.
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

function makeOverview(overrides: Partial<Overview> = {}): Overview {
  return {
    kpis: {
      national_score: 91.4,
      national_band: "green",
      open_critical: 0,
      open_warning: 0,
      gateways_online: 198,
      gateways_total: 200,
      realized_savings_ils: 12345,
    },
    regions: [
      {
        region: "צפון",
        branches: [
          { id: 1, name: "סניף חיפה", size: "medium", score: 95, band: "green", gateway_online: true },
          { id: 2, name: "סניף עכו", size: "small", score: 60, band: "red", gateway_online: true },
        ],
      },
      {
        region: "מרכז",
        branches: [
          { id: 3, name: "סניף תל אביב", size: "large", score: 80, band: "orange", gateway_online: false },
        ],
      },
    ],
    priority_branches: [
      { id: 2, name: "סניף עכו", region: "צפון", size: "small", score: 60, band: "red" },
      { id: 3, name: "סניף תל אביב", region: "מרכז", size: "large", score: 80, band: "orange" },
      { id: 1, name: "סניף חיפה", region: "צפון", size: "medium", score: 95, band: "green" },
      { id: 4, name: "סניף ירושלים", region: "ירושלים", size: "medium", score: 99, band: "green" },
    ],
    recent_alerts: [],
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <OverviewPage />
    </MemoryRouter>,
  );
}

/** Flush the microtask queue so a resolved/rejected apiFetch promise's .then/.catch runs. */
async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

beforeEach(() => {
  apiFetchMock.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

test("renders KPI tiles including he-IL formatted savings and online/total", async () => {
  apiFetchMock.mockResolvedValue(makeOverview());
  renderPage();
  await screen.findByTestId("branch-chip-1");

  expect(screen.getByText("91.4")).toBeInTheDocument();
  expect(screen.getByText("198/200")).toBeInTheDocument();
  expect(screen.getByText("₪12,345")).toBeInTheDocument();
});

test("regions render in API order with correct chip counts", async () => {
  apiFetchMock.mockResolvedValue(makeOverview());
  renderPage();
  await screen.findByTestId("branch-chip-1");

  const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
  expect(headings.slice(0, 2)).toEqual(["צפון", "מרכז"]);

  const northSection = screen.getByTestId("region-צפון");
  expect(within(northSection).getAllByRole("button")).toHaveLength(2);
  const centerSection = screen.getByTestId("region-מרכז");
  expect(within(centerSection).getAllByRole("button")).toHaveLength(1);
});

test("red-band chip gets the halo class, green-band chip does not", async () => {
  apiFetchMock.mockResolvedValue(makeOverview());
  renderPage();
  await screen.findByTestId("branch-chip-1");

  const redChip = screen.getByTestId("branch-chip-2");
  expect(redChip.className).toMatch(/ring-red-400/);
  const greenChip = screen.getByTestId("branch-chip-1");
  expect(greenChip.className).not.toMatch(/ring-red-400/);
});

test("priority branches preserve the API-given order", async () => {
  apiFetchMock.mockResolvedValue(makeOverview());
  renderPage();
  await screen.findByText("סניפים בעדיפות טיפול");

  const cards = screen.getAllByTestId(/^priority-card-/);
  expect(cards.map((c) => c.getAttribute("data-testid"))).toEqual([
    "priority-card-2",
    "priority-card-3",
    "priority-card-1",
    "priority-card-4",
  ]);
});

test("empty recent_alerts shows the Hebrew empty state", async () => {
  apiFetchMock.mockResolvedValue(makeOverview({ recent_alerts: [] }));
  renderPage();
  expect(await screen.findByText("אין התראות פתוחות")).toBeInTheDocument();
});

test("polls every 60s and stops after unmount", async () => {
  vi.useFakeTimers();
  apiFetchMock.mockResolvedValue(makeOverview());
  const { unmount } = renderPage();

  await flush();
  expect(apiFetchMock).toHaveBeenCalledTimes(1);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(apiFetchMock).toHaveBeenCalledTimes(2);

  unmount();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(apiFetchMock).toHaveBeenCalledTimes(2);
});

test("a failed refetch keeps stale data and shows a subtle error note", async () => {
  vi.useFakeTimers();
  apiFetchMock.mockResolvedValueOnce(makeOverview()).mockRejectedValueOnce(new Error("network"));
  renderPage();

  await flush();
  expect(screen.getByTestId("branch-chip-1")).toBeInTheDocument();
  expect(screen.queryByText("שגיאת רענון")).not.toBeInTheDocument();

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });

  expect(screen.getByTestId("branch-chip-1")).toBeInTheDocument();
  expect(screen.getByText("שגיאת רענון")).toBeInTheDocument();
});
