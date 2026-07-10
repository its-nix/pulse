import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AlertItem, AlertsListResponse } from "../api/types";
import { NotificationsProvider } from "../notifications/NotificationsContext";
import AlertsPage from "./AlertsPage";

// Same MockWebSocket pattern used by ToastHost.test.tsx / useNotificationsSocket.test.ts — the
// real NotificationsProvider is used here (not mocked) so the "WS alert arrival triggers a
// refetch" test exercises the actual wiring, not an assumption about it.
class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static reset() {
    MockWebSocket.instances = [];
  }
  url: string;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }
  close() {}
  triggerOpen() {
    this.onopen?.();
  }
  triggerMessage(frame: unknown) {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }
}

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
  triggerUnauthorized: vi.fn(),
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

function makeAlert(overrides: Partial<AlertItem> = {}): AlertItem {
  return {
    id: 1,
    branch_id: 1,
    branch_name: "סניף חיפה",
    title: "עליית רעידות במדחס — חריגה מסף",
    severity: "critical",
    status: "open",
    explanation: "נמדדה רעידה של 5.2 מ״מ/שנ׳, מעל סף הקריטי 4.5.",
    recommended_action: "לתאם ביקור טכנאי לבדיקת מדחס 1.",
    repeat_count: 1,
    opened_at: "2026-07-10T11:58:00Z",
    last_seen_at: "2026-07-10T11:58:00Z",
    acknowledged_at: null,
    equipment_label: "מדחס 1",
    system: "hvac",
    is_new: true,
    ...overrides,
  };
}

/**
 * Plan 6 Task 5: `GET /api/alerts` now returns `{items, total}` and accepts `limit`/`offset`.
 * `mockApi`'s `alerts` map still holds the FULL per-filter list (as before); this helper slices
 * it by the requested `limit`/`offset` and reports `total` as the full list's length, so tests
 * can exercise pagination just by controlling how many alerts they seed per filter.
 */
function mockApi({
  alerts = {},
  badge = { open: 0 },
  ackResponses = {},
  serviceCallResponses = {},
}: {
  alerts?: Record<string, AlertItem[]>;
  badge?: { open: number };
  ackResponses?: Record<number, AlertItem>;
  /** Plan 6 Task 6: `"409"` simulates the alert-not-open conflict; anything else resolves. */
  serviceCallResponses?: Record<number, "409" | Record<string, unknown>>;
} = {}) {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/alerts/badge") return Promise.resolve(badge);
    const listMatch = path.match(/^\/api\/alerts\?filter=(\w+)&limit=(\d+)&offset=(\d+)$/);
    if (listMatch) {
      const [, f, limitStr, offsetStr] = listMatch;
      const limit = Number(limitStr);
      const offset = Number(offsetStr);
      const all = alerts[f] ?? [];
      const response: AlertsListResponse = {
        items: all.slice(offset, offset + limit),
        total: all.length,
      };
      return Promise.resolve(response);
    }
    const ackMatch = path.match(/^\/api\/alerts\/(\d+)\/ack$/);
    if (ackMatch && init?.method === "POST") {
      const id = Number(ackMatch[1]);
      return Promise.resolve(ackResponses[id]);
    }
    const serviceCallMatch = path.match(/^\/api\/alerts\/(\d+)\/service-call$/);
    if (serviceCallMatch && init?.method === "POST") {
      const id = Number(serviceCallMatch[1]);
      const stub = serviceCallResponses[id];
      if (stub === "409") return Promise.reject(new ApiError(409, "alert_not_open"));
      return Promise.resolve(stub ?? { id: 1, branch_id: 1 });
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });
}

/**
 * Flushes the microtask queue (not timers — vitest's fake timers only fake
 * setTimeout/setInterval, not native Promise scheduling). Used instead of `findBy*`/`waitFor` in
 * the fake-timer test below: testing library's async queries poll via real `setTimeout`
 * internally, which never fires once `vi.useFakeTimers()` is active unless explicitly advanced —
 * mirrors branch.test.tsx's/overview.test.tsx's own `flush()` helper for the same reason.
 */
