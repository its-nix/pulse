import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch, ApiError } from "../api/client";
import type {
  PasswordResetCompleteOut,
  PasswordResetEnabled,
  PasswordResetVerifyOut,
} from "../api/types";

/** Always shown after `/password-reset/request`, success or failure alike — the endpoint is
 * enumeration-safe: it never reveals whether an account with a password exists for the address. */
const GENERIC_REQUEST_MESSAGE = "אם קיים חשבון עם סיסמה לכתובת זו, שלחנו אליה קוד לאיפוס.";
const NETWORK_ERROR_MESSAGE = "שגיאת רשת, נסה שוב.";
const CODE_INVALID_MESSAGE = "קוד שגוי או שפג תוקפו";
const PASSWORD_MISMATCH_MESSAGE = "הסיסמאות אינן תואמות";
const WEAK_PASSWORD_MESSAGE = "סיסמה חלשה מדי (לפחות 10 תווים)";
const DONE_MESSAGE = "הסיסמה עודכנה. התחבר/י עם הסיסמה החדשה.";
const MIN_PASSWORD_LENGTH = 10;

/** These send the user back to the email step — the reset token/session is no longer usable. */
const RESTART_MESSAGE = "תהליך האיפוס פג תוקף, התחל/י מחדש";
/** Shown when `/reset-password` is reached with the feature disabled (empty `SMTP_HOST`): the flow
 * can never deliver a code, so the steps are withheld entirely. */
const RESET_DISABLED_MESSAGE = "איפוס סיסמה אינו זמין";

type Step = "email" | "code" | "password" | "done";

