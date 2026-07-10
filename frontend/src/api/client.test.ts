import { afterEach, expect, test, vi } from "vitest";
import { ApiError, apiFetch, setUnauthorizedHandler } from "./client";

function stubFetch(status: number, body: Record<string, unknown> = { detail: "unauthorized" }) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(null);
});

test("a 401 on a regular endpoint invokes the global handler and still throws ApiError", async () => {
  stubFetch(401);
  const handler = vi.fn();
  setUnauthorizedHandler(handler);

  await expect(apiFetch("/api/overview")).rejects.toBeInstanceOf(ApiError);
  expect(handler).toHaveBeenCalledTimes(1);
});

test("a 401 on /api/auth/* does not invoke the global handler", async () => {
  stubFetch(401);
  const handler = vi.fn();
  setUnauthorizedHandler(handler);

  await expect(apiFetch("/api/auth/login", { method: "POST" })).rejects.toBeInstanceOf(ApiError);
  expect(handler).not.toHaveBeenCalled();
});

test("a 401 on /api/me does not invoke the global handler", async () => {
  stubFetch(401);
  const handler = vi.fn();
  setUnauthorizedHandler(handler);

  await expect(apiFetch("/api/me")).rejects.toBeInstanceOf(ApiError);
  expect(handler).not.toHaveBeenCalled();
});

test("a successful response does not invoke the global handler", async () => {
  stubFetch(200, {});
  const handler = vi.fn();
  setUnauthorizedHandler(handler);

  await apiFetch("/api/overview");
  expect(handler).not.toHaveBeenCalled();
});
