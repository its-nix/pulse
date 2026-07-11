import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { BranchListItem, BranchPoint, DemoState, DemoStorylineCatalogEntry } from "../api/types";
import DemoPage from "./DemoPage";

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
  user: { username: "arik", display_name: "אריק", role: "national_manager", region: null as string | null },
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

function makeBranches(): BranchListItem[] {
  return [
    { id: 1, name: "סניף חיפה", region: "צפון", size: "medium", gateway_online: true, points: 12 },
    { id: 2, name: "סניף תל אביב", region: "מרכז", size: "large", gateway_online: true, points: 20 },
  ];
}

/** Two HVAC points on the same equipment (simulates a multi-parameter piece of equipment), one
 * ELECTRICAL point that must be filtered out for an HVAC storyline, all carrying `equipment_id`
 * (the field `BranchPointOut` doesn't send yet — see `api/types.ts`'s doc comment). */
function makePoints(): BranchPoint[] {
  return [
    { id: 101, parameter: "vibration_rms", unit: "mm/s", nominal: 2.2, equipment_label: "מדחס 1", system: "hvac", equipment_id: 501 },
    { id: 102, parameter: "hvac_runtime", unit: "frac", nominal: 0.1, equipment_label: "מדחס 1", system: "hvac", equipment_id: 501 },
    { id: 103, parameter: "vibration_rms", unit: "mm/s", nominal: 2.0, equipment_label: "מדחס 2", system: "hvac", equipment_id: 502 },
    { id: 104, parameter: "phase_load_l2", unit: "%", nominal: 55, equipment_label: "לוח ראשי", system: "electrical", equipment_id: 601 },
  ];
}

function makeState(overrides: Partial<DemoState> = {}): DemoState {
  return {
    runs: [],
    quiet_hours_active: false,
    outage_branches: [],
    digest_schedules: { daily: "07:00", weekly: "Sunday 07:00" },
    ...overrides,
  };
}

/** Default `GET /api/demo/storylines` catalog — mirrors `backend/app/demo/storylines.py`'s
 * `STORYLINES` (Plan 8 Task 6: the frontend no longer hand-keeps this list, see
 * `TriggerScenarioForm.tsx`). `bearing_wear` first, matching the old static list's ordering so
 * every pre-existing test that relies on the default-selected storyline still passes unchanged. */
function makeStorylines(): DemoStorylineCatalogEntry[] {
  return [
    { key: "bearing_wear", name_he: "שחיקת מיסב מדחס", system: "hvac", is_outage: false },
    { key: "phase_overload", name_he: "עומס יתר ואי-איזון פאזות", system: "electrical", is_outage: false },
    { key: "ups_aging", name_he: "הזדקנות סוללות UPS", system: "ups", is_outage: false },
    { key: "comms_cooling", name_he: "כשל קירור חדר תקשורת", system: "environment", is_outage: false },
    { key: "panel_overheat", name_he: "התחממות לוח חשמל", system: "electrical", is_outage: false },
    { key: "hvac_waste", name_he: "בזבוז מיזוג בשעות לא פעילות", system: "hvac", is_outage: false },
    { key: "gateway_outage", name_he: "נפילת תקשורת סניף", system: null, is_outage: true },
  ];
}

interface ApiStub {
  branches?: BranchListItem[];
  points?: Record<number, BranchPoint[]>;
  storylines?: DemoStorylineCatalogEntry[];
  /** Successive responses to `GET /api/demo/state`; the last entry repeats once exhausted. */
  stateQueue?: DemoState[];
  post?: Record<string, unknown | ((body: unknown) => unknown) | ApiError>;
}

function mockApi(stub: ApiStub) {
  let stateCallIndex = 0;
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/branches" && (!init || !init.method)) {
      return Promise.resolve(stub.branches ?? makeBranches());
    }
    if (path === "/api/demo/storylines" && (!init || !init.method)) {
      return Promise.resolve(stub.storylines ?? makeStorylines());
    }
    const pointsMatch = path.match(/^\/api\/branches\/(\d+)\/points$/);
    if (pointsMatch) {
      const branchId = Number(pointsMatch[1]);
      return Promise.resolve(stub.points?.[branchId] ?? []);
    }
    if (path === "/api/demo/state") {
      const queue = stub.stateQueue ?? [makeState()];
      const state = queue[Math.min(stateCallIndex, queue.length - 1)];
      stateCallIndex += 1;
      return Promise.resolve(state);
    }
    if (init?.method === "POST" && stub.post && path in stub.post) {
      const handler = stub.post[path];
      if (handler instanceof ApiError) return Promise.reject(handler);
      if (typeof handler === "function") {
        return Promise.resolve((handler as (body: unknown) => unknown)(init.body ? JSON.parse(init.body as string) : undefined));
      }
      return Promise.resolve(handler);
    }
    return Promise.reject(new Error(`unexpected apiFetch call: ${path} ${init?.method ?? "GET"}`));
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <DemoPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// --- role gating -----------------------------------------------------------------------------

