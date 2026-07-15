import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type {
  BranchListItem,
  EnergyComparisonRow,
  EnergyOverview,
  EnergyProfile,
} from "../api/types";
import EnergyPage from "./EnergyPage";

// Plan 10 Task 12: EnergyPage now renders a `<Link to="/situation">` back-link, which requires
// a Router context — wrap in MemoryRouter (same convention as insights.test.tsx).
function renderPage() {
  return render(
    <MemoryRouter>
      <EnergyPage />
    </MemoryRouter>,
  );
}

// jsdom has no canvas support (see branch.test.tsx's identical rationale) — the pure option
// builders are exercised for real in energyOptions.test.ts; here only the wrapping page (data
// flow, KPI formatting, selector, stale-guard) is under test, so the shared EChart wrapper is
// stubbed to a plain div carrying its option as a data attribute.
vi.mock("../branch/charts/EChart", () => ({
  default: ({ option }: { option: unknown }) => (
    <div data-testid="echart-stub" data-option={JSON.stringify(option)} />
  ),
}));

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

function branch(id: number, name: string): BranchListItem {
  return { id, name, region: "צפון", size: "medium", gateway_online: true, points: 30 };
}

function makeOverview(overrides: Partial<EnergyOverview> = {}): EnergyOverview {
  return {
    today_kwh: 1234.5,
    vs_yesterday_pct: -3.2,
    ytd_savings_ils: 48000,
    pct_vs_baseline: 6.7,
    waste_branch_count: 2,
    waste_branches: [
      { branch_id: 7, branch_name: "סניף רעננה", region: "מרכז", excess_kwh: 42.5 },
      { branch_id: 9, branch_name: "סניף אשדוד", region: "שפלה ודרום", excess_kwh: 18.0 },
    ],
    correction_potential_ils_year: 15800,
    ...overrides,
  };
}

function makeComparison(): EnergyComparisonRow[] {
  return [
    { branch_id: 1, branch_name: "סניף חיפה", region: "צפון", size: "medium", kwh_per_point: 4.1, is_outlier: true },
  ];
}

function makeProfile(overrides: Partial<EnergyProfile> = {}): EnergyProfile {
  return {
    day: "2026-07-10",
    profile: Array.from({ length: 24 }, (_, h) => ({ hour: h, kw: 30 + h })),
    baseline: Array.from({ length: 24 }, (_, h) => ({ hour: h, kw: 28 + h })),
    off_hours_excess_kw: 0,
    explanation: null,
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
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

test("renders KPI tiles from the overview response", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.getByText("1,235 kWh")).toBeInTheDocument();
  expect(screen.getByText("₪48,000")).toBeInTheDocument();
  expect(screen.getByText("₪15,800/שנה")).toBeInTheDocument();
});

test("savings is shown as a prominent hero with the 'נחסך עד כה' label", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  // The saved figure is the headline: its own label + the big ₪ number.
  expect(screen.getByText("נחסך עד כה")).toBeInTheDocument();
  const hero = screen.getByText("₪48,000");
  expect(hero).toBeInTheDocument();
  expect(hero.className).toMatch(/text-4xl|text-5xl/);
});

test("consumption-by-branch list replaces the bar chart: avg-per-point KPI + top consumers", async () => {
  const branches = [branch(1, "סניף חיפה")];
  const comparison: EnergyComparisonRow[] = [
    { branch_id: 1, branch_name: "סניף גבוה", region: "צפון", size: "large", kwh_per_point: 8, is_outlier: true },
    { branch_id: 2, branch_name: "סניף אמצע", region: "מרכז", size: "medium", kwh_per_point: 4, is_outlier: false },
    { branch_id: 3, branch_name: "סניף נמוך", region: "מרכז", size: "small", kwh_per_point: 0, is_outlier: false },
  ];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(comparison);
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  // Top consumer listed by name, outlier flagged, and the fleet average kWh/point shown.
  expect(screen.getByText("סניף גבוה")).toBeInTheDocument();
  expect(screen.getByText("חריג")).toBeInTheDocument();
  expect(screen.getByText(/4 kWh\/נקודה/)).toBeInTheDocument(); // (8+4+0)/3 = 4
  // The old comparison bar chart is gone.
  expect(screen.queryByText("השוואת סניפים — צריכה מנורמלת")).not.toBeInTheDocument();
});

test("waste-branch drill-down list renders each flagged branch (name + region) from the overview", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.getByText("סניפים בזבזניים")).toBeInTheDocument();
  expect(screen.getByText("סניף רעננה")).toBeInTheDocument();
  expect(screen.getByText("סניף אשדוד")).toBeInTheDocument();
});

