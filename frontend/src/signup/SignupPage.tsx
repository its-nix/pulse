import { useEffect, useState } from "react";
import { apiFetch, ApiError } from "../api/client";
import type { SignupCompleteOut, SignupEnabled, SignupRequestOut, SignupVerifyOut } from "../api/types";

/** Always shown after `/signup/request`, success or failure alike — the endpoint is
 * enumeration-safe (Plan 12 §Global Constraints): it never reveals allowlist membership. */
const GENERIC_REQUEST_MESSAGE = "אם הכתובת מאושרת, שלחנו אליה קוד אימות.";
const NETWORK_ERROR_MESSAGE = "שגיאת רשת, נסה שוב.";
const CODE_INVALID_MESSAGE = "קוד שגוי או שפג תוקפו";
const PASSWORD_MISMATCH_MESSAGE = "הסיסמאות אינן תואמות";
const WEAK_PASSWORD_MESSAGE = "סיסמה חלשה מדי (לפחות 10 תווים)";
const MIN_PASSWORD_LENGTH = 10;

/** `POST /api/auth/signup/complete`'s mapped Hebrew errors (Plan 12 Task 4), keyed by the
 * response's `detail` string (`app/api/signup.py`'s error bodies, verbatim). */
const COMPLETE_ERROR_MESSAGES: Record<string, string> = {
  invalid_totp: "קוד אימות דו-שלבי שגוי",
  weak_password: WEAK_PASSWORD_MESSAGE,
  already_registered: "כבר קיים חשבון לכתובת זו",
};
/** These two send the user back to the email step — the signup session/token is no longer usable. */
const RESTART_ERROR_DETAILS = new Set(["invalid_signup", "not_allowlisted"]);
const RESTART_MESSAGE = "תהליך ההרשמה פג תוקף, נסה/י שוב מההתחלה";
/** Shown when `/signup` is reached with the feature disabled (empty `SMTP_HOST`): the flow can
 * never deliver a code, so the steps are withheld entirely (Plan 12 Task 4). */
const SIGNUP_DISABLED_MESSAGE = "ההרשמה אינה זמינה";

type Step = "email" | "code" | "credentials" | "done";

