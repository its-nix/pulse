import { useState } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "./AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100">
      <form onSubmit={onSubmit} className="w-80 rounded-xl bg-white p-6 shadow">
        <h1 className="mb-4 text-center text-xl font-bold">אחזקה חזויה</h1>
        <label className="mb-2 block text-sm" htmlFor="username">שם משתמש</label>
        <input id="username" className="mb-3 w-full rounded border p-2" dir="ltr"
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
      </form>
    </div>
  );
}