async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <NotificationsProvider>
        <AlertsPage />
      </NotificationsProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  MockWebSocket.reset();
  vi.stubGlobal("WebSocket", MockWebSocket);
  apiFetchMock.mockReset();
  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("defaults to the 'open' filter chip and fetches ?filter=open&limit=50&offset=0", async () => {
  mockApi({ alerts: { open: [] } });
  renderPage();

  await screen.findByText("אין התראות להצגה");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=open&limit=50&offset=0");
  const openTab = screen.getByRole("tab", { name: "פתוחות" });
  expect(openTab.getAttribute("aria-selected")).toBe("true");
});

test("clicking a filter chip refetches with the mapped query param", async () => {
  mockApi({ alerts: { open: [], critical: [makeAlert()] } });
  renderPage();
  await screen.findByText("אין התראות להצגה");

  await act(async () => {
    screen.getByRole("tab", { name: "קריטי" }).click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=critical&limit=50&offset=0");
  expect(await screen.findByTestId("alert-card-1")).toBeInTheDocument();
});

test("renders full Hebrew card fields: context line, title, explanation, recommended action, repeat chip, is_new ring", async () => {
  const alert = makeAlert({ repeat_count: 3 });
  mockApi({ alerts: { open: [alert] } });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  expect(within(card).getByText(alert.title)).toBeInTheDocument();
  expect(card.textContent).toContain("סניף חיפה");
  expect(card.textContent).toContain("מיזוג אוויר"); // hvac -> Hebrew system label
  expect(card.textContent).toContain("מדחס 1");
  expect(within(card).getByText(alert.explanation!)).toBeInTheDocument();
  expect(within(card).getByText("פעולה מומלצת")).toBeInTheDocument();
  expect(within(card).getByText(alert.recommended_action!)).toBeInTheDocument();
  expect(within(card).getByText("חזרה ×3")).toBeInTheDocument();
  expect(within(card).getByText("התקבלה כעת")).toBeInTheDocument();
  expect(card.className).toMatch(/ring-red-400/);
});

test("null explanation/recommended_action are skipped gracefully (no empty boxes, no crash)", async () => {
  const alert = makeAlert({ explanation: null, recommended_action: null, is_new: false });
  mockApi({ alerts: { open: [alert] } });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  expect(within(card).queryByText("פעולה מומלצת")).not.toBeInTheDocument();
  expect(card.className).not.toMatch(/ring-red-400/);
});

test("ack click posts and flips the card to acknowledged state", async () => {
  const alert = makeAlert({ acknowledged_at: null });
  const acked = { ...alert, acknowledged_at: "2026-07-10T12:05:00Z" };
  mockApi({ alerts: { open: [alert] }, ackResponses: { 1: acked } });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  const ackButton = within(card).getByRole("button", { name: "אשר טיפול" });

  await act(async () => {
    ackButton.click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts/1/ack", { method: "POST" });
  expect(within(card).queryByRole("button", { name: "אשר טיפול" })).not.toBeInTheDocument();
  expect(within(card).getByText(/טופל/)).toBeInTheDocument();
});

test("ack button is hidden for the executive role", async () => {
  authMock.user = { username: "dina", display_name: "דינה", role: "executive", region: null };
  mockApi({ alerts: { open: [makeAlert({ acknowledged_at: null })] } });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  expect(within(card).queryByRole("button", { name: "אשר טיפול" })).not.toBeInTheDocument();
});

test("empty state shows 'אין התראות להצגה'", async () => {
  mockApi({ alerts: { open: [] } });
  renderPage();
  expect(await screen.findByText("אין התראות להצגה")).toBeInTheDocument();
});

test("an older filter's slow response landing after a newer filter's response does not overwrite the list", async () => {
  // The 'open' filter's fetch resolves LAST even though it's fired FIRST (before the switch to
  // 'critical'), simulating exactly the out-of-order-network scenario the request-sequence guard
  // in AlertsPage.load() defends against.
  let resolveOpen!: (result: AlertsListResponse) => void;
  const openPromise = new Promise<AlertsListResponse>((resolve) => {
    resolveOpen = resolve;
  });
  const criticalAlert = makeAlert({ id: 2, title: "קריטי חדש" });

  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/alerts/badge") return Promise.resolve({ open: 0 });
    if (path === "/api/alerts?filter=open&limit=50&offset=0") return openPromise;
    if (path === "/api/alerts?filter=critical&limit=50&offset=0") {
      return Promise.resolve({ items: [criticalAlert], total: 1 });
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });

  renderPage();
  // The initial 'open' fetch is now in flight (pending on openPromise).

  await act(async () => {
    screen.getByRole("tab", { name: "קריטי" }).click();
  });
  // The 'critical' fetch has resolved and rendered before the older 'open' response arrives.
  expect(await screen.findByTestId("alert-card-2")).toBeInTheDocument();

  // Now let the stale 'open' response land late.
  await act(async () => {
    resolveOpen({ items: [], total: 0 });
    await openPromise;
  });

  // The stale, older-filter response must not have overwritten the newer 'critical' list.
  expect(screen.getByTestId("alert-card-2")).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "קריטי" }).getAttribute("aria-selected")).toBe("true");
});

