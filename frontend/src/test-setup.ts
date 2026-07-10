import "@testing-library/jest-dom";
import { beforeEach, vi } from "vitest";

// Mirror index.html's <html lang="he" dir="rtl"> — jsdom does not load index.html.
document.documentElement.setAttribute("dir", "rtl");
document.documentElement.setAttribute("lang", "he");

// jsdom implements a real WebSocket that attempts an actual network connection. Components that
// open a socket on mount (useLiveTelemetry, useNotificationsSocket) would otherwise try to reach
// a real server during every unrelated test that renders them (e.g. any test rendering the
// authenticated app shell). Default to an inert stub here; tests that need to drive
// open/message/close behavior override this per-file with a fuller mock (see
// useLiveTelemetry.test.ts / useNotificationsSocket.test.ts) — a later `vi.stubGlobal` call in
// that test simply replaces this one, so there's no conflict.
//
// Re-applied in `beforeEach` (not just once at module load): several existing test files call
// `vi.unstubAllGlobals()` in their own `afterEach`, which would otherwise strip this stub after
// their first test and leave every later test in that file (and the app-shell tests among them)
// exercising a real WebSocket against a nonexistent server.
class InertWebSocket {
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {}
  close() {}
}
beforeEach(() => {
  vi.stubGlobal("WebSocket", InertWebSocket);
});
