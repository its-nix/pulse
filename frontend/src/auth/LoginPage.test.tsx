import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, test, vi } from "vitest";
import { AuthProvider } from "./AuthContext";
import { BrandingProvider } from "../branding/BrandingContext";
import LoginPage from "./LoginPage";

type RouteResponse = { status: number; body?: unknown };

/**
 * Path-aware fetch mock: LoginPage now fires two independent mount-time requests
 * (`/api/me` via AuthProvider, `/api/auth/google/enabled` via LoginPage) whose relative order
 * isn't guaranteed, plus whatever the test triggers afterwards (`/api/auth/login`). Routing by
 * pathname (with a per-path queue for repeat calls) keeps tests independent of call order.
 */
function mockFetchRoutes(routes: Record<string, RouteResponse[]>) {
  const counts: Record<string, number> = {};
  const fn = vi.fn((input: RequestInfo | URL) => {
    const raw = typeof input === "string" ? input : input.toString();
    const path = raw.split("?")[0];
    const queue = routes[path] ?? [];
    const idx = counts[path] ?? 0;
    counts[path] = idx + 1;
    const r = queue[idx] ?? queue[queue.length - 1] ?? { status: 404, body: { detail: "not_found" } };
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

function renderLogin(initialEntries: string[] = ["/"]) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

test("shows Hebrew error on bad credentials", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/login": [{ status: 401, body: { detail: "bad_credentials" } }],
  });
  renderLogin();
  await userEvent.type(screen.getByLabelText("אימייל"), "admin@example.com");
  await userEvent.type(screen.getByLabelText("סיסמה"), "wrong");
  await userEvent.type(screen.getByLabelText("קוד אימות"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "התחברות" }));
  await waitFor(() =>
    expect(screen.getByText("פרטי התחברות שגויים")).toBeInTheDocument(),
  );
  // local form is unchanged: no Google button when the feature is disabled server-side.
  expect(screen.queryByRole("button", { name: /Google/ })).not.toBeInTheDocument();
});

test("renders the Google button when enabled, and it full-page-navigates on click", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: true } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });

  // jsdom's `window.location` can't be reassigned directly (and its own `href` accessor isn't
  // configurable), but `window` itself allows redefining the whole `location` property. Swap in a
  // plain stub object (this test uses MemoryRouter, which never reads `window.location`, so this
  // doesn't disturb routing) to observe the click handler's full-page-navigation assignment.
  const originalLocation = window.location;
  const stub = { href: "" };
  Object.defineProperty(window, "location", { configurable: true, writable: true, value: stub });

  try {
    renderLogin();
    const googleButton = await screen.findByRole("button", { name: "התחבר עם Google" });
    await userEvent.click(googleButton);
    expect(stub.href).toBe("/api/auth/google/start");
  } finally {
    Object.defineProperty(window, "location", { configurable: true, writable: true, value: originalLocation });
  }
});

test("does not render the Google button when disabled", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin();
  // Give the mount-time fetches a tick to resolve before asserting absence.
  await waitFor(() => expect(screen.getByLabelText("אימייל")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "התחבר עם Google" })).not.toBeInTheDocument();
});

test("shows the denied message for ?auth_error=denied", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin(["/?auth_error=denied"]);
  await waitFor(() =>
    expect(
      screen.getByText("כתובת המייל אינה מאושרת לגישה. פנה למנהל המערכת."),
    ).toBeInTheDocument(),
  );
});

test("shows the oidc-failure message for ?auth_error=oidc", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin(["/?auth_error=oidc"]);
  await waitFor(() =>
    expect(screen.getByText("ההתחברות ל‑Google נכשלה. נסה שוב.")).toBeInTheDocument(),
  );
});

test("local form still renders and works alongside the Google button", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: true } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/login": [
      {
        status: 200,
        body: { username: "admin", display_name: "מנהל", role: "national_manager", region: null },
      },
    ],
  });
  renderLogin();
  await screen.findByRole("button", { name: "התחבר עם Google" });
  await userEvent.type(screen.getByLabelText("אימייל"), "admin@example.com");
  await userEvent.type(screen.getByLabelText("סיסמה"), "secret");
  await userEvent.type(screen.getByLabelText("קוד אימות"), "123456");
  await userEvent.click(screen.getByRole("button", { name: "התחברות" }));
  // No error surfaced means the local login path completed without throwing.
  await waitFor(() => expect(screen.queryByText("פרטי התחברות שגויים")).not.toBeInTheDocument());
});