test("a WS alert event triggers an immediate refetch of the current filter", async () => {
  mockApi({ alerts: { open: [] } });
  renderPage();
  await screen.findByText("אין התראות להצגה");

  const callsBefore = apiFetchMock.mock.calls.filter(
    (c) => c[0] === "/api/alerts?filter=open&limit=50&offset=0",
  ).length;

  const ws = MockWebSocket.instances[0];
  await act(async () => {
    ws.triggerOpen();
    ws.triggerMessage({
      type: "alert",
      alert: {
        id: 9,
        branch_id: 1,
        branch_name: "סניף חיפה",
        title: "חדשה",
        severity: "warning",
        status: "open",
        opened_at: "2026-07-10T12:00:00Z",
        repeat_count: 1,
      },
    });
  });

  const callsAfter = apiFetchMock.mock.calls.filter(
    (c) => c[0] === "/api/alerts?filter=open&limit=50&offset=0",
  ).length;
  expect(callsAfter).toBeGreaterThan(callsBefore);
});

// --- pagination / load more (Plan 6 Task 5) -------------------------------------

test("'טען עוד' is hidden when the loaded list already covers the total", async () => {
  mockApi({ alerts: { open: [makeAlert()] } });
  renderPage();

  await screen.findByTestId("alert-card-1");
  expect(screen.queryByRole("button", { name: "טען עוד" })).not.toBeInTheDocument();
});