test("a non-national role sees the compact denial view and no /api/demo call is ever made", async () => {
  authMock.user = { username: "moshe", display_name: "משה", role: "regional_manager", region: "צפון" };
  mockApi({});
  renderPage();
  await flush();

  expect(screen.getByText("אין הרשאה לצפות בעמוד זה")).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalled();
});

test("a national manager sees all five panel sections", async () => {
  mockApi({});
  renderPage();

  expect(await screen.findByRole("heading", { name: "הפעלת תרחיש" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "ריצות פעילות" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "ניתוק תקשורת סניף" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "כלי התראות" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "איפוס להדגמה" })).toBeInTheDocument();
});

test("trigger form's storyline select renders options fetched from GET /api/demo/storylines, excluding gateway_outage", async () => {
  mockApi({
    storylines: [
      { key: "bearing_wear", name_he: "שחיקת מיסב מדחס", system: "hvac", is_outage: false },
      { key: "hvac_waste", name_he: "בזבוז מיזוג בשעות לא פעילות", system: "hvac", is_outage: false },
      { key: "gateway_outage", name_he: "נפילת תקשורת סניף", system: null, is_outage: true },
    ],
  });
  renderPage();
  await screen.findByRole("heading", { name: "הפעלת תרחיש" });
  await flush();

  const storylineSelect = screen.getByLabelText("תרחיש") as HTMLSelectElement;
  const optionLabels = [...storylineSelect.options].map((o) => o.textContent);
  // gateway_outage (is_outage: true) is excluded client-side — it has its own dedicated
  // OutagePanel section, same exclusion the old hand-kept storylines.ts used to apply.
  expect(optionLabels).toEqual(["שחיקת מיסב מדחס", "בזבוז מיזוג בשעות לא פעילות"]);
  expect(storylineSelect.value).toBe("bearing_wear");
});

// --- trigger form ------------------------------------------------------------------------------

test("trigger form posts the correct body (default warp) and equipment is filtered by the storyline's system", async () => {
  mockApi({
    points: { 1: makePoints() },
    post: {
      "/api/demo/scenarios": (body: unknown) => ({
        id: 9,
        storyline: (body as { storyline: string }).storyline,
        name_he: "שחיקת מיסב מדחס",
        branch_id: 1,
        branch_name: "סניף חיפה",
        equipment_id: 501,
        equipment_label: "מדחס 1",
        warp_factor: 2016,
        status: "active",
        started_at: "2026-07-10T12:00:00Z",
        progress_pct: 0,
      }),
    },
  });
  renderPage();
  await screen.findByRole("heading", { name: "הפעלת תרחיש" });
  await flush();

  const equipmentSelect = screen.getByLabelText("ציוד") as HTMLSelectElement;
  const optionLabels = [...equipmentSelect.options].map((o) => o.textContent);
  // hvac storyline (default, bearing_wear) -> only the two hvac equipment, not the electrical panel.
  expect(optionLabels).toEqual(["בחר ציוד", "מדחס 1", "מדחס 2"]);

  await act(async () => {
    fireEvent.change(equipmentSelect, { target: { value: "מדחס 1" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הפעל תרחיש" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/demo/scenarios",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ storyline: "bearing_wear", branch_id: 1, equipment_id: 501, warp_factor: 2016 }),
    }),
  );
});

