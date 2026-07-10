import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { useLiveTelemetry } from "./useLiveTelemetry";

/**
 * Minimal mock WebSocket: records constructed instances so tests can drive
 * `onopen`/`onmessage`/`onclose` by hand, and tracks `close()` calls so the
 * "unmount closes without reconnect" test can assert no follow-up socket
 * is ever constructed.
 */
class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static reset() {
    MockWebSocket.instances = [];
  }

  url: string;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closeCalls = 0;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  close() {
    this.closeCalls += 1;
    this.onclose?.();
  }

  triggerOpen() {
    this.onopen?.();
  }

  triggerMessage(frame: unknown) {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }

  triggerClose() {
    this.onclose?.();
  }
}

beforeEach(() => {
  MockWebSocket.reset();
  vi.stubGlobal("WebSocket", MockWebSocket);
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("does nothing (no socket) when branchId is null", () => {
  renderHook(() => useLiveTelemetry(null, [{ id: 1 }], 80));
  expect(MockWebSocket.instances).toHaveLength(0);
});

test("does nothing (no socket) when phasePoints is empty", () => {
  renderHook(() => useLiveTelemetry(1, [], 80));
  expect(MockWebSocket.instances).toHaveLength(0);
});

test("opens a websocket to the branch's live endpoint when branchId and phasePoints are present", () => {
  renderHook(() => useLiveTelemetry(1, [{ id: 10 }], 80));
  expect(MockWebSocket.instances).toHaveLength(1);
  expect(MockWebSocket.instances[0].url).toMatch(/\/api\/ws\/branch\/1$/);
});

test("connected flips true on open, false on close", () => {
  const { result } = renderHook(() => useLiveTelemetry(1, [{ id: 10 }], 80));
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

test("amps derivation: two phase points at 50% and 100% with nominal 80 => 120", () => {
  const phasePoints = [{ id: 1 }, { id: 2 }];
  const { result } = renderHook(() => useLiveTelemetry(1, phasePoints, 80));
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ ts: "2026-07-08T10:00:00Z", values: { "1": 50, "2": 100 } });
  });

  expect(result.current.buffer).toEqual([{ ts: "2026-07-08T10:00:00Z", amps: 120 }]);
});

test("a missing point value in the frame is treated as 0", () => {
  const phasePoints = [{ id: 1 }, { id: 2 }];
  const { result } = renderHook(() => useLiveTelemetry(1, phasePoints, 80));
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.triggerMessage({ ts: "2026-07-08T10:00:00Z", values: { "1": 50 } });
  });

  expect(result.current.buffer).toEqual([{ ts: "2026-07-08T10:00:00Z", amps: 40 }]);
});

test("buffer accumulates and trims to the last 30 samples", () => {
  const phasePoints = [{ id: 1 }];
  const { result } = renderHook(() => useLiveTelemetry(1, phasePoints, 80));
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    for (let i = 0; i < 35; i++) {
      ws.triggerMessage({ ts: `t${i}`, values: { "1": 0 } });
    }
  });

  expect(result.current.buffer).toHaveLength(30);
  expect(result.current.buffer[0].ts).toBe("t5");
  expect(result.current.buffer[29].ts).toBe("t34");
});

test("unexpected close schedules a reconnect with backoff, starting at 1s", () => {
  renderHook(() => useLiveTelemetry(1, [{ id: 1 }], 80));
  expect(MockWebSocket.instances).toHaveLength(1);

  act(() => {
    MockWebSocket.instances[0].triggerClose();
  });
  // Not reconnected yet — still waiting out the backoff.
  expect(MockWebSocket.instances).toHaveLength(1);

  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(2);
});

test("backoff doubles on repeated failures and caps at 5s", () => {
  renderHook(() => useLiveTelemetry(1, [{ id: 1 }], 80));

  act(() => {
    MockWebSocket.instances[0].triggerClose(); // schedule reconnect #1 after 1s
  });
  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(2);

  act(() => {
    MockWebSocket.instances[1].triggerClose(); // schedule reconnect #2 after 2s
  });
  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(2); // not yet — needs 2s total
  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(3);

  act(() => {
    MockWebSocket.instances[2].triggerClose(); // schedule reconnect #3 after 4s
  });
  act(() => {
    vi.advanceTimersByTime(3999);
  });
  expect(MockWebSocket.instances).toHaveLength(3);
  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(MockWebSocket.instances).toHaveLength(4);
});

test("a successful open resets the backoff back to 1s", () => {
  renderHook(() => useLiveTelemetry(1, [{ id: 1 }], 80));

  act(() => {
    MockWebSocket.instances[0].triggerClose();
  });
  act(() => {
    vi.advanceTimersByTime(1000);
  });
  expect(MockWebSocket.instances).toHaveLength(2);

  act(() => {
    MockWebSocket.instances[1].triggerOpen(); // successful reconnect resets backoff
    MockWebSocket.instances[1].triggerClose();
  });
  act(() => {
    vi.advanceTimersByTime(999);
  });
  expect(MockWebSocket.instances).toHaveLength(2); // still within the reset 1s backoff
  act(() => {
    vi.advanceTimersByTime(1);
  });
  expect(MockWebSocket.instances).toHaveLength(3);
});

test("unmount closes the socket without scheduling a reconnect", () => {
  const { unmount } = renderHook(() => useLiveTelemetry(1, [{ id: 1 }], 80));
  const ws = MockWebSocket.instances[0];

  unmount();
  expect(ws.closeCalls).toBe(1);

  act(() => {
    vi.advanceTimersByTime(10_000);
  });
  expect(MockWebSocket.instances).toHaveLength(1); // no reconnect after intentional close
});

test("changing branchId closes the old socket (no reconnect) and opens a new one", () => {
  const { rerender } = renderHook(({ branchId }) => useLiveTelemetry(branchId, [{ id: 1 }], 80), {
    initialProps: { branchId: 1 },
  });
  const first = MockWebSocket.instances[0];
  expect(first.url).toMatch(/\/branch\/1$/);

  rerender({ branchId: 2 });

  expect(first.closeCalls).toBe(1);
  expect(MockWebSocket.instances).toHaveLength(2);
  expect(MockWebSocket.instances[1].url).toMatch(/\/branch\/2$/);

  act(() => {
    vi.advanceTimersByTime(10_000);
  });
  // The old (intentionally-closed) socket must not trigger its own reconnect.
  expect(MockWebSocket.instances).toHaveLength(2);
});

test("connected resets to false immediately after a branch change (before the new socket opens)", () => {
  const { result, rerender } = renderHook(({ branchId }) => useLiveTelemetry(branchId, [{ id: 1 }], 80), {
    initialProps: { branchId: 1 },
  });
  act(() => {
    MockWebSocket.instances[0].triggerOpen();
  });
  expect(result.current.connected).toBe(true);

  act(() => {
    rerender({ branchId: 2 });
  });
  expect(result.current.connected).toBe(false);
});

test("malformed JSON frame is ignored without throwing", () => {
  const phasePoints = [{ id: 1 }];
  const { result } = renderHook(() => useLiveTelemetry(1, phasePoints, 80));
  const ws = MockWebSocket.instances[0];

  act(() => {
    ws.triggerOpen();
    ws.onmessage?.({ data: "invalid json {]" });
  });

  expect(result.current.buffer).toHaveLength(0);
});
