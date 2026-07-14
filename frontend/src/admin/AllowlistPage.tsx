import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { AllowlistCreateBody, AllowlistEntry, AllowlistRole } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { NATIONAL_MANAGER_ROLE } from "../demo/roles";

const ROLE_OPTIONS: { value: AllowlistRole; label: string }[] = [
  { value: "national_manager", label: "מנהל ארצי" },
  { value: "regional_manager", label: "מנהל אזורי" },
  { value: "technician", label: "טכנאי" },
  { value: "executive", label: "הנהלה" },
];

// Mirrors `backend/app/models/fleet.py`'s `Region` StrEnum verbatim — its member *values* are
// already the Hebrew names (`NORTH = "צפון"` etc.), so the option's value doubles as its label.
const REGIONS = ["צפון", "מרכז", "שפלה ודרום", "ירושלים"];

const dateFormatter = new Intl.DateTimeFormat("he-IL", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "Asia/Jerusalem",
});

/** Maps `backend/app/api/allowlist.py`'s `detail` error codes to the Hebrew strings the brief
 * asks for. Falls back to the raw detail (better than nothing) for any code not in this map. */
const ERROR_MESSAGES_HE: Record<string, string> = {
  invalid_email: "כתובת מייל לא תקינה",
  region_required: "יש לבחור אזור",
  invalid_region: "אזור לא תקין",
  region_not_allowed_for_role: "לא ניתן לבחור אזור עבור תפקיד זה",
  already_allowlisted: "כתובת המייל כבר מאושרת",
  not_found: "הרשומה לא נמצאה",
  already_revoked: "הגישה כבר בוטלה",
};

function errorMessageHe(err: unknown): string {
  if (err instanceof ApiError) return ERROR_MESSAGES_HE[err.detail] ?? err.detail;
  return "שגיאה בלתי צפויה";
}

function AllowlistDenied() {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
      אין הרשאה לצפות בעמוד זה
    </div>
  );
}

