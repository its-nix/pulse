import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { EvidenceRef, FeedItemOut, SituationOut } from "../api/types";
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

// EvidenceDrawer owns its own fetch (`GET /api/branches/{id}/charts`) + chart mounting — that's
// EvidenceDrawer.test.tsx's job (Task 11). Here we only need to know SituationView passes the
// right `evidence`/`onClose` through, so it's stubbed to a plain marker (same convention as
// ScopeRail.test.tsx stubbing WorkPlanModule).
vi.mock("./EvidenceDrawer", () => ({
  default: ({ evidence, onClose }: { evidence: EvidenceRef | null; onClose: () => void }) =>
    evidence ? (
      <div data-testid="evidence-drawer-stub">
        {evidence.branch_id}:{evidence.system}
        <button type="button" onClick={onClose}>
          סגור־stub
        </button>
      </div>
    ) : null,
}));

// ScopeRail mounts the real WorkPlanModule at branch scope, which owns its own fetch — stub it
// (same convention as ScopeRail.test.tsx) so we can assert the `branchId` SituationView derives
// from `scope.id` without a real branch-page fetch in play. Also doubles as the regression probe
// for the `scope.id` parse bug: `scope.id` is the FULL raw scope string (e.g. "branch:5"), not a
// bare numeric id (see `_resolved_scope_id` in `backend/app/api/situation.py`).
vi.mock("../branch/workplan/WorkPlanModule", () => ({
  default: ({ branchId }: { branchId: number }) => <div data-testid="workplan-stub">branchId:{branchId}</div>,
}));

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function makeFeedItem(overrides: Partial<FeedItemOut> = {}): FeedItemOut {
  return {
    id: "alert:1",
    kind: "alert",
    severity: "critical",
    title: "כשל מיסב צפוי",
    context: "מיזוג אוויר · מדחס 2",
    narration: null,
    recommended_action: null,
    eta_label: null,
    confidence: null,
    value_ils: null,
    score: null,
    band: null,
    target_scope: null,
    evidence: null,
    primary_action: null,
    lens: null,
    ...overrides,
  };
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
      kpis: [{ label: "התראות קריטיות", value: "2", tone: "red", detail: null }],
    },
    feed: [makeFeedItem()],
    rail: {
      children_title: "פירוק לפי אזור",
      children: [{ label: "צפון", score: 94, band: "orange", target_scope: "region:צפון", count: 50 }],
      work: { open: 3, in_progress: 1, done: 5, mode: "aggregate" },
    },
    snapshot: null,
    branches: [],
    ...overrides,
  };
}

function makeSnapshot(): SituationOut["snapshot"] {
  return {
    band_distribution: { green: 30, orange: 8, red: 4 },
    breakdown_title: "פירוק לפי אזור",
    breakdown: [{ label: "צפון", score: 94, band: "orange", count: 12 }],
    recent_activity: [
      { title: "עומס יתר במדחס", branch_name: "סניף חיפה", when_label: "לפני 2 שעות", kind: "קריטי" },
    ],
    coverage: { branches: 42, monitoring_points: 1380, gateways_online: 41 },
  };
}