export default function ResetPasswordPage() {
  const navigate = useNavigate();
  // `null` while the config-gate fetch is in flight; then the backend's `enabled` flag.
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [step, setStep] = useState<Step>("email");
  const [busy, setBusy] = useState(false);

  // Same config-gated pattern LoginPage/SignupPage use: `/password-reset/enabled` never 404s, and
  // `false` (or any error) means SMTP is unconfigured — withhold the flow.
  useEffect(() => {
    let cancelled = false;
    apiFetch<PasswordResetEnabled>("/api/auth/password-reset/enabled")
      .then((result) => {
        if (!cancelled) setEnabled(result.enabled);
      })
      .catch(() => {
        if (!cancelled) setEnabled(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const [email, setEmail] = useState("");
  const [emailError, setEmailError] = useState<string | null>(null);

  const [code, setCode] = useState("");
  const [codeError, setCodeError] = useState<string | null>(null);
  const [resendNotice, setResendNotice] = useState<string | null>(null);

  const [resetToken, setResetToken] = useState("");

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordError, setPasswordError] = useState<string | null>(null);

  async function requestCode(targetEmail: string) {
    return apiFetch<{ message: string }>("/api/auth/password-reset/request", {
      method: "POST",
      body: JSON.stringify({ email: targetEmail }),
    });
  }

  async function onSubmitEmail(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setEmailError(null);
    try {
      await requestCode(email);
      setStep("code");
    } catch (err) {
      if (err instanceof ApiError) {
        // The endpoint is enumeration-safe and should always 200 — but even a stray error
        // response must not stall the flow or leak anything: advance with the generic message.
        setStep("code");
      } else {
        setEmailError(NETWORK_ERROR_MESSAGE);
      }
    } finally {
      setBusy(false);
    }
  }

  async function onResendCode() {
    setBusy(true);
    setResendNotice(null);
    setCodeError(null);
    try {
      await requestCode(email);
      setResendNotice(GENERIC_REQUEST_MESSAGE);
    } catch {
      setResendNotice(GENERIC_REQUEST_MESSAGE);
    } finally {
      setBusy(false);
    }
  }

  async function onSubmitCode(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setCodeError(null);
    try {
      const result = await apiFetch<PasswordResetVerifyOut>("/api/auth/password-reset/verify", {
        method: "POST",
        body: JSON.stringify({ email, code }),
      });
      setResetToken(result.reset_token);
      setStep("password");
    } catch (err) {
      if (err instanceof ApiError) {
        setCodeError(CODE_INVALID_MESSAGE);
      } else {
        setCodeError(NETWORK_ERROR_MESSAGE);
      }
    } finally {
      setBusy(false);
    }
  }

  async function onSubmitPassword(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirmPassword) {
      setPasswordError(PASSWORD_MISMATCH_MESSAGE);
      return;
    }
    if (password.length < MIN_PASSWORD_LENGTH) {
      setPasswordError(WEAK_PASSWORD_MESSAGE);
      return;
    }
    setBusy(true);
    setPasswordError(null);
    try {
      await apiFetch<PasswordResetCompleteOut>("/api/auth/password-reset/complete", {
        method: "POST",
        body: JSON.stringify({ reset_token: resetToken, new_password: password }),
      });
      setStep("done");
      // Reset does NOT auto-login — send the user back to the login screen to sign in with the new
      // password + their existing TOTP. A brief "done" flash renders first, then we navigate.
      setTimeout(() => navigate("/"), 1200);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.detail === "weak_password") {
          setPasswordError(WEAK_PASSWORD_MESSAGE);
        } else if (err.detail === "invalid_reset") {
          // The email step (not password) is what re-renders after this reset, so the message has
          // to live in `emailError`, the state that step actually displays.
          setEmailError(RESTART_MESSAGE);
          setStep("email");
        } else {
          setPasswordError(NETWORK_ERROR_MESSAGE);
        }
      } else {
        setPasswordError(NETWORK_ERROR_MESSAGE);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-white p-4">
      <div className="w-full max-w-96 rounded-xl bg-white p-6 shadow">
        <h1 className="mb-4 text-center text-xl font-bold">איפוס סיסמה</h1>

        {enabled === null && (
          <p role="status" className="text-center text-sm text-slate-400">טוען…</p>
        )}

        {enabled === false && (
          <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
            {RESET_DISABLED_MESSAGE}
          </p>
        )}

        {enabled === true && step === "email" && (
          <form onSubmit={onSubmitEmail}>
            <label className="mb-2 block text-sm" htmlFor="reset-email">כתובת אימייל</label>
            <input
              id="reset-email"
              type="email"
              dir="ltr"
              className="mb-3 w-full rounded border p-2"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            {emailError && <p className="mb-3 text-sm text-red-600">{emailError}</p>}
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50"
            >
              שליחת קוד לאיפוס
            </button>
          </form>
        )}

        {enabled === true && step === "code" && (
          <form onSubmit={onSubmitCode}>
            <p className="mb-3 text-sm text-slate-600">{GENERIC_REQUEST_MESSAGE}</p>
            <label className="mb-2 block text-sm" htmlFor="reset-code">קוד אימות</label>
            <input
              id="reset-code"
              dir="ltr"
              inputMode="text"
              autoComplete="one-time-code"
              className="mb-3 w-full rounded border p-2"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
            {codeError && <p className="mb-3 text-sm text-red-600">{codeError}</p>}
            {resendNotice && <p className="mb-3 text-sm text-slate-600">{resendNotice}</p>}
            <button
              type="submit"
              disabled={busy}
              className="mb-2 w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50"
            >
              אימות קוד
            </button>
            <button
              type="button"
              onClick={onResendCode}
              disabled={busy}
              className="w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              שלח קוד מחדש
            </button>
          </form>
        )}

        {enabled === true && step === "password" && (
          <form onSubmit={onSubmitPassword}>
            <label className="mb-2 block text-sm" htmlFor="reset-password">סיסמה חדשה</label>
            <input
              id="reset-password"
              type="password"
              dir="ltr"
              className="mb-1 w-full rounded border p-2"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <p className="mb-3 text-xs text-slate-400">לפחות {MIN_PASSWORD_LENGTH} תווים</p>
            <label className="mb-2 block text-sm" htmlFor="reset-confirm-password">אימות סיסמה</label>
            <input
              id="reset-confirm-password"
              type="password"
              dir="ltr"
              className="mb-4 w-full rounded border p-2"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />
            {passwordError && <p className="mb-3 text-sm text-red-600">{passwordError}</p>}
            <button
              type="submit"
              disabled={busy || password !== confirmPassword || password.length === 0}
              className="w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50"
            >
              עדכון סיסמה
            </button>
          </form>
        )}

        {enabled === true && step === "done" && (
          <p className="text-center text-sm text-slate-600">{DONE_MESSAGE}</p>
        )}
      </div>
    </div>
  );
}