export default function SignupPage() {
  // `null` while the config-gate fetch is in flight; then the backend's `enabled` flag.
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [step, setStep] = useState<Step>("email");
  const [busy, setBusy] = useState(false);

  // Same config-gated pattern LoginPage uses for its Google/signup gates: `/signup/enabled` never
  // 404s, and `false` (or any error) means SMTP is unconfigured — withhold the flow (Plan 12 Task 4).
  useEffect(() => {
    let cancelled = false;
    apiFetch<SignupEnabled>("/api/auth/signup/enabled")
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

  const [signupToken, setSignupToken] = useState("");
  const [provisioningUri, setProvisioningUri] = useState("");
  const [totpSecret, setTotpSecret] = useState("");
  const [copied, setCopied] = useState(false);

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [credError, setCredError] = useState<string | null>(null);

  async function requestCode(targetEmail: string) {
    return apiFetch<SignupRequestOut>("/api/auth/signup/request", {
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
      const result = await apiFetch<SignupVerifyOut>("/api/auth/signup/verify", {
        method: "POST",
        body: JSON.stringify({ email, code }),
      });
      setSignupToken(result.signup_token);
      setProvisioningUri(result.totp_provisioning_uri);
      setTotpSecret(result.totp_secret);
      setStep("credentials");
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

  async function onSubmitCredentials(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirmPassword) {
      setCredError(PASSWORD_MISMATCH_MESSAGE);
      return;
    }
    if (password.length < MIN_PASSWORD_LENGTH) {
      setCredError(WEAK_PASSWORD_MESSAGE);
      return;
    }
    setBusy(true);
    setCredError(null);
    try {
      await apiFetch<SignupCompleteOut>("/api/auth/signup/complete", {
        method: "POST",
        body: JSON.stringify({ signup_token: signupToken, password, totp_code: totpCode }),
      });
      setStep("done");
      // `/signup/complete` already set the `pdm_session` cookie; a full reload lets
      // `AuthProvider`'s mount-time `/api/me` fetch (the app's usual auth bootstrap) pick it up,
      // the same way the Google OAuth callback's full-page redirect does.
      window.location.href = "/";
    } catch (err) {
      if (err instanceof ApiError) {
        if (RESTART_ERROR_DETAILS.has(err.detail)) {
          // The email step (not credentials) is what re-renders after this reset, so the
          // message has to live in `emailError`, the state that step actually displays.
          setEmailError(RESTART_MESSAGE);
          setStep("email");
        } else {
          setCredError(COMPLETE_ERROR_MESSAGES[err.detail] ?? NETWORK_ERROR_MESSAGE);
        }
      } else {
        setCredError(NETWORK_ERROR_MESSAGE);
      }
    } finally {
      setBusy(false);
    }
  }

  async function onCopySecret() {
    try {
      await navigator.clipboard.writeText(totpSecret);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard API unavailable — the secret is still visible to copy by hand */
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-white p-4">
      <div className="w-full max-w-96 rounded-xl bg-white p-6 shadow">
        <h1 className="mb-4 text-center text-xl font-bold">הרשמה</h1>

        {enabled === null && (
          <p role="status" className="text-center text-sm text-slate-400">טוען…</p>
        )}

        {enabled === false && (
          <p className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
            {SIGNUP_DISABLED_MESSAGE}
          </p>
        )}

        {enabled === true && step === "email" && (
          <form onSubmit={onSubmitEmail}>
            <label className="mb-2 block text-sm" htmlFor="signup-email">כתובת אימייל</label>
            <input
              id="signup-email"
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
              שליחת קוד אימות
            </button>
          </form>
        )}

        {enabled === true && step === "code" && (
          <form onSubmit={onSubmitCode}>
            <p className="mb-3 text-sm text-slate-600">{GENERIC_REQUEST_MESSAGE}</p>
            <label className="mb-2 block text-sm" htmlFor="signup-code">קוד אימות</label>
            <input
              id="signup-code"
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

        {enabled === true && step === "credentials" && (
          <form onSubmit={onSubmitCredentials}>
            <label className="mb-2 block text-sm" htmlFor="signup-password">סיסמה</label>
            <input
              id="signup-password"
              type="password"
              dir="ltr"
              className="mb-1 w-full rounded border p-2"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <p className="mb-3 text-xs text-slate-400">לפחות {MIN_PASSWORD_LENGTH} תווים</p>
            <label className="mb-2 block text-sm" htmlFor="signup-confirm-password">אימות סיסמה</label>
            <input
              id="signup-confirm-password"
              type="password"
              dir="ltr"
              className="mb-4 w-full rounded border p-2"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
            />

            <div className="mb-4 rounded border border-slate-200 bg-slate-50 p-3">
              <p className="mb-2 text-sm font-medium">הגדרת אימות דו-שלבי (TOTP)</p>
              <p className="mb-2 text-xs text-slate-600">
                הוסיפו את הקוד הבא ידנית באפליקציית האימות (כגון Google Authenticator), או השתמשו
                בקישור המלא למטה אם האפליקציה תומכת בהוספה מקישור.
              </p>
              <div className="mb-2 flex items-center gap-2">
                <code
                  data-testid="totp-secret"
                  dir="ltr"
                  className="min-w-0 flex-1 break-all rounded border bg-white p-2 font-mono text-sm"
                >
                  {totpSecret}
                </code>
                <button
                  type="button"
                  onClick={onCopySecret}
                  className="rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700 hover:bg-slate-100"
                >
                  {copied ? "הועתק" : "העתק"}
                </button>
              </div>
              <p dir="ltr" className="break-all text-[10px] text-slate-400">
                {provisioningUri}
              </p>
            </div>

            <label className="mb-2 block text-sm" htmlFor="signup-totp">קוד אימות דו-שלבי</label>
            <input
              id="signup-totp"
              inputMode="numeric"
              autoComplete="one-time-code"
              dir="ltr"
              className="mb-4 w-full rounded border p-2"
              value={totpCode}
              onChange={(e) => setTotpCode(e.target.value)}
              required
            />
            {credError && <p className="mb-3 text-sm text-red-600">{credError}</p>}
            <button
              type="submit"
              disabled={busy || password !== confirmPassword || password.length === 0}
              className="w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50"
            >
              סיום הרשמה
            </button>
          </form>
        )}

        {enabled === true && step === "done" && (
          <p className="text-center text-sm text-slate-600">ההרשמה הושלמה, מעביר…</p>
        )}
      </div>
    </div>
  );
}
