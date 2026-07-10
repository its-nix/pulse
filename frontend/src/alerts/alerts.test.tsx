import { act, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { AlertItem } from "../api/types";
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
}));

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

function mockApi({
  alerts = {},
  badge = { open: 0 },
  ackResponses = {},
}: {
  alerts?: Record<string, AlertItem[]>;
  badge?: { open: number };
  ackResponses?: Record<number, AlertItem>;
} = {}) {
  apiFetchMock.mockImplementation((path: string, init?: RequestInit) => {
    if (path === "/api/alerts/badge") return Promise.resolve(badge);
    const listMatch = path.match(/^\/api\/alerts\?filter=(\w+)$/);
    if (listMatch) return Promise.resolve(alerts[listMatch[1]] ?? []);
    const ackMatch = path.match(/^\/api\/alerts\/(\d+)\/ack$/);
    if (ackMatch && init?.method === "POST") {
      const id = Number(ackMatch[1]);
      return Promise.resolve(ackResponses[id]);
    }
    return Promise.reject(new Error(`unexpected apiFetch path: ${path}`));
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

test("defaults to the 'open' filter chip and fetches ?filter=open", async () => {
  mockApi({ alerts: { open: [] } });
  renderPage();

  await screen.findByText("אין התראות להצגה");
  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=open");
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

  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts?filter=critical");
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
  let resolveOpen!: (alerts: AlertItem[]) => void;
  const openPromise = new Promise<AlertItem[]>((resolve) => {
    resolveOpen = resolve;
  });
  const criticalAlert = makeAlert({ id: 2, title: "קריטי חדש" });

  apiFetchMock.mockImplementation((path: string) => {
    if (path === "/api/alerts/badge") return Promise.resolve({ open: 0 });
    if (path === "/api/alerts?filter=open") return openPromise;
    if (path === "/api/alerts?filter=critical") return Promise.resolve([criticalAlert]);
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
    resolveOpen([]);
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

  const callsBefore = apiFetchMock.mock.calls.filter((c) => c[0] === "/api/alerts?filter=open").length;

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

  const callsAfter = apiFetchMock.mock.calls.filter((c) => c[0] === "/api/alerts?filter=open").length;
  expect(callsAfter).toBeGreaterThan(callsBefore);
});
