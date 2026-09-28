import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { AuthProvider, useAuth } from "./AuthContext";

const EXEC_ME = { username: "galit.exec", display_name: "גלית — הנהלה", role: "executive", region: null };

function mockFetchRoutes(routes: Record<string, { status: number; body?: unknown }>) {
  const fn = vi.fn((input: RequestInfo | URL) => {
    const path = (typeof input === "string" ? input : input.toString()).split("?")[0];
    const r = routes[path] ?? { status: 404, body: { detail: "not_found" } };
    return Promise.resolve(
      new Response(r.body === undefined ? null : JSON.stringify(r.body), {
        status: r.status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function calledPaths(fn: ReturnType<typeof mockFetchRoutes>) {
  return fn.mock.calls.map(([input]) => String(input));
}

function WhoAmI() {
  const { user, loading } = useAuth();
  if (loading) return <p>loading</p>;
  return <p>{user ? `user:${user.role}` : "anonymous"}</p>;
}

afterEach(() => vi.unstubAllGlobals());

test("public demo: a visitor with no session is signed in automatically", async () => {
  const fetchMock = mockFetchRoutes({
    "/api/me": { status: 401, body: { detail: "not_authenticated" } },
    "/api/public-demo": { status: 200, body: { enabled: true } },
    "/api/public-demo/login": { status: 200, body: EXEC_ME },
  });
  render(
    <AuthProvider>
      <WhoAmI />
    </AuthProvider>,
  );
  await waitFor(() => expect(screen.getByText("user:executive")).toBeInTheDocument());
  expect(calledPaths(fetchMock)).toContain("/api/public-demo/login");
});

test("public demo off: no auto sign-in, the visitor stays anonymous", async () => {
  const fetchMock = mockFetchRoutes({
    "/api/me": { status: 401, body: { detail: "not_authenticated" } },
    "/api/public-demo": { status: 200, body: { enabled: false } },
  });
  render(
    <AuthProvider>
      <WhoAmI />
    </AuthProvider>,
  );
  await waitFor(() => expect(screen.getByText("anonymous")).toBeInTheDocument());
  expect(calledPaths(fetchMock)).not.toContain("/api/public-demo/login");
});

test("an older backend without the endpoint behaves as public demo off", async () => {
  mockFetchRoutes({ "/api/me": { status: 401, body: { detail: "not_authenticated" } } });
  render(
    <AuthProvider>
      <WhoAmI />
    </AuthProvider>,
  );
  await waitFor(() => expect(screen.getByText("anonymous")).toBeInTheDocument());
});
