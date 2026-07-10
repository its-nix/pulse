import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useNotificationsSocket } from "./useNotificationsSocket";

// Mirrors useLiveTelemetry.test.ts's MockWebSocket pattern, plus a `code` on close (the
// notifications WS's 4401 revocation close is distinguished by close code, not payload).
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
  closeCalls = 0;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  close() {
    this.closeCalls += 1;
    this.onclose?.({ code: 1000 });
  }

  triggerOpen() {
    this.onopen?.();
  }

  triggerMessage(frame: unknown) {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }

  triggerClose(code = 1006) {
    this.onclose?.({ code });
  }
}

const apiFetchMock = vi.hoisted(() => vi.fn());
const triggerUnauthorizedMock = vi.hoisted(() => vi.fn());

vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
  triggerUnauthorized: triggerUnauthorizedMock,
}));

beforeEach(() => {
  MockWebSocket.reset();
  vi.stubGlobal("WebSocket", MockWebSocket);
  vi.useFakeTimers();
  apiFetchMock.mockReset();
  triggerUnauthorizedMock.mockReset();
  apiFetchMock.mockResolvedValue({ open: 0 });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** Flush the microtask queue so the initial badge fetch's `.then` runs under fake timers. */
async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

test("seeds badgeCount from GET /api/alerts/badge on mount", async () => {
  apiFetchMock.mockResolvedValue({ open: 4 });
  const { result } = renderHook(() => useNotificationsSocket());
  await flush();
  expect(apiFetchMock).toHaveBeenCalledWith("/api/alerts/badge");
  expect(result.current.badgeCount).toBe(4);
});

test("opens a websocket to the notifications endpoint", () => {
  renderHook(() => useNotificationsSocket());
  expect(MockWebSocket.instances).toHaveLength(1);
  expect(MockWebSocket.instances[0].url).toMatch(/\/api\/ws\/notifications$/);
});

test("connected flips true on open, false on close", () => {
  const { result } = renderHook(() => useNotificationsSocket());
  expect(result.current.connected).toBe(false);

  act(() => {
    MockWebSocket.instances[0].triggerOpen();
  });
  expect(result.current.connected).toBe(true);

  act(() => {
    MockWebSocket.instances[0].triggerClose();
  });
  expect(result.current.connected).toBe(false);
});

test("an 'alert' frame updates lastAlert", () => {
  const { result } = renderHook(() => useNotificationsSocket());
  const ws = MockWebSocket.instances[0];
  const alert = {
    id: 1,
    branch_id: 2,
    branch_name: "סניף חיפה",
    title: "עליית רעידות",
    severity: "critical" as const,
    status: "open",
    opened_at: "2026-07-10T12:00:00Z",
    repeat_count: 1,
  };

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "alert", alert });
  });

  expect(result.current.lastAlert).toEqual(alert);
});

test("a 'badge' frame updates badgeCount, overriding the initial REST seed", () => {
  const { result } = renderHook(() => useNotificationsSocket());
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ type: "badge", open: 7 });
  });

  expect(result.current.badgeCount).toBe(7);
});

test("malformed JSON frame is ignored without throwing", () => {
  const { result } = renderHook(() => useNotificationsSocket());
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.onmessage?.({ data: "invalid json {]" });
  });

  expect(result.current.lastAlert).toBeNull();
});

test("unexpected close schedules a reconnect with backoff, starting at 1s and capping at 5s", () => {
  renderHook(() => useNotificationsSocket());
  expect(MockWebSocket.instances).toHaveLength(1);

  act(() => {
    MockWebSocket.instances[0].triggerClose();
  });
  expect(MockWebSocket.instances).toHaveLength(1); // still waiting out the backoff

  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(2);

  act(() => {
    MockWebSocket.instances[1].triggerClose();
  });
  act(() => {
    vi.advanceTimersByTime(2000);
  });
  expect(MockWebSocket.instances).toHaveLength(3);

  act(() => {
    MockWebSocket.instances[2].triggerClose();
  });
  act(() => {
    vi.advanceTimersByTime(4000);
  });
  expect(MockWebSocket.instances).toHaveLength(4);

  act(() => {
    MockWebSocket.instances[3].triggerClose();
  });
  act(() => {
    vi.advanceTimersByTime(4999);
  });
  expect(MockWebSocket.instances).toHaveLength(4); // capped at 5s, not yet
  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(MockWebSocket.instances).toHaveLength(5);
});

test("a close with code 4401 does not reconnect and fires the global unauthorized handler", () => {
  renderHook(() => useNotificationsSocket());
  expect(MockWebSocket.instances).toHaveLength(1);

  act(() => {
    MockWebSocket.instances[0].triggerClose(4401);
  });

  expect(triggerUnauthorizedMock).toHaveBeenCalledTimes(1);

  act(() => {
    vi.advanceTimersByTime(10_000);
  });
  expect(MockWebSocket.instances).toHaveLength(1); // no reconnect after a 4401
});

test("unmount closes the socket without scheduling a reconnect", () => {
  const { unmount } = renderHook(() => useNotificationsSocket());
  const ws = MockWebSocket.instances[0];

  unmount();
  expect(ws.closeCalls).toBe(1);

  act(() => {
    vi.advanceTimersByTime(10_000);
  });
  expect(MockWebSocket.instances).toHaveLength(1);
});
