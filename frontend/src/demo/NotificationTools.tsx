import { useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { DemoDigestResult, DemoReleaseResult } from "../api/types";
import { demoErrorMessage } from "./errorMessages";

type ToolKey = "release" | "daily" | "weekly";

interface NotificationToolsProps {
  quietHoursActive: boolean;
}

/** Section 4 of the demo panel: quiet-hours status + on-demand digest/release tools (P6 mandates
 * b/c — crons don't retro-fire under warp, so the presenter needs manual triggers). */
export default function NotificationTools({ quietHoursActive }: NotificationToolsProps) {
  const [busy, setBusy] = useState<ToolKey | null>(null);
  const [result, setResult] = useState<{ tool: ToolKey; message: string } | null>(null);
  const [error, setError] = useState<{ tool: ToolKey; message: string } | null>(null);

  async function run(tool: ToolKey, path: string, format: (n: number) => string) {
    setBusy(tool);
    setError(null);
    setResult(null);
    try {
      const r = await apiFetch<DemoDigestResult | DemoReleaseResult>(path, { method: "POST" });
      const n = "sent" in r ? r.sent : r.released;
      setResult({ tool, message: format(n) });
    } catch (err) {
      setError({ tool, message: err instanceof ApiError ? demoErrorMessage(err) : "שגיאה בהרצת הפעולה" });
    } finally {
      setBusy(null);
    }
  }

  return (
    <section aria-label="כלי התראות" className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-semibold text-slate-700">כלי התראות</h3>

      <span
        className={`inline-block rounded-full px-3 py-1 text-xs font-medium ${
          quietHoursActive ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-slate-500"
        }`}
      >
        {quietHoursActive ? "שעות שקטות פעילות" : "מחוץ לשעות שקטות"}
      </span>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => run("release", "/api/demo/release-quiet-hours", (n) => `שוחררו ${n}`)}
          disabled={busy === "release"}
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          {busy === "release" ? "משחרר..." : "שחרר תור התראות"}
        </button>
        <button
          type="button"
          onClick={() => run("daily", "/api/demo/digest/daily", (n) => `נשלחו ${n}`)}
          disabled={busy === "daily"}
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          {busy === "daily" ? "מריץ..." : "הרץ תקציר יומי"}
        </button>
        <button
          type="button"
          onClick={() => run("weekly", "/api/demo/digest/weekly", (n) => `נשלחו ${n}`)}
          disabled={busy === "weekly"}
          className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          {busy === "weekly" ? "מריץ..." : "הרץ תקציר שבועי"}
        </button>
      </div>

      {result && <p className="text-xs text-emerald-700">{result.message}</p>}
      {error && <p className="text-xs text-red-600">{error.message}</p>}
    </section>
  );
}
