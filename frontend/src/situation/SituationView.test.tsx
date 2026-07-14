import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { SituationOut } from "../api/types";
import SituationView from "./SituationView";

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

const authMock = vi.hoisted(() => ({
  user: {
    username: "arik",
    display_name: "אריק",
    role: "national_manager",
    region: null as string | null,
  },
}));
vi.mock("../auth/AuthContext", () => ({
  useAuth: () => authMock,
}));

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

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
      kpis: [{ label: "התראות קריטיות", value: "2", tone: "red" }],
    },
    feed: [
      {
        id: "alert:1",
        kind: "alert",
        severity: "critical",
        title: "כשל מיסב צפוי",
        context: "מיזוג אוויר · מדחס 2",
        narration: null,
        recommended_action: null,
        eta_label: null,
        value_ils: null,
        score: null,
        band: null,
        target_scope: null,
        evidence: null,
        primary_action: null,
      },
    ],
    rail: {
      children_title: "סניפים",
      children: [],
      work: { open: 3, in_progress: 1, done: 5, mode: "fleet" },
    },
    ...overrides,
  };
}

function mockApi(situation: SituationOut | "404" | "error" = makeSituation()) {
  apiFetchMock.mockImplementation((path: string) => {
    if (/^\/api\/situation\?scope=/.test(path)) {
      if (situation === "404") return Promise.reject(new ApiError(404, "not_found"));
      if (situation === "error") return Promise.reject(new Error("network error"));
      return Promise.resolve(situation);
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

function renderPage(initialEntries: string[]) {
  function LocationProbe() {
    const location = useLocation();
    return <div data-testid="location">{location.pathname + location.search}</div>;
  }
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <LocationProbe />
      <Routes>
        <Route path="/situation" element={<SituationView />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.useRealTimers();
});

test("national_manager with no ?scope= lands on ?scope=national and fetches it", async () => {
  mockApi();
  renderPage(["/situation"]);

  expect(await screen.findByTestId("verdict-stub")).toBeInTheDocument();
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=national");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/situation?scope=national");
});

test("executive with no ?scope= also lands on national", async () => {
  authMock.user = { username: "dana", display_name: "דנה", role: "executive", region: null };
  mockApi();
  renderPage(["/situation"]);

  await screen.findByTestId("verdict-stub");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=national");
});

test("regional_manager with no ?scope= lands on region:<theirs>", async () => {
  authMock.user = { username: "roni", display_name: "רוני", role: "regional_manager", region: "צפון" };
  mockApi(makeSituation({ scope: { level: "region", id: "צפון" } }));
  renderPage(["/situation"]);

  await screen.findByTestId("verdict-stub");
  expect(screen.getByTestId("location").textContent).toBe(
    `/situation?scope=${encodeURIComponent("region:צפון")}`,
  );
  expect(apiFetchMock).toHaveBeenCalledWith(`/api/situation?scope=${encodeURIComponent("region:צפון")}`);
});

test("technician with no ?scope= lands on mywork", async () => {
  authMock.user = { username: "gil", display_name: "גיל", role: "technician", region: null };
  mockApi(makeSituation({ scope: { level: "mywork", id: "mywork" } }));
  renderPage(["/situation"]);

  await screen.findByTestId("verdict-stub");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=mywork");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/situation?scope=mywork");
});

test("a given ?scope=branch:5 fetches that scope directly, no redirect", async () => {
  mockApi(makeSituation({ scope: { level: "branch", id: "5" } }));
  renderPage(["/situation?scope=branch%3A5"]);

  await screen.findByTestId("verdict-stub");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=branch%3A5");
  expect(apiFetchMock).toHaveBeenCalledWith(`/api/situation?scope=${encodeURIComponent("branch:5")}`);
});

test("loading state renders a status role with טוען", async () => {
  apiFetchMock.mockImplementation(() => new Promise(() => {})); // never resolves
  renderPage(["/situation?scope=national"]);

  await flush();
  expect(screen.getByRole("status").textContent).toBe("טוען…");
});

test("error with no data renders the dashed-border Hebrew error card", async () => {
  mockApi("error");
  renderPage(["/situation?scope=national"]);

  await flush();
  expect(screen.getByText("שגיאה בטעינת הנתונים")).toBeInTheDocument();
  expect(screen.queryByTestId("verdict-stub")).not.toBeInTheDocument();
});

test("renders the verdict/feed/rail stubs from fetched data", async () => {
  mockApi();
  renderPage(["/situation?scope=national"]);

  expect(await screen.findByTestId("verdict-stub")).toHaveTextContent("הצי הארצי — הצי הארצי תקין.");
  expect(screen.getByTestId("feed-count")).toHaveTextContent("1");
  expect(screen.getByTestId("rail-title")).toHaveTextContent("סניפים");
  expect(screen.getByText("תמונת מצב ארצית")).toBeInTheDocument();
});
