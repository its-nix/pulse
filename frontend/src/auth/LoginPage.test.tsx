import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { AuthProvider } from "./AuthContext";
import LoginPage from "./LoginPage";

function mockFetchSequence(...responses: Array<{ status: number; body?: unknown }>) {
  const fn = vi.fn();
  for (const r of responses) {
    fn.mockResolvedValueOnce(
      new Response(r.body === undefined ? null : JSON.stringify(r.body), {
        status: r.status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

test("shows Hebrew error on bad credentials", async () => {
  // first call: GET /api/me on mount → 401; second: login → 401
  mockFetchSequence({ status: 401, body: { detail: "not_authenticated" } },
                    { status: 401, body: { detail: "bad_credentials" } });
  render(
    <AuthProvider>
      <LoginPage />
    </AuthProvider>,
  );
  await userEvent.type(screen.getByLabelText("שם משתמש"), "admin");
  await userEvent.type(screen.getByLabelText("סיסמה"), "wrong");
  await userEvent.type(screen.getByLabelText("קוד אימות"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "התחברות" }));
  await waitFor(() =>
    expect(screen.getByText("פרטי התחברות שגויים")).toBeInTheDocument(),
  );
});
