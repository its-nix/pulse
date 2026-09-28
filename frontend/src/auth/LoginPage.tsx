import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiFetch, ApiError } from "../api/client";
import auniteLogo from "../assets/aunite-logo.png";
import type { GoogleEnabledResponse, PasswordResetEnabled, SignupEnabled } from "../api/types";
import { useBranding } from "../branding/BrandingContext";
import { useAuth, type PublicDemoStatus } from "./AuthContext";

/** Hebrew messages for `?auth_error=` landings from the Google OAuth callback (Plan 11 Task 3). */
const AUTH_ERROR_MESSAGES: Record<string, string> = {
  denied: "כתובת המייל אינה מאושרת לגישה. פנה למנהל המערכת.",
  oidc: "ההתחברות ל‑Google נכשלה. נסה שוב.",
};

function GoogleIcon() {
  return (
    <svg viewBox="0 0 48 48" className="h-4 w-4" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M45.12 24.5c0-1.56-.14-3.06-.4-4.5H24v8.51h11.84c-.51 2.75-2.06 5.08-4.39 6.64v5.52h7.11c4.16-3.83 6.56-9.47 6.56-16.17z"
      />
      <path
        fill="#34A853"
        d="M24 46c5.94 0 10.92-1.97 14.56-5.33l-7.11-5.52c-1.97 1.32-4.49 2.1-7.45 2.1-5.73 0-10.58-3.87-12.31-9.07H4.34v5.7C7.96 41.07 15.4 46 24 46z"
      />
      <path
        fill="#FBBC05"
        d="M11.69 28.18A13.98 13.98 0 0 1 10.94 24c0-1.45.25-2.86.7-4.18v-5.7H4.34A21.98 21.98 0 0 0 2 24c0 3.55.85 6.91 2.34 9.88z"
      />
      <path
        fill="#EA4335"
        d="M24 10.75c3.23 0 6.13 1.11 8.41 3.29l6.31-6.31C34.91 4.18 29.93 2 24 2 15.4 2 7.96 6.93 4.34 14.12l7.35 5.7c1.73-5.2 6.58-9.07 12.31-9.07z"
      />
    </svg>
  );
}