test("trigger is blocked with a Hebrew error (no POST) when the selected equipment lacks equipment_id", async () => {
  // A branch-points response that omits equipment_id (the pre-1058d8a shape, or any future
  // response that drops it) must never let the form guess an id — it blocks the POST entirely.
  const pointsMissingId: BranchPoint[] = [
    { id: 101, parameter: "vibration_rms", unit: "mm/s", nominal: 2.2, equipment_label: "מדחס 1", system: "hvac" },
  ];
  mockApi({ points: { 1: pointsMissingId } });
  renderPage();
  await screen.findByRole("heading", { name: "הפעלת תרחיש" });
  await flush();

  const equipmentSelect = screen.getByLabelText("ציוד") as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(equipmentSelect, { target: { value: "מדחס 1" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הפעל תרחיש" }));
  });
  await flush();

  expect(screen.getByText(/מזהה הציוד חסרים/)).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalledWith(
    "/api/demo/scenarios",
    expect.objectContaining({ method: "POST" }),
  );
});

test("trigger form posts a custom warp factor when 'מותאם' is selected", async () => {
  mockApi({
    points: { 1: makePoints() },
    post: { "/api/demo/scenarios": { id: 1 } },
  });
  renderPage();
  await screen.findByRole("heading", { name: "הפעלת תרחיש" });
  await flush();

  const equipmentSelect = screen.getByLabelText("ציוד") as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(equipmentSelect, { target: { value: "מדחס 1" } });
  });

  // The custom number input starts disabled (a preset is selected by default) — select the
  // "מותאם" radio (last of the four warp radios) first, which is what enables it for real users.
  const radios = screen.getAllByRole("radio");
  await act(async () => {
    fireEvent.click(radios[radios.length - 1]);
  });

  const customInput = screen.getByLabelText("מקדם האצה מותאם") as HTMLInputElement;
  await act(async () => {
    fireEvent.change(customInput, { target: { value: "750" } });
  });

  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הפעל תרחיש" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/demo/scenarios",
    expect.objectContaining({
      body: JSON.stringify({ storyline: "bearing_wear", branch_id: 1, equipment_id: 501, warp_factor: 750 }),
    }),
  );
});

