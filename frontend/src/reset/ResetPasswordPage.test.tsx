import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, test, vi } from "vitest";
import ResetPasswordPage from "./ResetPasswordPage";

const apiFetchMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({
  apiFetch: apiFetchMock,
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

// The page fetches `/api/auth/password-reset/enabled` on mount (config-gate) BEFORE any flow call,
// so a flat once-queue would let that gate call swallow the first queued flow response. Instead the
// mock dispatches by URL: the gate call always resolves from `resetEnabled`, and every other call
// pulls from a FIFO flow queue — an empty queue is an explicit "unexpected apiFetch call" failure.
type FlowResult = { type: "resolve" | "reject"; value: unknown };
let resetEnabled = true;
let flowQueue: FlowResult[] = [];

function queueResolve(value: unknown) {
  flowQueue.push({ type: "resolve", value });
}
function queueReject(value: unknown) {
  flowQueue.push({ type: "reject", value });
}

beforeEach(() => {
  resetEnabled = true;
  flowQueue = [];
  apiFetchMock.mockReset();
  apiFetchMock.mockImplementation((url: string) => {
    if (url === "/api/auth/password-reset/enabled") {
      return Promise.resolve({ enabled: resetEnabled });
    }
    const next = flowQueue.shift();
    if (!next) return Promise.reject(new Error(`unexpected apiFetch call: ${url}`));
    return next.type === "reject" ? Promise.reject(next.value) : Promise.resolve(next.value);
  });
});

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function renderReset() {
  return render(
    <MemoryRouter initialEntries={["/reset-password"]}>
      <Routes>
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/" element={<div>login-route-marker</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

async function advanceToCode(email = "user@example.com") {
  // The email step only mounts once the enabled-gate fetch resolves to true.
  await screen.findByLabelText("כתובת אימייל");
  queueResolve({ message: "generic" });
  await userEvent.type(screen.getByLabelText("כתובת אימייל"), email);
  await userEvent.click(screen.getByRole("button", { name: "שליחת קוד לאיפוס" }));
  await screen.findByLabelText("קוד אימות");
}

async function advanceToPassword() {
  await advanceToCode();
  queueResolve({ reset_token: "raw-reset-token" });
  await userEvent.type(screen.getByLabelText("קוד אימות"), "ABCD1234");
  await userEvent.click(screen.getByRole("button", { name: "אימות קוד" }));
  await screen.findByLabelText("סיסמה חדשה");
}

test("enabled gate: a disabled reset shows the notice and withholds the email step", async () => {
  resetEnabled = false;
  renderReset();
  await screen.findByText("איפוס סיסמה אינו זמין");
  expect(screen.queryByLabelText("כתובת אימייל")).toBeNull();
});

test("enabled gate: an enabled reset renders the email step", async () => {
  renderReset();
  expect(await screen.findByLabelText("כתובת אימייל")).toBeInTheDocument();
  expect(screen.queryByText("איפוס סיסמה אינו זמין")).toBeNull();
});

test("email step always advances to the code step with the generic message, even on a rejected email", async () => {
  renderReset();
  await screen.findByLabelText("כתובת אימייל");
  queueReject(new ApiError(400, "nope"));
  await userEvent.type(screen.getByLabelText("כתובת אימייל"), "nope@example.com");
  await userEvent.click(screen.getByRole("button", { name: "שליחת קוד לאיפוס" }));
  await waitFor(() =>
    expect(
      screen.getByText("אם קיים חשבון עם סיסמה לכתובת זו, שלחנו אליה קוד לאיפוס."),
    ).toBeInTheDocument(),
  );
  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/auth/password-reset/request",
    expect.objectContaining({ method: "POST", body: JSON.stringify({ email: "nope@example.com" }) }),
  );
});

test("code step: verify success advances to the password step", async () => {
  renderReset();
  await advanceToPassword();
  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/auth/password-reset/verify",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ email: "user@example.com", code: "ABCD1234" }),
    }),
  );
  expect(screen.getByLabelText("אימות סיסמה")).toBeInTheDocument();
});

test("code step: a 400 verify failure shows the Hebrew invalid-code message", async () => {
  renderReset();
  await advanceToCode();
  queueReject(new ApiError(400, "invalid_code"));
  await userEvent.type(screen.getByLabelText("קוד אימות"), "WRONGCOD");
  await userEvent.click(screen.getByRole("button", { name: "אימות קוד" }));
  await waitFor(() => expect(screen.getByText("קוד שגוי או שפג תוקפו")).toBeInTheDocument());
});

test("code step: a resend re-calls the request endpoint", async () => {
  renderReset();
  await advanceToCode();
  queueResolve({ message: "generic" });
  await userEvent.click(screen.getByRole("button", { name: "שלח קוד מחדש" }));
  await waitFor(() =>
    expect(apiFetchMock).toHaveBeenCalledWith(
      "/api/auth/password-reset/request",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ email: "user@example.com" }) }),
    ),
  );
});

test("password step: password mismatch blocks submit", async () => {
  renderReset();
  await advanceToPassword();
  await userEvent.type(screen.getByLabelText("סיסמה חדשה"), "correcthorsebattery");
  await userEvent.type(screen.getByLabelText("אימות סיסמה"), "differentpassword");
  expect(screen.getByRole("button", { name: "עדכון סיסמה" })).toBeDisabled();
});

test("password step: posts {reset_token,new_password} and navigates to login on success", async () => {
  renderReset();
  await advanceToPassword();
  queueResolve({ username: "user" });
  await userEvent.type(screen.getByLabelText("סיסמה חדשה"), "correcthorsebattery");
  await userEvent.type(screen.getByLabelText("אימות סיסמה"), "correcthorsebattery");
  await userEvent.click(screen.getByRole("button", { name: "עדכון סיסמה" }));
  await waitFor(() =>
    expect(apiFetchMock).toHaveBeenCalledWith(
      "/api/auth/password-reset/complete",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ reset_token: "raw-reset-token", new_password: "correcthorsebattery" }),
      }),
    ),
  );
  // The "done" flash renders first, then a short setTimeout navigates back to the login screen.
  await waitFor(() => expect(screen.getByText("login-route-marker")).toBeInTheDocument(), {
    timeout: 2500,
  });
});

async function submitPassword(password = "correcthorsebattery") {
  await userEvent.type(screen.getByLabelText("סיסמה חדשה"), password);
  await userEvent.type(screen.getByLabelText("אימות סיסמה"), password);
  await userEvent.click(screen.getByRole("button", { name: "עדכון סיסמה" }));
}

test("password step: weak_password renders the mapped Hebrew message", async () => {
  renderReset();
  await advanceToPassword();
  queueReject(new ApiError(422, "weak_password"));
  await submitPassword();
  await waitFor(() =>
    expect(screen.getByText("סיסמה חלשה מדי (לפחות 10 תווים)")).toBeInTheDocument(),
  );
});

test("password step: invalid_reset sends the user back to the email step with the expiry message", async () => {
  renderReset();
  await advanceToPassword();
  queueReject(new ApiError(400, "invalid_reset"));
  await submitPassword();
  await waitFor(() =>
    expect(screen.getByText("תהליך האיפוס פג תוקף, התחל/י מחדש")).toBeInTheDocument(),
  );
  expect(screen.getByLabelText("כתובת אימייל")).toBeInTheDocument();
  await flush();
});
