import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, test, vi } from "vitest";
import SignupPage from "./SignupPage";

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

async function flush(rounds = 4) {
  await act(async () => {
    for (let i = 0; i < rounds; i++) {
      await Promise.resolve();
    }
  });
}

function renderSignup() {
  return render(
    <MemoryRouter initialEntries={["/signup"]}>
      <Routes>
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/" element={<div>home-route-marker</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

const VERIFY_OUT = {
  signup_token: "raw-signup-token",
  totp_provisioning_uri: "otpauth://totp/PdM:user%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=PdM",
  totp_secret: "JBSWY3DPEHPK3PXP",
};

async function advanceToCode(email = "user@example.com") {
  apiFetchMock.mockResolvedValueOnce({ message: "generic" });
  await userEvent.type(screen.getByLabelText("כתובת אימייל"), email);
  await userEvent.click(screen.getByRole("button", { name: "שליחת קוד אימות" }));
  await screen.findByLabelText("קוד אימות");
}

async function advanceToCredentials() {
  await advanceToCode();
  apiFetchMock.mockResolvedValueOnce(VERIFY_OUT);
  await userEvent.type(screen.getByLabelText("קוד אימות"), "ABCD1234");
  await userEvent.click(screen.getByRole("button", { name: "אימות קוד" }));
  await screen.findByLabelText("סיסמה");
}

test("email step always advances to the code step with the generic message, even on a rejected email", async () => {
  apiFetchMock.mockRejectedValueOnce(new ApiError(400, "not_allowlisted"));
  renderSignup();
  await userEvent.type(screen.getByLabelText("כתובת אימייל"), "nope@example.com");
  await userEvent.click(screen.getByRole("button", { name: "שליחת קוד אימות" }));
  await waitFor(() =>
    expect(screen.getByText("אם הכתובת מאושרת, שלחנו אליה קוד אימות.")).toBeInTheDocument(),
  );
  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/auth/signup/request",
    expect.objectContaining({ method: "POST", body: JSON.stringify({ email: "nope@example.com" }) }),
  );
});

test("code step: verify success advances to the credentials step", async () => {
  renderSignup();
  await advanceToCredentials();
  expect(apiFetchMock).toHaveBeenCalledWith(
    "/api/auth/signup/verify",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ email: "user@example.com", code: "ABCD1234" }),
    }),
  );
  expect(screen.getByLabelText("אימות סיסמה")).toBeInTheDocument();
});

test("code step: a 400 verify failure shows the Hebrew invalid-code message", async () => {
  renderSignup();
  await advanceToCode();
  apiFetchMock.mockRejectedValueOnce(new ApiError(400, "invalid_code"));
  await userEvent.type(screen.getByLabelText("קוד אימות"), "WRONGCOD");
  await userEvent.click(screen.getByRole("button", { name: "אימות קוד" }));
  await waitFor(() => expect(screen.getByText("קוד שגוי או שפג תוקפו")).toBeInTheDocument());
});

test("credentials step: TOTP secret and provisioning URI render from the verify response", async () => {
  renderSignup();
  await advanceToCredentials();
  expect(screen.getByTestId("totp-secret")).toHaveTextContent("JBSWY3DPEHPK3PXP");
  expect(screen.getByText(VERIFY_OUT.totp_provisioning_uri)).toBeInTheDocument();
});

test("credentials step: password mismatch blocks submit", async () => {
  renderSignup();
  await advanceToCredentials();
  await userEvent.type(screen.getByLabelText("סיסמה"), "correcthorsebattery");
  await userEvent.type(screen.getByLabelText("אימות סיסמה"), "differentpassword");
  await userEvent.type(screen.getByLabelText("קוד אימות דו-שלבי"), "123456");
  expect(screen.getByRole("button", { name: "סיום הרשמה" })).toBeDisabled();
});

test("credentials step: posts {signup_token,password,totp_code} and navigates to / on success", async () => {
  const originalLocation = window.location;
  const stub = { href: "" };
  Object.defineProperty(window, "location", { configurable: true, writable: true, value: stub });
  try {
    renderSignup();
    await advanceToCredentials();
    apiFetchMock.mockResolvedValueOnce({ username: "user" });
    await userEvent.type(screen.getByLabelText("סיסמה"), "correcthorsebattery");
    await userEvent.type(screen.getByLabelText("אימות סיסמה"), "correcthorsebattery");
    await userEvent.type(screen.getByLabelText("קוד אימות דו-שלבי"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "סיום הרשמה" }));
    await waitFor(() =>
      expect(apiFetchMock).toHaveBeenCalledWith(
        "/api/auth/signup/complete",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            signup_token: "raw-signup-token",
            password: "correcthorsebattery",
            totp_code: "123456",
          }),
        }),
      ),
    );
    await waitFor(() => expect(stub.href).toBe("/"));
  } finally {
    Object.defineProperty(window, "location", { configurable: true, writable: true, value: originalLocation });
  }
});

async function submitCredentials(password = "correcthorsebattery") {
  await userEvent.type(screen.getByLabelText("סיסמה"), password);
  await userEvent.type(screen.getByLabelText("אימות סיסמה"), password);
  await userEvent.type(screen.getByLabelText("קוד אימות דו-שלבי"), "123456");
  await userEvent.click(screen.getByRole("button", { name: "סיום הרשמה" }));
}

test("credentials step: invalid_totp renders the mapped Hebrew message", async () => {
  renderSignup();
  await advanceToCredentials();
  apiFetchMock.mockRejectedValueOnce(new ApiError(400, "invalid_totp"));
  await submitCredentials();
  await waitFor(() => expect(screen.getByText("קוד אימות דו-שלבי שגוי")).toBeInTheDocument());
});

test("credentials step: weak_password renders the mapped Hebrew message", async () => {
  renderSignup();
  await advanceToCredentials();
  apiFetchMock.mockRejectedValueOnce(new ApiError(422, "weak_password"));
  await submitCredentials();
  await waitFor(() =>
    expect(screen.getByText("סיסמה חלשה מדי (לפחות 10 תווים)")).toBeInTheDocument(),
  );
});

test("credentials step: already_registered renders the mapped Hebrew message", async () => {
  renderSignup();
  await advanceToCredentials();
  apiFetchMock.mockRejectedValueOnce(new ApiError(409, "already_registered"));
  await submitCredentials();
  await waitFor(() => expect(screen.getByText("כבר קיים חשבון לכתובת זו")).toBeInTheDocument());
});

test("credentials step: invalid_signup sends the user back to the email step with the expiry message", async () => {
  renderSignup();
  await advanceToCredentials();
  apiFetchMock.mockRejectedValueOnce(new ApiError(400, "invalid_signup"));
  await submitCredentials();
  await waitFor(() =>
    expect(screen.getByText("תהליך ההרשמה פג תוקף, נסה/י שוב מההתחלה")).toBeInTheDocument(),
  );
  expect(screen.getByLabelText("כתובת אימייל")).toBeInTheDocument();
});

test("credentials step: not_allowlisted sends the user back to the email step", async () => {
  renderSignup();
  await advanceToCredentials();
  apiFetchMock.mockRejectedValueOnce(new ApiError(400, "not_allowlisted"));
  await submitCredentials();
  await flush();
  expect(screen.getByLabelText("כתובת אימייל")).toBeInTheDocument();
});