test("waste-branch list is hidden when no branches are flagged", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview")
      return Promise.resolve(makeOverview({ waste_branch_count: 0, waste_branches: [] }));
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.queryByText("סניפים בזבזניים")).not.toBeInTheDocument();
});

test("explanation text is shown only when non-null (off-hours excess > 0)", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) {
      return Promise.resolve(
        makeProfile({ off_hours_excess_kw: 12.4, explanation: "צריכה עודפת של 12.4 kWh מחוץ לשעות הפעילות" }),
      );
    }
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.getByText("צריכה עודפת של 12.4 kWh מחוץ לשעות הפעילות")).toBeInTheDocument();
});

test("no explanation text when off_hours_excess_kw is 0 (explanation null)", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.getAllByTestId("echart-stub").length).toBeGreaterThan(0);
  expect(screen.queryByText(/צריכה עודפת/)).not.toBeInTheDocument();
});

test("branch selector change refetches and a stale slow response from the previous branch never overwrites the newer one", async () => {
  const branches = [branch(1, "סניף א"), branch(2, "סניף ב"), branch(3, "סניף ג")];
  const profile1 = makeProfile({ profile: [{ hour: 0, kw: 11 }] });
  const profile2 = deferred<EnergyProfile>();
  const profile3 = makeProfile({ profile: [{ hour: 0, kw: 33 }] });

  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(profile1);
    if (url.startsWith("/api/branches/2/energy")) return profile2.promise;
    if (url.startsWith("/api/branches/3/energy")) return Promise.resolve(profile3);
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  // Default branch (1) loaded.
  expect(screen.getAllByTestId("echart-stub")[0].dataset.option).toContain('[0,11]');

  // Switch to branch 2 — its profile fetch is deliberately slow (not yet resolved).
  const select = screen.getByLabelText("בחר סניף") as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(select, { target: { value: "2" } });
  });
  await flush();

  // Quickly switch to branch 3 — its profile fetch resolves immediately, landing AFTER
  // branch 2's request was issued but BEFORE branch 2's deferred promise resolves.
  await act(async () => {
    fireEvent.change(select, { target: { value: "3" } });
  });
  await flush();

  expect(screen.getAllByTestId("echart-stub")[0].dataset.option).toContain('[0,33]');

  // Now let branch 2's stale, slow response land — it must NOT overwrite branch 3's data.
  await act(async () => {
    profile2.resolve(makeProfile({ profile: [{ hour: 0, kw: 22 }] }));
  });
  await flush();

  expect(screen.getAllByTestId("echart-stub")[0].dataset.option).toContain('[0,33]');
  expect(screen.getAllByTestId("echart-stub")[0].dataset.option).not.toContain('[0,22]');
});

test("empty/zero data renders zeros without crashing", async () => {
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview")
      return Promise.resolve(
        makeOverview({
          today_kwh: 0,
          vs_yesterday_pct: 0,
          ytd_savings_ils: 0,
          pct_vs_baseline: 0,
          waste_branch_count: 0,
          waste_branches: [],
          correction_potential_ils_year: 0,
        }),
      );
    if (url === "/api/energy/comparison") return Promise.resolve([]);
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile({ profile: [] }));
    throw new Error(`unexpected url: ${url}`);
  });

  renderPage();
  await flush();

  expect(screen.getByText("0 kWh")).toBeInTheDocument();
  expect(screen.getByText("₪0")).toBeInTheDocument();
  expect(screen.getByText("אין נתוני צריכה להצגה")).toBeInTheDocument();
});

test("polls every 60s and stops after unmount", async () => {
  vi.useFakeTimers();
  const branches = [branch(1, "סניף חיפה")];
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/branches") return Promise.resolve(branches);
    if (url === "/api/energy/overview") return Promise.resolve(makeOverview());
    if (url === "/api/energy/comparison") return Promise.resolve(makeComparison());
    if (url.startsWith("/api/branches/1/energy")) return Promise.resolve(makeProfile());
    throw new Error(`unexpected url: ${url}`);
  });

  const { unmount } = renderPage();
  await flush();

  // 1 x /api/branches + 1 x load() batch (overview+comparison+profile) = 4 calls initially.
  const callsAfterFirstLoad = apiFetchMock.mock.calls.length;
  expect(callsAfterFirstLoad).toBeGreaterThan(0);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(apiFetchMock.mock.calls.length).toBeGreaterThan(callsAfterFirstLoad);

  const callsAfterSecondLoad = apiFetchMock.mock.calls.length;
  unmount();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(apiFetchMock.mock.calls.length).toBe(callsAfterSecondLoad);
});