test("a 409 conflict from the trigger POST is surfaced as an inline Hebrew error", async () => {
  mockApi({
    points: { 1: makePoints() },
    post: { "/api/demo/scenarios": new ApiError(409, "active_run_exists:5") },
  });
  renderPage();
  await screen.findByRole("heading", { name: "הפעלת תרחיש" });
  await flush();

  const equipmentSelect = screen.getByLabelText("ציוד") as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(equipmentSelect, { target: { value: "מדחס 1" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הפעל תרחיש" }));
  });
  await flush();

  expect(screen.getByText("כבר קיימת ריצה פעילה על ציוד/סניף זה — יש לעצור אותה קודם")).toBeInTheDocument();
});

// --- active runs list -----------------------------------------------------------------------

test("renders progress bar width + status chip and excludes gateway_outage runs (its own section)", async () => {
  mockApi({
    stateQueue: [
      makeState({
        runs: [
          {
            id: 1, storyline: "bearing_wear", name_he: "שחיקת מיסב מדחס", branch_id: 1,
            branch_name: "סניף חיפה", equipment_id: 501, equipment_label: "מדחס 1",
            warp_factor: 2016, status: "active", started_at: "2026-07-10T12:00:00Z", progress_pct: 0.5,
          },
          {
            id: 2, storyline: "gateway_outage", name_he: "נפילת תקשורת סניף", branch_id: 2,
            branch_name: "סניף תל אביב", equipment_id: null, equipment_label: null,
            warp_factor: 1, status: "active", started_at: "2026-07-10T12:00:00Z", progress_pct: null,
          },
        ],
      }),
    ],
  });
  renderPage();

  const run = await screen.findByTestId("demo-run-1");
  expect(within(run).getByText("פעיל")).toBeInTheDocument();
  const bar = within(run).getByRole("progressbar");
  expect(bar.getAttribute("aria-valuenow")).toBe("50");
  expect((bar.firstChild as HTMLElement).style.width).toBe("50%");
  expect(screen.queryByTestId("demo-run-2")).not.toBeInTheDocument();
});

test("a recovering run shows the recovering chip with no abort button", async () => {
  mockApi({
    stateQueue: [
      makeState({
        runs: [
          {
            id: 3, storyline: "ups_aging", name_he: "הזדקנות סוללות UPS", branch_id: 1,
            branch_name: "סניף חיפה", equipment_id: 700, equipment_label: "UPS 1",
            warp_factor: 2016, status: "recovering", started_at: "2026-07-10T12:00:00Z", progress_pct: 0.1,
          },
        ],
      }),
    ],
  });
  renderPage();

  const run = await screen.findByTestId("demo-run-3");
  expect(within(run).getByText("בהתאוששות")).toBeInTheDocument();
  expect(within(run).queryByRole("button", { name: "עצור" })).not.toBeInTheDocument();
});

test("clicking עצור posts the abort route and refreshes state", async () => {
  const activeRun = {
    id: 4, storyline: "panel_overheat" as const, name_he: "התחממות לוח חשמל", branch_id: 1,
    branch_name: "סניף חיפה", equipment_id: 601, equipment_label: "לוח ראשי",
    warp_factor: 2016, status: "active" as const, started_at: "2026-07-10T12:00:00Z", progress_pct: 0.2,
  };
  mockApi({
    stateQueue: [makeState({ runs: [activeRun] }), makeState({ runs: [{ ...activeRun, status: "recovering" }] })],
    post: { "/api/demo/scenarios/4/abort": { ...activeRun, status: "recovering" } },
  });
  renderPage();

  const run = await screen.findByTestId("demo-run-4");
  await act(async () => {
    fireEvent.click(within(run).getByRole("button", { name: "עצור" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith("/api/demo/scenarios/4/abort", { method: "POST" });
});

// --- outage panel ------------------------------------------------------------------------------

test("outage trigger posts branch_id and restore posts to the branch's restore route", async () => {
  mockApi({
    stateQueue: [
      makeState({ outage_branches: [] }),
      makeState({ outage_branches: [{ id: 2, name: "סניף תל אביב" }] }),
    ],
    post: {
      "/api/demo/outage": { id: 10, branch_id: 2 },
      "/api/demo/outage/2/restore": { id: 10, branch_id: 2 },
    },
  });
  renderPage();
  await screen.findByRole("heading", { name: "ניתוק תקשורת סניף" });
  await flush();

  // Both TriggerScenarioForm and OutagePanel have a "סניף" select; the outage one is second in
  // document order (trigger form section renders first).
  const select = screen.getAllByLabelText("סניף")[1] as HTMLSelectElement;
  await act(async () => {
    fireEvent.change(select, { target: { value: "2" } });
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "נתק סניף" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/demo/outage",
    expect.objectContaining({ method: "POST", body: JSON.stringify({ branch_id: 2 }) }),
  );

  const restoreButton = await screen.findByRole("button", { name: "שחזר" });
  await act(async () => {
    fireEvent.click(restoreButton);
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith("/api/demo/outage/2/restore", { method: "POST" });
});

// --- notification tools -------------------------------------------------------------------------

test("quiet-hours chip reflects both states", async () => {
  mockApi({ stateQueue: [makeState({ quiet_hours_active: true })] });
  renderPage();
  expect(await screen.findByText("שעות שקטות פעילות")).toBeInTheDocument();
});

test("quiet-hours chip shows the off-hours label when inactive", async () => {
  mockApi({ stateQueue: [makeState({ quiet_hours_active: false })] });
  renderPage();
  expect(await screen.findByText("מחוץ לשעות שקטות")).toBeInTheDocument();
});

test("release/digest buttons show the returned counts", async () => {
  mockApi({
    post: {
      "/api/demo/release-quiet-hours": { released: 7 },
      "/api/demo/digest/daily": { sent: 3 },
      "/api/demo/digest/weekly": { sent: 12 },
    },
  });
  renderPage();
  await screen.findByRole("heading", { name: "כלי התראות" });
  await flush();

  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "שחרר תור התראות" }));
  });
  await flush();
  expect(screen.getByText("שוחררו 7")).toBeInTheDocument();

  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הרץ תקציר יומי" }));
  });
  await flush();
  expect(screen.getByText("נשלחו 3")).toBeInTheDocument();

  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "הרץ תקציר שבועי" }));
  });
  await flush();
  expect(screen.getByText("נשלחו 12")).toBeInTheDocument();
});

// --- reset ---------------------------------------------------------------------------------------

test("reset requires confirmation — clicking the danger button alone never posts", async () => {
  mockApi({});
  renderPage();
  await screen.findByRole("heading", { name: "איפוס להדגמה" });
  await flush();

  await act(async () => {
    fireEvent.click(screen.getAllByRole("button", { name: "איפוס להדגמה" })[0]);
  });
  await flush();

  expect(screen.getByRole("dialog", { name: "אישור איפוס להדגמה" })).toBeInTheDocument();
  expect(apiFetchMock).not.toHaveBeenCalledWith("/api/demo/reset", expect.anything());
});