export default function LoginPage() {
  const { login, demoLogin } = useAuth();
  const { branding } = useBranding();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [googleEnabled, setGoogleEnabled] = useState(false);
  const [signupEnabled, setSignupEnabled] = useState(false);
  const [resetEnabled, setResetEnabled] = useState(false);
  const [publicDemo, setPublicDemo] = useState(false);
  const [authErrorMessage, setAuthErrorMessage] = useState<string | null>(null);

  // Optional-feature pattern (same as push/VAPID): the button only renders when the backend has
  // a Google OAuth client configured. `/api/auth/google/enabled` never 404s (Plan 11 Task 3).
  useEffect(() => {
    let cancelled = false;
    apiFetch<GoogleEnabledResponse>("/api/auth/google/enabled")
      .then((result) => {
        if (!cancelled) setGoogleEnabled(result.enabled);
      })
      .catch(() => {
        if (!cancelled) setGoogleEnabled(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Same config-gated pattern, independent of the Google gate: the "הרשמה" button only renders
  // when the backend has SMTP configured (`SMTP_HOST` non-empty), see `/api/auth/signup/enabled`
  // (Plan 12 Task 2/4).
  useEffect(() => {
    let cancelled = false;
    apiFetch<SignupEnabled>("/api/auth/signup/enabled")
      .then((result) => {
        if (!cancelled) setSignupEnabled(result.enabled);
      })
      .catch(() => {
        if (!cancelled) setSignupEnabled(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Same config-gated pattern, independent of the gates above: the "שכחתי סיסמה?" link only
  // renders when the backend has SMTP configured (`SMTP_HOST` non-empty), see
  // `/api/auth/password-reset/enabled`.
  useEffect(() => {
    let cancelled = false;
    apiFetch<PasswordResetEnabled>("/api/auth/password-reset/enabled")
      .then((result) => {
        if (!cancelled) setResetEnabled(result.enabled);
      })
      .catch(() => {
        if (!cancelled) setResetEnabled(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Public demo instance only (backend PUBLIC_DEMO=true): a visitor who logged out gets a
  // one-click way back in as the read-only demo account.
  useEffect(() => {
    let cancelled = false;
    apiFetch<PublicDemoStatus>("/api/public-demo")
      .then((result) => {
        if (!cancelled) setPublicDemo(result.enabled);
      })
      .catch(() => {
        if (!cancelled) setPublicDemo(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onDemoLogin() {
    setBusy(true);
    setError(null);
    try {
      await demoLogin();
    } catch {
      setError("כניסת ההדגמה אינה זמינה כרגע");
    } finally {
      setBusy(false);
    }
  }

  // The OAuth callback (Plan 11 Task 3) redirects failures back here as `/?auth_error=denied|oidc`.
  // Surface the Hebrew message once, then strip the param so a refresh doesn't re-show it.
  useEffect(() => {
    const authError = searchParams.get("auth_error");
    if (!authError) return;
    const message = AUTH_ERROR_MESSAGES[authError];
    if (message) setAuthErrorMessage(message);
    const next = new URLSearchParams(searchParams);
    next.delete("auth_error");
    setSearchParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once on landing, not per param change
  }, []);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password, totp);
    } catch (err) {
      if (err instanceof ApiError && err.status === 423) {
        setError("החשבון נעול זמנית");
      } else {
        setError("פרטי התחברות שגויים");
      }
    } finally {
      setBusy(false);
    }
  }

  function onGoogleLogin() {
    // Full-page navigation, not apiFetch: this is a browser redirect flow through Google, and the
    // callback needs the whole window (it sets the pdm_session cookie and lands back on `/`).
    window.location.href = "/api/auth/google/start";
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-white p-4">
      <div className="w-80 rounded-xl bg-white p-6 shadow">
        {authErrorMessage && (
          <p className="mb-4 rounded border border-red-200 bg-red-50 p-2 text-center text-sm text-red-700">
            {authErrorMessage}
          </p>
        )}
        <form onSubmit={onSubmit}>
          {branding.partner_logo && (
            <img
              src={auniteLogo}
              alt="A.Unite Consulting"
              className="mx-auto mb-3 h-20 w-auto"
            />
          )}
          <h1 className="text-center text-xl font-bold">{branding.product_name}</h1>
          <p className="mb-4 mt-1 text-center text-sm text-slate-500">
            ניטור חכם של מערכות הסניף — {branding.org_name}
          </p>
          {branding.data_notice && (
            <p
              role="note"
              className="mb-4 rounded border border-amber-200 bg-amber-50 p-2 text-center text-xs text-amber-900"
            >
              {branding.data_notice}
            </p>
          )}
          <label className="mb-2 block text-sm" htmlFor="username">אימייל</label>
          <input id="username" type="email" autoComplete="email" placeholder="name@example.com"
                 className="mb-3 w-full rounded border p-2" dir="ltr"
                 value={username} onChange={(e) => setUsername(e.target.value)} />
          <label className="mb-2 block text-sm" htmlFor="password">סיסמה</label>
          <input id="password" type="password" className="mb-3 w-full rounded border p-2" dir="ltr"
                 value={password} onChange={(e) => setPassword(e.target.value)} />
          <label className="mb-2 block text-sm" htmlFor="totp">קוד אימות</label>
          <input id="totp" inputMode="numeric" autoComplete="one-time-code" dir="ltr"
                 className="mb-4 w-full rounded border p-2"
                 value={totp} onChange={(e) => setTotp(e.target.value)} />
          {error && <p className="mb-3 text-sm text-red-600">{error}</p>}
          <button type="submit" disabled={busy}
                  className="w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50">
            התחברות
          </button>
          {publicDemo && (
            <button type="button" onClick={onDemoLogin} disabled={busy}
                    className="mt-3 w-full rounded border border-blue-700 p-2 text-blue-700 disabled:opacity-50">
              כניסה להדגמה
            </button>
          )}
          {resetEnabled && (
            <div className="mt-3 text-center">
              <button
                type="button"
                onClick={() => navigate("/reset-password")}
                className="text-sm text-blue-700 hover:underline"
              >
                שכחתי סיסמה?
              </button>
            </div>
          )}
        </form>
        {googleEnabled && (
          <>
            <div className="my-4 flex items-center gap-3">
              <div className="h-px flex-1 bg-slate-200" />
              <span className="text-xs text-slate-400">או</span>
              <div className="h-px flex-1 bg-slate-200" />
            </div>
            <button
              type="button"
              onClick={onGoogleLogin}
              className="flex w-full items-center justify-center gap-2 rounded border border-slate-300 bg-white p-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <GoogleIcon />
              התחבר עם Google
            </button>
          </>
        )}
        {signupEnabled && (
          <button
            type="button"
            onClick={() => navigate("/signup")}
            className="mt-3 w-full rounded border border-slate-300 bg-white p-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            הרשמה
          </button>
        )}
      </div>
    </div>
  );
}