function mockApi({
  situation = makeSituation(),
  serviceCall = "ok",
}: {
  situation?: SituationOut | "404" | "error";
  serviceCall?: "ok" | "error";
} = {}) {
  apiFetchMock.mockImplementation((path: string) => {
    if (/^\/api\/situation\?scope=/.test(path)) {
      if (situation === "404") return Promise.reject(new ApiError(404, "not_found"));
      if (situation === "error") return Promise.reject(new Error("network error"));
      return Promise.resolve(situation);
    }
    if (/^\/api\/alerts\/\d+\/service-call$/.test(path)) {
      if (serviceCall === "error") return Promise.reject(new ApiError(409, "already_handled"));
      return Promise.resolve({ id: 1 });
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

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=national");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/situation?scope=national");
});

test("executive with no ?scope= also lands on national", async () => {
  authMock.user = { username: "dana", display_name: "דנה", role: "executive", region: null };
  mockApi();
  renderPage(["/situation"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=national");
});

test("regional_manager with no ?scope= lands on region:<theirs>", async () => {
  authMock.user = { username: "roni", display_name: "רוני", role: "regional_manager", region: "צפון" };
  mockApi({
    situation: makeSituation({
      scope: { level: "region", id: "region:צפון" },
      breadcrumb: [
        { label: "תמונת מצב ארצית", scope: "national" },
        { label: "צפון", scope: "region:צפון" },
      ],
    }),
  });
  renderPage(["/situation"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByTestId("location").textContent).toBe(`/situation?scope=${encodeURIComponent("region:צפון")}`);
  expect(apiFetchMock).toHaveBeenCalledWith(`/api/situation?scope=${encodeURIComponent("region:צפון")}`);
});

test("technician with no ?scope= lands on mywork", async () => {
  authMock.user = { username: "gil", display_name: "גיל", role: "technician", region: null };
  mockApi({ situation: makeSituation({ scope: { level: "mywork", id: "mywork" } }) });
  renderPage(["/situation"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByTestId("location").textContent).toBe("/situation?scope=mywork");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/situation?scope=mywork");
});

test("a given ?scope=branch:5 fetches that scope directly, no redirect", async () => {
  mockApi({ situation: makeSituation({ scope: { level: "branch", id: "branch:5" } }) });
  renderPage(["/situation?scope=branch%3A5"]);

  await screen.findByText("הצי הארצי תקין.");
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
  mockApi({ situation: "error" });
  renderPage(["/situation?scope=national"]);

  await flush();
  expect(screen.getByText("שגיאה בטעינת הנתונים")).toBeInTheDocument();
  expect(screen.queryByText("הצי הארצי")).not.toBeInTheDocument();
});

test("renders the real breadcrumb, verdict banner, feed and rail from fetched data", async () => {
  mockApi();
  renderPage(["/situation?scope=national"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByText("תמונת מצב ארצית")).toBeInTheDocument(); // Breadcrumb
  expect(screen.getByText("הצי הארצי")).toBeInTheDocument(); // VerdictBanner title
  expect(screen.getByText("2")).toBeInTheDocument(); // VerdictBanner kpi value
  expect(screen.getByText("מה דורש ממני טיפול (1)")).toBeInTheDocument(); // IssueFeed header
  expect(screen.getByText("כשל מיסב צפוי")).toBeInTheDocument(); // feed item title
  expect(screen.getByText("פירוק לפי אזור")).toBeInTheDocument(); // ScopeRail children_title
  expect(screen.getByText("צפון")).toBeInTheDocument(); // ScopeRail child tile
});

test("national fixture with a snapshot renders the FleetSnapshot section", async () => {
  mockApi({ situation: makeSituation({ snapshot: makeSnapshot() }) });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.getByText("תמונת מצב")).toBeInTheDocument(); // FleetSnapshot heading
  expect(screen.getByText("פעילות אחרונה")).toBeInTheDocument(); // activity section
  expect(screen.getByText("עומס יתר במדחס")).toBeInTheDocument(); // activity item
  expect(screen.getByText("1380")).toBeInTheDocument(); // coverage monitoring points
});

test("branch fixture with snapshot null does NOT render the FleetSnapshot section", async () => {
  mockApi({
    situation: makeSituation({
      scope: { level: "branch", id: "branch:5" },
      snapshot: null,
      rail: {
        children_title: "פירוק לפי מערכת",
        children: [],
        work: { open: 0, in_progress: 0, done: 0, mode: "branch" },
      },
    }),
  });
  renderPage(["/situation?scope=branch%3A5"]);

  await screen.findByText("הצי הארצי תקין.");
  expect(screen.queryByText("תמונת מצב")).not.toBeInTheDocument();
});

test("a scope feed item's drill link navigates via goToScope, updating ?scope= and refetching", async () => {
  mockApi({
    situation: makeSituation({
      feed: [
        makeFeedItem({
          id: "branch:9",
          kind: "scope",
          title: "סניף חיפה",
          context: "מיזוג אוויר · צפון",
          score: 61,
          band: "red",
          target_scope: "branch:9",
        }),
      ],
    }),
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("סניף חיפה");
  fireEvent.click(screen.getByText("היכנס לסניף ↗"));

  expect(screen.getByTestId("location").textContent).toBe(`/situation?scope=${encodeURIComponent("branch:9")}`);
  await flush();
  expect(apiFetchMock).toHaveBeenCalledWith(`/api/situation?scope=${encodeURIComponent("branch:9")}`);
});

test("breadcrumb's earlier (non-current) crumb navigates via goToScope", async () => {
  mockApi({
    situation: makeSituation({
      scope: { level: "branch", id: "branch:9" },
      breadcrumb: [
        { label: "תמונת מצב ארצית", scope: "national" },
        { label: "צפון", scope: "region:צפון" },
        { label: "סניף חיפה", scope: "branch:9" },
      ],
    }),
  });
  renderPage(["/situation?scope=branch%3A9"]);

  await screen.findByText("סניף חיפה");
  // The default fixture's ScopeRail also renders a "צפון" region tile (a button with a longer
  // accessible name including its score/count) — scope by exact accessible name to hit only the
  // breadcrumb's link.
  fireEvent.click(screen.getByRole("button", { name: "צפון" }));

  expect(screen.getByTestId("location").textContent).toBe(`/situation?scope=${encodeURIComponent("region:צפון")}`);
});

test("a feed item's primary_action (service_call) dispatches POST /api/alerts/{id}/service-call, then refreshes", async () => {
  mockApi({
    situation: makeSituation({
      feed: [
        makeFeedItem({
          primary_action: { kind: "service_call", label: "פתח קריאת שירות", alert_id: 42, branch_id: 9 },
        }),
      ],
    }),
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("פתח קריאת שירות");
  const initialCalls = apiFetchMock.mock.calls.length;
  fireEvent.click(screen.getByText("פתח קריאת שירות"));
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts/42/service-call", { method: "POST" });
  // Refetches the situation afterwards (optimistic refresh), i.e. more calls than just the POST.
  expect(apiFetchMock.mock.calls.length).toBeGreaterThan(initialCalls + 1);
});

test("a feed item's primary_action (service_call) surfaces the ApiError detail on failure", async () => {
  mockApi({
    situation: makeSituation({
      feed: [
        makeFeedItem({
          primary_action: { kind: "service_call", label: "פתח קריאת שירות", alert_id: 42, branch_id: 9 },
        }),
      ],
    }),
    serviceCall: "error",
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("פתח קריאת שירות");
  fireEvent.click(screen.getByText("פתח קריאת שירות"));

  expect(await screen.findByText("already_handled")).toBeInTheDocument();
});

test("a feed item's evidence link opens the EvidenceDrawer with the item's EvidenceRef", async () => {
  mockApi({
    situation: makeSituation({
      feed: [makeFeedItem({ evidence: { branch_id: 9, system: "hvac" } })],
    }),
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("הצג נתונים ↗");
  expect(screen.queryByTestId("evidence-drawer-stub")).not.toBeInTheDocument();

  fireEvent.click(screen.getByText("הצג נתונים ↗"));
  expect(screen.getByTestId("evidence-drawer-stub")).toHaveTextContent("9:hvac");

  fireEvent.click(screen.getByText("סגור־stub"));
  expect(screen.queryByTestId("evidence-drawer-stub")).not.toBeInTheDocument();
});

test("a pattern item's הצג פירוט link navigates to /insights when lens is \"insights\"", async () => {
  mockApi({
    situation: makeSituation({
      feed: [
        makeFeedItem({
          id: "insight:3",
          kind: "pattern",
          severity: "info",
          title: "רכש מרוכז למסננים",
          context: "רכישה מרוכזת · רכש",
          value_ils: 18000,
          primary_action: { kind: "convert_insight", label: "המר לתוכנית עבודה", insight_id: 3 },
          lens: "insights",
        }),
      ],
    }),
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("רכש מרוכז למסננים");
  fireEvent.click(screen.getByText("הצג פירוט ↗"));

  expect(screen.getByTestId("location").textContent).toBe("/insights");
});

test("an energy-lens pattern item's הצג פירוט link navigates to /energy, not /insights", async () => {
  mockApi({
    situation: makeSituation({
      feed: [
        makeFeedItem({
          id: "insight:9",
          kind: "pattern",
          severity: "info",
          title: "חיסכון באנרגיה",
          context: "המלצת ייעול אנרגטי · אנרגיה",
          value_ils: 30000,
          primary_action: { kind: "convert_insight", label: "המר לתוכנית עבודה", insight_id: 9 },
          lens: "energy",
        }),
      ],
    }),
  });
  renderPage(["/situation?scope=national"]);

  await screen.findByText("חיסכון באנרגיה");
  fireEvent.click(screen.getByText("הצג פירוט ↗"));

  expect(screen.getByTestId("location").textContent).toBe("/energy");
});

test("branch scope: scope.id (\"branch:5\", not a bare numeric id) resolves to a real branchId, not NaN", async () => {
  mockApi({
    situation: makeSituation({
      scope: { level: "branch", id: "branch:5" },
      breadcrumb: [
        { label: "תמונת מצב ארצית", scope: "national" },
        { label: "סניף חיפה", scope: "branch:5" },
      ],
      rail: {
        children_title: "פירוק לפי מערכת",
        children: [],
        work: { open: 0, in_progress: 0, done: 0, mode: "branch" },
      },
    }),
  });
  renderPage(["/situation?scope=branch%3A5"]);

  await screen.findByText("הצי הארצי תקין.");
  // Old buggy code did `Number("branch:5")` -> NaN, which WorkPlanModule would have then used to
  // fetch `/api/branches/NaN/work-plan`. This asserts the derived branchId is the real 5.
  expect(screen.getByTestId("workplan-stub")).toHaveTextContent("branchId:5");
});
