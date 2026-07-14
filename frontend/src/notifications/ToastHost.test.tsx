import { act, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NotificationsProvider } from "./NotificationsContext";
import ToastHost from "./ToastHost";

// Same MockWebSocket shape as useNotificationsSocket.test.ts — this file exercises ToastHost
// through the real hook/provider rather than mocking the context, so toast behavior is proven
// against the actual WS frame flow.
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

let seq = 0;
function makeAlert(overrides: Record<string, unknown> = {}) {
  seq += 1;
  return {
    id: seq,
    branch_id: 1,
    branch_name: "סניף חיפה",
    title: `התראה ${seq}`,
    severity: "critical",
    status: "open",
    opened_at: "2026-07-10T12:00:00Z",
    repeat_count: 1,
    ...overrides,
  };
}

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="location">{location.pathname + location.search}</div>;
}

function renderHost() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <LocationProbe />
      <Routes>
        <Route
          path="*"
          element={
            <NotificationsProvider>
              <ToastHost />
            </NotificationsProvider>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  seq = 0;
  MockWebSocket.reset();
  vi.stubGlobal("WebSocket", MockWebSocket);
  apiFetchMock.mockReset();
  apiFetchMock.mockResolvedValue({ open: 0 });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("renders nothing when no alert has arrived", () => {
  renderHost();
  expect(screen.queryByTestId("toast")).not.toBeInTheDocument();
});

test("a WS alert event shows a toast with title and branch name", () => {
  renderHost();
  const ws = MockWebSocket.instances[0];
  const alert = makeAlert({ title: "עליית רעידות במדחס" });

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert });
  });

  const toast = screen.getByTestId("toast");
  expect(toast.textContent).toContain("עליית רעידות במדחס");
  expect(toast.textContent).toContain("סניף חיפה");
});

test("auto-dismisses after 6s", () => {
  vi.useFakeTimers();
  renderHost();
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert: makeAlert() });
  });
  expect(screen.getByTestId("toast")).toBeInTheDocument();

  act(() => {
    vi.advanceTimersByTime(5999);
  });
  expect(screen.getByTestId("toast")).toBeInTheDocument();

  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(screen.queryByTestId("toast")).not.toBeInTheDocument();
});

test("a later toast does not cancel an earlier toast's own auto-dismiss timer", () => {
  vi.useFakeTimers();
  renderHost();
  const ws = MockWebSocket.instances[0];
  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "ראשונה" }) });
  });

  act(() => {
    vi.advanceTimersByTime(3000);
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "שניה" }) });
  });
  expect(screen.getAllByTestId("toast")).toHaveLength(2);

  // The first toast's 6s window elapses (3s + 3s more) while the second still has 3s left.
  act(() => {
    vi.advanceTimersByTime(3000);
  });
  const remaining = screen.getAllByTestId("toast");
  expect(remaining).toHaveLength(1);
  expect(remaining[0].textContent).toContain("שניה");
});

test("clicking a toast navigates to the alert's branch situation view and dismisses it", () => {
  renderHost();
  const ws = MockWebSocket.instances[0];
  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert: makeAlert({ branch_id: 9 }) });
  });

  act(() => {
    screen.getByText(/התראה/).click();
  });

  expect(screen.getByTestId("location").textContent).toBe(
    `/situation?scope=${encodeURIComponent("branch:9")}`,
  );
  expect(screen.queryByTestId("toast")).not.toBeInTheDocument();
});

test("the X button dismisses without navigating", () => {
  renderHost();
  const ws = MockWebSocket.instances[0];
  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert: makeAlert() });
  });

  act(() => {
    screen.getByLabelText("סגור התראה").click();
  });

  expect(screen.queryByTestId("toast")).not.toBeInTheDocument();
  expect(screen.getByTestId("location").textContent).toBe("/");
});

test("stack caps at 3, dropping the oldest", () => {
  renderHost();
  const ws = MockWebSocket.instances[0];
  act(() => {
    ws.triggerOpen();
  });
  // Each message is its own `act()` — real WS frames arrive as separate events, not batched
  // synchronously; a shared act() would let React's setState batching collapse all four
  // `setLastAlert` calls into just the last one, since none of them use a functional updater.
  act(() => {
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "1" }) });
  });
  act(() => {
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "2" }) });
  });
  act(() => {
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "3" }) });
  });
  act(() => {
    ws.triggerMessage({ type: "alert", alert: makeAlert({ title: "4" }) });
  });

  const toasts = screen.getAllByTestId("toast");
  expect(toasts).toHaveLength(3);
  expect(screen.queryByText("1")).not.toBeInTheDocument();
  expect(screen.getByText("2")).toBeInTheDocument();
  expect(screen.getByText("3")).toBeInTheDocument();
  expect(screen.getByText("4")).toBeInTheDocument();
});