function AddEntryForm({ onAdded }: { onAdded: (entry: AllowlistEntry) => void }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<AllowlistRole>("technician");
  const [region, setRegion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // `region_filter` (`backend/app/api/rbac.py`) scopes BOTH regional_manager and technician by
  // `User.region` — a region-less technician fails closed to zero visible branches and gets no
  // alert notifications (`app/notify/engine.py`), so the region select is required for both roles,
  // not just regional_manager. See `backend/app/api/allowlist.py`'s module docstring.
  const isRegional = role === "regional_manager" || role === "technician";

  function onRoleChange(next: AllowlistRole) {
    setRole(next);
    // Region only applies to regional_manager/technician — drop any lingering selection when
    // switching to national_manager/executive so switching back and forth never carries a stale
    // value that silently reappears in the submitted body.
    if (next !== "regional_manager" && next !== "technician") setRegion("");
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const body: AllowlistCreateBody = {
        email: email.trim(),
        role,
        region: isRegional ? region : null,
      };
      const entry = await apiFetch<AllowlistEntry>("/api/allowlist", {
        method: "POST",
        body: JSON.stringify(body),
      });
      onAdded(entry);
      setEmail("");
      setRole("technician");
      setRegion("");
    } catch (err) {
      setError(errorMessageHe(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-3 rounded-xl border border-slate-200 p-4">
      <h3 className="text-sm font-semibold text-slate-700">הוספת כתובת מייל מאושרת</h3>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="allowlist-email" className="mb-1 block text-xs text-slate-500">
            כתובת מייל
          </label>
          <input
            id="allowlist-email"
            // Deliberately `type="text"`, not `type="email"`: HTML5's built-in email-format
            // validation would silently block form submission (and the onSubmit handler) for an
            // invalid address in a real browser/jsdom, which is exactly the case the 422
            // `invalid_email` server response is meant to surface as an inline Hebrew message.
            type="text"
            dir="ltr"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-64 rounded border p-2 text-sm"
          />
        </div>
        <div>
          <label htmlFor="allowlist-role" className="mb-1 block text-xs text-slate-500">
            תפקיד
          </label>
          <select
            id="allowlist-role"
            value={role}
            onChange={(e) => onRoleChange(e.target.value as AllowlistRole)}
            className="rounded border p-2 text-sm"
          >
            {ROLE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        {isRegional && (
          <div>
            <label htmlFor="allowlist-region" className="mb-1 block text-xs text-slate-500">
              אזור
            </label>
            <select
              id="allowlist-region"
              required
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              className="rounded border p-2 text-sm"
            >
              <option value="">בחר אזור</option>
              {REGIONS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
        )}
        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          הוספה
        </button>
      </div>
      {error && <p className="text-xs text-red-600">{error}</p>}
    </form>
  );
}

function AllowlistRow({
  entry,
  onRevoked,
}: {
  entry: AllowlistEntry;
  onRevoked: (updated: AllowlistEntry) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Deliberately NOT window.confirm — blocked in the test environment and forbidden generally.
  // Instead a small inline "בטל גישה?" -> אישור/ביטול state on the row itself.
  async function doRevoke() {
    setBusy(true);
    setError(null);
    try {
      const updated = await apiFetch<AllowlistEntry>(`/api/allowlist/${entry.id}`, {
        method: "DELETE",
      });
      onRevoked(updated);
      setConfirming(false);
    } catch (err) {
      setError(errorMessageHe(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr className="border-b border-slate-100 text-sm">
      <td className="p-2" dir="ltr">
        {entry.email}
      </td>
      <td className="p-2">{entry.role_label_he}</td>
      <td className="p-2">{entry.region ?? "—"}</td>
      <td className="p-2">{entry.added_by_username ?? "—"}</td>
      <td className="p-2">
        {entry.active ? (
          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-800">
            פעיל
          </span>
        ) : (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500">
            בוטל
          </span>
        )}
      </td>
      <td className="p-2 text-xs text-slate-500">{dateFormatter.format(new Date(entry.added_at))}</td>
      <td className="p-2">
        {entry.active &&
          (confirming ? (
            <span className="flex items-center gap-2">
              <span className="text-xs text-slate-500">בטל גישה?</span>
              <button
                type="button"
                disabled={busy}
                onClick={doRevoke}
                className="rounded border border-red-300 px-2 py-1 text-xs text-red-700 disabled:opacity-50"
              >
                אישור
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirming(false)}
                className="rounded border border-slate-200 px-2 py-1 text-xs text-slate-600 disabled:opacity-50"
              >
                ביטול
              </button>
            </span>
          ) : (
            <button
              type="button"
              onClick={() => setConfirming(true)}
              className="rounded border border-red-200 px-2 py-1 text-xs text-red-700 hover:bg-red-50"
            >
              ביטול גישה
            </button>
          ))}
        {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
      </td>
    </tr>
  );
}

/**
 * The allowlist admin's authenticated content — split out from `AllowlistPage` so the role check
 * above it can early-return `AllowlistDenied` without conditionally calling hooks, same pattern
 * `demo/DemoPage.tsx`'s `DemoPageContent` split uses.
 */
function AllowlistPageContent() {
  const [entries, setEntries] = useState<AllowlistEntry[]>([]);
  const [loadError, setLoadError] = useState(false);

  // Guards against an out-of-order response landing after a newer one (or after unmount) — same
  // request-sequence pattern `demo/DemoPage.tsx`'s `refresh()` uses.
  const requestSeq = useRef(0);

  const refresh = useCallback(async () => {
    const requestId = ++requestSeq.current;
    try {
      const result = await apiFetch<AllowlistEntry[]>("/api/allowlist");
      if (requestId !== requestSeq.current) return;
      setEntries(result);
      setLoadError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      setLoadError(true);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // `POST /api/allowlist` can reactivate a previously-revoked row in place (same id, see
  // `backend/app/api/allowlist.py`'s docstring) — dedupe by id rather than blindly prepending.
  function handleAdded(entry: AllowlistEntry) {
    setEntries((prev) => [entry, ...prev.filter((e) => e.id !== entry.id)]);
  }

  function handleRevoked(updated: AllowlistEntry) {
    setEntries((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-bold">ניהול הרשאות</h2>
        <p className="text-xs text-slate-500">
          כתובות מייל מאושרות להתחברות עם Google — מנהל ארצי בלבד
        </p>
      </div>

      {loadError && <p className="text-xs text-orange-500">שגיאת רענון</p>}

      <AddEntryForm onAdded={handleAdded} />

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-right">
          <thead>
            <tr className="border-b border-slate-200 text-xs text-slate-500">
              <th className="p-2 font-medium">מייל</th>
              <th className="p-2 font-medium">תפקיד</th>
              <th className="p-2 font-medium">אזור</th>
              <th className="p-2 font-medium">נוסף על ידי</th>
              <th className="p-2 font-medium">סטטוס</th>
              <th className="p-2 font-medium">נוסף בתאריך</th>
              <th className="p-2 font-medium" />
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <AllowlistRow key={entry.id} entry={entry} onRevoked={handleRevoked} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** `/admin/allowlist` (Plan 11 Task 6): national-manager-only, reached via the header's "ניהול
 * הרשאות" link (`shell/Header.tsx`), same national-only gate pattern as `demo/DemoPage.tsx`. */
export default function AllowlistPage() {
  const { user } = useAuth();
  if (user?.role !== NATIONAL_MANAGER_ROLE) return <AllowlistDenied />;
  return <AllowlistPageContent />;
}