test("confirming reset posts and renders the count summary", async () => {
  mockApi({
    post: {
      "/api/demo/reset": {
        since: "2026-07-10T00:00:00Z", since_clamped: false, runs_completed: 2,
        branches_affected: [1, 2], readings_deleted: 500, findings_deleted: 4, alerts_deleted: 4,
        work_orders_deleted: 1, deliveries_deleted: 6, outbox_deleted: 6, mute_rules_deleted: 0,
        threshold_overrides_deleted: 3, threshold_defaults_reset: 40,
      },
    },
  });
  renderPage();
  await screen.findByRole("heading", { name: "איפוס להדגמה" });
  await flush();

  await act(async () => {
    fireEvent.click(screen.getAllByRole("button", { name: "איפוס להדגמה" })[0]);
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "אשר איפוס" }));
  });
  await flush();

  expect(apiFetchMock).toHaveBeenCalledWith("/api/demo/reset", { method: "POST", body: JSON.stringify({}) });
  const summary = screen.getByTestId("reset-summary");
  expect(within(summary).getByText(/ריצות שהופסקו: 2/)).toBeInTheDocument();
  expect(within(summary).getByText(/קריאות חיישנים שנמחקו: 500/)).toBeInTheDocument();
});

test("a 500 ResetPhaseError shows the failed phase and the re-run hint", async () => {
  mockApi({
    post: {
      "/api/demo/reset": new ApiError(
        500,
        "demo reset failed during phase '4_readings_delete_and_cagg_refresh': boom. " +
          "Re-running POST /api/demo/reset (same body) is safe -- see perform_reset's docstring.",
      ),
    },
  });
  renderPage();
  await screen.findByRole("heading", { name: "איפוס להדגמה" });
  await flush();

  await act(async () => {
    fireEvent.click(screen.getAllByRole("button", { name: "איפוס להדגמה" })[0]);
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "אשר איפוס" }));
  });
  await flush();

  expect(
    screen.getByText(/האיפוס נכשל בשלב "4_readings_delete_and_cagg_refresh"/),
  ).toBeInTheDocument();
  expect(screen.getByText(/הרצה חוזרת בטוחה/)).toBeInTheDocument();
});

// --- 5s poll + stale-response guard --------------------------------------------------------------

test("polls GET /api/demo/state every 5s while mounted and stops after unmount", async () => {
  vi.useFakeTimers();
  mockApi({ stateQueue: [makeState()] });
  const { unmount } = renderPage();
  await flush();

  const callsAfterMount = apiFetchMock.mock.calls.filter((c) => c[0] === "/api/demo/state").length;
  expect(callsAfterMount).toBe(1);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
  });
  expect(apiFetchMock.mock.calls.filter((c) => c[0] === "/api/demo/state").length).toBe(2);

  unmount();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000);
  });
  expect(apiFetchMock.mock.calls.filter((c) => c[0] === "/api/demo/state").length).toBe(2);
});

test("an older in-flight poll response landing after a newer one does not overwrite the newer state", async () => {
  vi.useFakeTimers();

  let resolveSecond!: (state: DemoState) => void;
  const secondPromise = new Promise<DemoState>((resolve) => {
    resolveSecond = resolve;
  });
  let stateCallCount = 0;
  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/branches") return Promise.resolve(makeBranches());
    if (path.match(/^\/api\/branches\/\d+\/points$/)) return Promise.resolve([]);
    if (path === "/api/demo/state") {
      stateCallCount += 1;
      if (stateCallCount === 1) return Promise.resolve(makeState({ quiet_hours_active: false }));
      if (stateCallCount === 2) return secondPromise; // the 5s poll — stays pending
      return Promise.resolve(makeState({ quiet_hours_active: true })); // the 10s poll — resolves first
    }
    return Promise.reject(new Error(`unexpected apiFetch call: ${path}`));
  });

  // Fake timers are active, so `findBy*` can't be used (its internal `waitFor` polls on the same
  // faked clock and never advances on its own) — `flush()` + a synchronous query instead, mirroring
  // `alerts.test.tsx`'s documented convention for this exact situation.
  renderPage();
  await flush();
  expect(screen.getByText("מחוץ לשעות שקטות")).toBeInTheDocument();

  // 5s poll fires and stays pending; 10s poll fires and resolves immediately with the "newer" value.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5_000);
  });
  expect(stateCallCount).toBe(3);
  expect(screen.getByText("שעות שקטות פעילות")).toBeInTheDocument();

  // Now the stale 5s response lands late — it must NOT flip the chip back.
  await act(async () => {
    resolveSecond(makeState({ quiet_hours_active: false }));
    await secondPromise;
  });
  await flush();

  expect(screen.getByText("שעות שקטות פעילות")).toBeInTheDocument();
  expect(screen.queryByText("מחוץ לשעות שקטות")).not.toBeInTheDocument();
});
