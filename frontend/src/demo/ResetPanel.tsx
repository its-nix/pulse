import { useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { DemoResetResult } from "../api/types";

const WIPE_DESCRIPTION =
  "האיפוס ימחק לצמיתות: קריאות החיישנים שנוצרו בתרחישי ההדגמה, ועבור הסניפים המושפעים — את " +
  "הממצאים, ההתראות, קריאות השירות, משלוחי ההתראות, הודעות ה-Outbox וכללי ההשתקה — וכן יחזיר " +
  "את כל הספים (thresholds) בכל הסניפים לברירת המחדל.";

interface ResetPanelProps {
  onReset: () => void;
}

/** Section 5 of the demo panel: the logical demo reset (`POST /api/demo/reset`), danger-styled
 * with a required confirm dialog spelling out the wipe (Task 5 brief). */
export default function ResetPanel({ onReset }: ResetPanelProps) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<DemoResetResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  function openConfirm() {
    setConfirming(true);
    setError(null);
    setResult(null);
  }

  async function handleConfirm() {
    setBusy(true);
    setError(null);
    try {
      const r = await apiFetch<DemoResetResult>("/api/demo/reset", {
        method: "POST",
        body: JSON.stringify({}),
      });
      setResult(r);
      setConfirming(false);
      onReset();
    } catch (err) {
      if (err instanceof ApiError && err.status === 500) {
        // `ResetPhaseError`'s detail is a plain string: "demo reset failed during phase 'X': ...
        // Re-running POST /api/demo/reset (same body) is safe -- ..." (see backend/app/api/demo.py
        // reset_demo/perform_reset docstrings). Pull the phase name out for a tighter message and
        // always show the static retry hint the brief asks for.
        const match = err.detail.match(/phase '([^']+)'/);
        const phase = match ? match[1] : null;
        setError(
          (phase ? `האיפוס נכשל בשלב "${phase}". ` : "האיפוס נכשל. ") +
            "הרצה חוזרת בטוחה — ניתן ללחוץ שוב על איפוס להדגמה.",
        );
      } else if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("שגיאה באיפוס להדגמה");
      }
      setConfirming(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="איפוס להדגמה" className="space-y-3 rounded-xl border border-red-200 bg-red-50 p-4">
      <h3 className="text-sm font-semibold text-red-800">איפוס להדגמה</h3>
      <button
        type="button"
        onClick={openConfirm}
        className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700"
      >
        איפוס להדגמה
      </button>

      {confirming && (
        <div role="dialog" aria-label="אישור איפוס להדגמה" className="rounded-lg border border-red-300 bg-white p-3">
          <p className="text-sm text-slate-700">{WIPE_DESCRIPTION}</p>
          <div className="mt-3 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setConfirming(false)}
              disabled={busy}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:text-slate-900 disabled:opacity-50"
            >
              ביטול
            </button>
            <button
              type="button"
              onClick={handleConfirm}
              disabled={busy}
              className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
            >
              {busy ? "מאפס..." : "אשר איפוס"}
            </button>
          </div>
        </div>
      )}

      {error && <p className="text-xs text-red-700">{error}</p>}

      {result && (
        <ul className="space-y-0.5 text-xs text-slate-600" data-testid="reset-summary">
          <li>מאז: {result.since}{result.since_clamped ? " (הוגבל ל-7 ימים אחורה)" : ""}</li>
          <li>ריצות שהופסקו: {result.runs_completed}</li>
          <li>סניפים מושפעים: {result.branches_affected.length}</li>
          <li>קריאות חיישנים שנמחקו: {result.readings_deleted}</li>
          <li>ממצאים שנמחקו: {result.findings_deleted}</li>
          <li>התראות שנמחקו: {result.alerts_deleted}</li>
          <li>קריאות שירות שנמחקו: {result.work_orders_deleted}</li>
          <li>משלוחי התראה שנמחקו: {result.deliveries_deleted}</li>
          <li>הודעות outbox שנמחקו: {result.outbox_deleted}</li>
          <li>חוקי השתקה שנמחקו: {result.mute_rules_deleted}</li>
          <li>התאמות סף שנמחקו: {result.threshold_overrides_deleted}</li>
          <li>ספי ברירת מחדל שאופסו: {result.threshold_defaults_reset}</li>
        </ul>
      )}
    </section>
  );
}