test("'טען עוד' appears when more rows exist, and appends the next page on click", async () => {
  const openAlerts = Array.from({ length: 55 }, (_, i) => makeAlert({ id: i + 1 }));
  mockApi({ alerts: { open: openAlerts } });
  renderPage();

  await screen.findByTestId("alert-card-1");
  expect(screen.getAllByTestId(/^alert-card-/)).toHaveLength(50);

  const loadMoreButton = screen.getByRole("button", { name: "טען עוד" });

  await act(async () => {
    loadMoreButton.click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=open&limit=50&offset=50");
  await screen.findByTestId("alert-card-55");
  expect(screen.getAllByTestId(/^alert-card-/)).toHaveLength(55);

  // now fully loaded -> button disappears
  expect(screen.queryByRole("button", { name: "טען עוד" })).not.toBeInTheDocument();
});

test("switching filters resets back to the first page (no stale 'load more' window)", async () => {
  const openAlerts = Array.from({ length: 55 }, (_, i) => makeAlert({ id: i + 1 }));
  const criticalAlerts = [makeAlert({ id: 900, title: "קריטי" })];
  mockApi({ alerts: { open: openAlerts, critical: criticalAlerts } });
  renderPage();

  await screen.findByTestId("alert-card-1");
  await act(async () => {
    screen.getByRole("button", { name: "טען עוד" }).click();
  });
  await screen.findByTestId("alert-card-55");

  await act(async () => {
    screen.getByRole("tab", { name: "קריטי" }).click();
  });

  expect(await screen.findByTestId("alert-card-900")).toBeInTheDocument();
  expect(screen.getAllByTestId(/^alert-card-/)).toHaveLength(1);
  // the filter-change fetch must have gone back to a fresh offset=0/limit=50 page, not the
  // widened 55-row window from the previous filter's "load more".
  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=critical&limit=50&offset=0");
});

test("the periodic/WS refetch preserves the loaded window instead of collapsing to the default page size", async () => {
  const openAlerts = Array.from({ length: 55 }, (_, i) => makeAlert({ id: i + 1 }));
  mockApi({ alerts: { open: openAlerts } });
  renderPage();

  await screen.findByTestId("alert-card-1");
  await act(async () => {
    screen.getByRole("button", { name: "טען עוד" }).click();
  });
  await screen.findByTestId("alert-card-55");
  expect(screen.getAllByTestId(/^alert-card-/)).toHaveLength(55);

  const ws = MockWebSocket.instances[0];
  await act(async () => {
    ws.triggerOpen();
    ws.triggerMessage({
      type: "alert",
      alert: {
        id: 999,
        branch_id: 1,
        branch_name: "סניף חיפה",
        title: "חדשה",
        severity: "warning",
        status: "open",
        opened_at: "2026-07-10T12:00:00Z",
        repeat_count: 1,
      },
    });
  });

  // the refresh must have requested the widened window (55), not the default page size (50).
  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=open&limit=55&offset=0");
  expect(screen.getAllByTestId(/^alert-card-/)).toHaveLength(55);
});

// --- lifecycle badge + service-call flow (Plan 6 Task 6) -----------------------

test("lifecycle badge reflects status: open (per-severity), service_call_created, closed", async () => {
  mockApi({
    alerts: {
      all: [
        makeAlert({ id: 1, status: "open", severity: "critical" }),
        makeAlert({ id: 2, status: "service_call_created", severity: "warning" }),
        makeAlert({ id: 3, status: "closed", severity: "info" }),
      ],
    },
  });
  renderPage();
  await act(async () => {
    screen.getByRole("tab", { name: "הכל" }).click();
  });

  const badge1 = await screen.findByTestId("lifecycle-badge-1");
  expect(badge1).toHaveTextContent("פתוחה");
  expect(badge1.className).toMatch(/bg-red-50/);

  const badge2 = screen.getByTestId("lifecycle-badge-2");
  expect(badge2).toHaveTextContent("קריאה נפתחה (משויכת)");
  expect(badge2.className).toMatch(/bg-blue-50/);

  const badge3 = screen.getByTestId("lifecycle-badge-3");
  expect(badge3).toHaveTextContent("סגורה");
  expect(badge3.className).toMatch(/bg-slate-100/);
});

test("service-call button shown for national_manager, hidden for technician and executive", async () => {
  mockApi({ alerts: { open: [makeAlert({ status: "open" })] } });

  authMock.user = { username: "arik", display_name: "אריק", role: "national_manager", region: null };
  const { unmount } = renderPage();
  expect(await screen.findByRole("button", { name: "פתח קריאת שירות" })).toBeInTheDocument();
  unmount();

  authMock.user = { username: "gil", display_name: "גיל", role: "technician", region: "צפון" };
  const rendered2 = renderPage();
  await rendered2.findByTestId("alert-card-1");
  expect(rendered2.queryByRole("button", { name: "פתח קריאת שירות" })).not.toBeInTheDocument();
  rendered2.unmount();

  authMock.user = { username: "dina", display_name: "דינה", role: "executive", region: null };
  const rendered3 = renderPage();
  await rendered3.findByTestId("alert-card-1");
  expect(rendered3.queryByRole("button", { name: "פתח קריאת שירות" })).not.toBeInTheDocument();
});

test("regional_manager also sees the service-call button", async () => {
  authMock.user = { username: "noa", display_name: "נועה", role: "regional_manager", region: "צפון" };
  mockApi({ alerts: { open: [makeAlert({ status: "open" })] } });
  renderPage();
  expect(await screen.findByRole("button", { name: "פתח קריאת שירות" })).toBeInTheDocument();
});

test("clicking 'פתח קריאת שירות' POSTs and optimistically flips the card to service_call_created + shows the branch link", async () => {
  mockApi({
    alerts: { open: [makeAlert({ id: 1, status: "open", branch_id: 7 })] },
    serviceCallResponses: { 1: { id: 55, branch_id: 7, status: "planned" } },
  });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  const button = within(card).getByRole("button", { name: "פתח קריאת שירות" });

  await act(async () => {
    button.click();
  });

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts/1/service-call", { method: "POST" });
  expect(within(card).getByTestId("lifecycle-badge-1")).toHaveTextContent("קריאה נפתחה (משויכת)");
  expect(within(card).queryByRole("button", { name: "פתח קריאת שירות" })).not.toBeInTheDocument();
  const link = within(card).getByRole("link", { name: "צפה בתוכנית העבודות" });
  expect(link.getAttribute("href")).toBe("/branch?id=7");
  expect(card.textContent).toContain("נוצרה עבודה בתוכנית העבודות");
});

test("an older in-flight background refresh landing after the service-call POST does not clobber the optimistic status", async () => {
  // Regression test for review Important #2: a 60s refresh that was ALREADY in flight when the
  // service-call button was clicked (so its response is a pre-POST snapshot with status "open")
  // must not be allowed to overwrite the optimistic service_call_created patch if it resolves
  // late, after the POST.
  vi.useFakeTimers();

  const openAlert = makeAlert({ id: 1, status: "open", branch_id: 7 });
  let resolveRefresh!: (resp: AlertsListResponse) => void;
  const refreshPromise = new Promise<AlertsListResponse>((resolve) => {
    resolveRefresh = resolve;
  });

  let listCallCount = 0;
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/alerts/badge") return Promise.resolve({ open: 0 });
    if (path === "/api/alerts?filter=open&limit=50&offset=0") {
      listCallCount += 1;
      // The initial load resolves immediately; the 60s background refresh below stays pending
      // (its response is queued to land only after the POST, further down).
      if (listCallCount === 1) return Promise.resolve({ items: [openAlert], total: 1 });
      return refreshPromise;
    }
    if (path === "/api/alerts/1/service-call" && init?.method === "POST") {
      return Promise.resolve({ id: 55, branch_id: 7, status: "planned" });
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
  });

  renderPage();
  // Fake timers are active (see above), so `findBy*` can't be used here — see `flush()`'s doc.
  await flush();
  const card = screen.getByTestId("alert-card-1");

  // The 60s background refresh fires and is now in flight, pending on refreshPromise.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(60_000);
  });
  expect(listCallCount).toBe(2);

  // Click the service-call button: the POST resolves and the optimistic patch is applied while
  // the background refresh above is still in flight (started before, resolves after).
  const button = within(card).getByRole("button", { name: "פתח קריאת שירות" });
  await act(async () => {
    button.click();
  });
  await flush();
  expect(within(card).getByTestId("lifecycle-badge-1")).toHaveTextContent("קריאה נפתחה (משויכת)");

  // Now let the older, in-flight refresh resolve with its stale pre-POST snapshot.
  await act(async () => {
    resolveRefresh({ items: [openAlert], total: 1 });
    await refreshPromise;
  });
  await flush();

  // The stale refresh must not have overwritten the optimistic service_call_created status.
  expect(within(card).getByTestId("lifecycle-badge-1")).toHaveTextContent("קריאה נפתחה (משויכת)");
});

test("a 409 from the service-call endpoint shows the API's detail and keeps the button visible", async () => {
  mockApi({
    alerts: { open: [makeAlert({ id: 1, status: "open" })] },
    serviceCallResponses: { 1: "409" },
  });
  renderPage();

  const card = await screen.findByTestId("alert-card-1");
  const button = within(card).getByRole("button", { name: "פתח קריאת שירות" });

  await act(async () => {
    button.click();
  });

  expect(within(card).getByText("alert_not_open")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "פתח קריאת שירות" })).toBeInTheDocument();
  expect(within(card).getByTestId("lifecycle-badge-1")).toHaveTextContent("פתוחה");
});