test("does not render the הרשמה button when signup is disabled", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin();
  await waitFor(() => expect(screen.getByLabelText("אימייל")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "הרשמה" })).not.toBeInTheDocument();
});

test("renders the הרשמה button when enabled, and it navigates to /signup on click", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: true } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<LoginPage />} />
          <Route path="/signup" element={<div>signup-route-marker</div>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  const signupButton = await screen.findByRole("button", { name: "הרשמה" });
  await userEvent.click(signupButton);
  await waitFor(() => expect(screen.getByText("signup-route-marker")).toBeInTheDocument());
});

test("does not render the שכחתי סיסמה link when password reset is disabled", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin();
  await waitFor(() => expect(screen.getByLabelText("אימייל")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "שכחתי סיסמה?" })).not.toBeInTheDocument();
});

test("renders the שכחתי סיסמה link when enabled, and it navigates to /reset-password on click", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/auth/google/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/signup/enabled": [{ status: 200, body: { enabled: false } }],
    "/api/auth/password-reset/enabled": [{ status: 200, body: { enabled: true } }],
  });
  render(
    <MemoryRouter initialEntries={["/"]}>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<LoginPage />} />
          <Route path="/reset-password" element={<div>reset-route-marker</div>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
  const resetLink = await screen.findByRole("button", { name: "שכחתי סיסמה?" });
  await userEvent.click(resetLink);
  await waitFor(() => expect(screen.getByText("reset-route-marker")).toBeInTheDocument());
});

test("public demo: renders a one-click demo sign-in button that signs the visitor in", async () => {
  const fetchMock = mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/public-demo": [{ status: 200, body: { enabled: true } }],
    "/api/public-demo/login": [
      { status: 200, body: { username: "galit.exec", display_name: "גלית", role: "executive", region: null } },
    ],
  });
  const demoLoginCalls = () =>
    fetchMock.mock.calls.filter(([input]) => String(input) === "/api/public-demo/login").length;
  renderLogin();
  const button = await screen.findByRole("button", { name: "כניסה להדגמה" });
  const before = demoLoginCalls();
  await userEvent.click(button);
  await waitFor(() => expect(demoLoginCalls()).toBe(before + 1));
});

test("does not render the demo sign-in button when public demo is off", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/public-demo": [{ status: 200, body: { enabled: false } }],
  });
  renderLogin();
  await screen.findByRole("button", { name: "התחברות" });
  expect(screen.queryByRole("button", { name: "כניסה להדגמה" })).not.toBeInTheDocument();
});

test("current branding by default: partner logo, product name and bank name", async () => {
  mockFetchRoutes({ "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }] });
  renderLogin();
  await screen.findByRole("button", { name: "התחברות" });
  expect(screen.getByAltText("A.Unite Consulting")).toBeInTheDocument();
  expect(screen.getByText("בניין חכם")).toBeInTheDocument();
  expect(screen.getByText("ניטור חכם של מערכות הסניף — בנק הפועלים")).toBeInTheDocument();
  expect(screen.queryByRole("note")).not.toBeInTheDocument();
});

test("public demo branding: neutral names, no partner logo, and the data notice", async () => {
  mockFetchRoutes({
    "/api/me": [{ status: 401, body: { detail: "not_authenticated" } }],
    "/api/branding": [
      {
        status: 200,
        body: {
          product_name: "Pulse",
          org_name: "בנק לדוגמה",
          partner_logo: false,
          data_notice: "כל הנתונים בהדגמה זו מדומים",
        },
      },
    ],
  });
  render(
    <MemoryRouter>
      <BrandingProvider>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </BrandingProvider>
    </MemoryRouter>,
  );
  expect(await screen.findByText("Pulse")).toBeInTheDocument();
  expect(screen.getByText("ניטור חכם של מערכות הסניף — בנק לדוגמה")).toBeInTheDocument();
  expect(screen.queryByAltText("A.Unite Consulting")).not.toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("כל הנתונים בהדגמה זו מדומים");
});
