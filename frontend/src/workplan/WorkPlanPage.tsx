import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type {
  AssigneeOut,
  BranchListItem,
  Discipline,
  WorkOrderListOut,
  WorkOrderOut,
  WorkOrderStatus,
  WorkOrderType,
} from "../api/types";
import { useAuth } from "../auth/AuthContext";
import ExecutionNotesDialog from "../branch/workplan/ExecutionNotesDialog";
import { isManagerRole } from "../demo/roles";

// --- shared labels (mirror WorkCard.tsx / DISCIPLINE_LABELS) -------------------

const DISCIPLINE_LABELS: Record<Discipline, string> = {
  hvac: "מיזוג אוויר",
  electrical: "חשמל ולוחות",
  ups: "UPS וגנרטור",
  plumbing: "אינסטלציה",
  lighting_building: "תאורה ומבנה",
};

const STATUS_LABEL: Record<WorkOrderStatus, string> = {
  planned: "מתוכנן",
  in_progress: "בביצוע כעת",
  done: "בוצע",
};

const STATUS_PILL_CLASS: Record<WorkOrderStatus, string> = {
  planned: "bg-slate-100 text-slate-600",
  in_progress: "bg-blue-50 text-blue-800",
  done: "bg-emerald-50 text-emerald-800",
};

const TYPE_LABEL: Record<WorkOrderType, string> = {
  preventive: "מונע",
  inspection: "בדיקה",
  ai: "יזום — חיזוי AI",
};

// The manager create-form never produces an ai order (those come from a service call on an alert).
const CREATABLE_TYPES: WorkOrderType[] = ["preventive", "inspection"];
const DISCIPLINES: Discipline[] = ["hvac", "electrical", "ups", "plumbing", "lighting_building"];

const savingsFormatter = new Intl.NumberFormat("he-IL");

/** `"15:00:00"` -> `"15:00"`. */
function formatTime(hms: string): string {
  return hms.slice(0, 5);
}

// --- role gate ----------------------------------------------------------------

function WorkPlanDenied() {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
      אין הרשאה לצפות בעמוד זה
    </div>
  );
}

/**
 * `/work-plan` — the dedicated MANAGER work-plan screen (client request): a cross-branch,
 * region-scoped work-order list with filters, plus in-place create and status-advance. National
 * and regional managers only (region scoping is enforced server-side by `region_filter`); every
 * other role gets a compact denial resolved from the auth context, mirroring `DemoPage`.
 */
export default function WorkPlanPage() {
  const { user } = useAuth();
  if (!isManagerRole(user?.role)) return <WorkPlanDenied />;
  return <WorkPlanPageContent />;
}

// --- page content -------------------------------------------------------------

interface Filters {
  status: WorkOrderStatus | "";
  branchId: number | "";
  discipline: Discipline | "";
}

function WorkPlanPageContent() {
  const [orders, setOrders] = useState<WorkOrderOut[] | null>(null);
  const [branches, setBranches] = useState<BranchListItem[]>([]);
  const [assignees, setAssignees] = useState<AssigneeOut[]>([]);
  const [filters, setFilters] = useState<Filters>({ status: "", branchId: "", discipline: "" });
  const [showCreate, setShowCreate] = useState(false);
  const [error, setError] = useState(false);

  // Same request-sequence guard the other modules use: only the newest request's response applies.
  const requestSeq = useRef(0);

  const load = useCallback(async (current: Filters) => {
    const requestId = ++requestSeq.current;
    const params = new URLSearchParams();
    if (current.status) params.set("status", current.status);
    if (current.branchId !== "") params.set("branch_id", String(current.branchId));
    if (current.discipline) params.set("discipline", current.discipline);
    const qs = params.toString();
    try {
      const result = await apiFetch<WorkOrderListOut>(`/api/work-orders${qs ? `?${qs}` : ""}`);
      if (requestId !== requestSeq.current) return;
      setOrders(result.items);
      setError(false);
    } catch {
      if (requestId !== requestSeq.current) return;
      setError(true);
    }
  }, []);

  useEffect(() => {
    load(filters);
  }, [filters, load]);

  // Branch + assignee pools for the filters/create form — loaded once, region-scoped server-side.
  useEffect(() => {
    let cancelled = false;
    apiFetch<BranchListItem[]>("/api/branches")
      .then((result) => {
        if (!cancelled) setBranches(result);
      })
      .catch(() => {
        /* selects just stay empty */
      });
    apiFetch<AssigneeOut[]>("/api/assignees")
      .then((result) => {
        if (!cancelled) setAssignees(result);
      })
      .catch(() => {
        /* assignee picker stays empty */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const refresh = useCallback(() => load(filters), [load, filters]);

  return (
    <section aria-label="תכנית עבודה" className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold">תכנית עבודה</h2>
          <p className="text-xs text-slate-500">
            ניהול עבודות על פני הסניפים — צפייה, יצירה וקידום סטטוס · מנהל בלבד
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700"
        >
          {showCreate ? "סגור טופס" : "צור עבודה"}
        </button>
      </div>

      {showCreate && (
        <CreateWorkOrderForm
          branches={branches}
          assignees={assignees}
          onCreated={() => {
            setShowCreate(false);
            refresh();
          }}
          onCancel={() => setShowCreate(false)}
        />
      )}

      <FiltersBar branches={branches} filters={filters} onChange={setFilters} />

      {error && <p className="text-xs text-orange-500">שגיאה בטעינת רשימת העבודות</p>}

      {orders === null ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          טוען עבודות...
        </div>
      ) : orders.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-sm text-slate-400">
          אין עבודות התואמות את הסינון
        </div>
      ) : (
        <WorkOrderTable orders={orders} onUpdated={refresh} />
      )}
    </section>
  );
}

// --- filters ------------------------------------------------------------------

interface FiltersBarProps {
  branches: BranchListItem[];
  filters: Filters;
  onChange: (next: Filters) => void;
}

function FiltersBar({ branches, filters, onChange }: FiltersBarProps) {
  return (
    <div className="flex flex-wrap gap-3">
      <label className="text-sm text-slate-600">
        <span className="mr-1">סטטוס</span>
        <select
          aria-label="סינון לפי סטטוס"
          value={filters.status}
          onChange={(e) => onChange({ ...filters, status: e.target.value as WorkOrderStatus | "" })}
          className="rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="">הכול</option>
          <option value="planned">מתוכנן</option>
          <option value="in_progress">בביצוע כעת</option>
          <option value="done">בוצע</option>
        </select>
      </label>
      <label className="text-sm text-slate-600">
        <span className="mr-1">סניף</span>
        <select
          aria-label="סינון לפי סניף"
          value={filters.branchId === "" ? "" : String(filters.branchId)}
          onChange={(e) =>
            onChange({ ...filters, branchId: e.target.value === "" ? "" : Number(e.target.value) })
          }
          className="rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="">הכול</option>
          {branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      <label className="text-sm text-slate-600">
        <span className="mr-1">תחום</span>
        <select
          aria-label="סינון לפי תחום"
          value={filters.discipline}
          onChange={(e) => onChange({ ...filters, discipline: e.target.value as Discipline | "" })}
          className="rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="">הכול</option>
          {DISCIPLINES.map((d) => (
            <option key={d} value={d}>
              {DISCIPLINE_LABELS[d]}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

// --- table --------------------------------------------------------------------

function WorkOrderTable({ orders, onUpdated }: { orders: WorkOrderOut[]; onUpdated: () => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] border-collapse text-right text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-xs text-slate-500">
            <th className="px-2 py-2 font-medium">סניף</th>
            <th className="px-2 py-2 font-medium">תחום</th>
            <th className="px-2 py-2 font-medium">סוג</th>
            <th className="px-2 py-2 font-medium">סטטוס</th>
            <th className="px-2 py-2 font-medium">מבצע</th>
            <th className="px-2 py-2 font-medium">חלון</th>
            <th className="px-2 py-2 font-medium">התראה</th>
            <th className="px-2 py-2 font-medium">חיסכון</th>
            <th className="px-2 py-2 font-medium">פעולה</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <WorkOrderRow key={order.id} order={order} onUpdated={onUpdated} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function WorkOrderRow({ order, onUpdated }: { order: WorkOrderOut; onUpdated: () => void }) {
  return (
    <tr data-testid={`work-order-row-${order.id}`} className="border-b border-slate-100 align-top">
      <td className="px-2 py-3 font-medium text-slate-800">{order.branch_name ?? "—"}</td>
      <td className="px-2 py-3 text-slate-700">{order.discipline_label}</td>
      <td className="px-2 py-3">
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs">{TYPE_LABEL[order.type]}</span>
      </td>
      <td className="px-2 py-3">
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_PILL_CLASS[order.status]}`}
        >
          {order.status === "in_progress" && (
            <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-blue-600" />
          )}
          {STATUS_LABEL[order.status]}
        </span>
      </td>
      <td className="px-2 py-3 text-slate-700">{order.assignee_name}</td>
      <td className="px-2 py-3 text-slate-600" dir="ltr">
        {formatTime(order.window_start)}–{formatTime(order.window_end)}
      </td>
      <td className="px-2 py-3 text-slate-600">
        {order.alert_id !== null && order.alert_title ? (
          <Link to="/situation" className="text-blue-700 hover:underline">
            {order.alert_title}
          </Link>
        ) : (
          "—"
        )}
      </td>
      <td className="px-2 py-3 text-emerald-700">
        {order.savings_ils !== null ? `₪${savingsFormatter.format(order.savings_ils)}` : "—"}
      </td>
      <td className="px-2 py-3">
        <RowStatusAction order={order} onUpdated={onUpdated} />
      </td>
    </tr>
  );
}

// --- per-row status advance (reuses the PATCH flow + ExecutionNotesDialog) -----

/**
 * Compact inline status-advance for a table row: the same `PATCH /api/work-orders/{id}` transition
 * flow `WorkCard` uses (planned → in_progress → done, with `ExecutionNotesDialog` gating the close),
 * rendered as a button rather than a full card. Only shown when the server says `can_update`.
 */
function RowStatusAction({ order, onUpdated }: { order: WorkOrderOut; onUpdated: () => void }) {
  const [showNotes, setShowNotes] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function patchStatus(body: { status: WorkOrderStatus; execution_notes?: string }) {
    setBusy(true);
    setError(null);
    try {
      await apiFetch<WorkOrderOut>(`/api/work-orders/${order.id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      setShowNotes(false);
      onUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "שגיאה בעדכון העבודה");
    } finally {
      setBusy(false);
    }
  }

  if (!order.can_update || order.status === "done") {
    return <span className="text-xs text-slate-400">—</span>;
  }

  return (
    <div>
      {order.status === "planned" && (
        <button
          type="button"
          onClick={() => patchStatus({ status: "in_progress" })}
          disabled={busy}
          className="rounded-lg bg-blue-600 px-3 py-1 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
        >
          התחל ביצוע
        </button>
      )}
      {order.status === "in_progress" && !showNotes && (
        <button
          type="button"
          onClick={() => setShowNotes(true)}
          disabled={busy}
          className="rounded-lg bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
        >
          סיים עבודה
        </button>
      )}
      {order.status === "in_progress" && showNotes && (
        <ExecutionNotesDialog
          busy={busy}
          error={error}
          onCancel={() => {
            setShowNotes(false);
            setError(null);
          }}
          onSubmit={(notes) => patchStatus({ status: "done", execution_notes: notes })}
        />
      )}
      {error && !showNotes && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </div>
  );
}

// --- create form --------------------------------------------------------------

interface CreateWorkOrderFormProps {
  branches: BranchListItem[];
  assignees: AssigneeOut[];
  onCreated: () => void;
  onCancel: () => void;
}

function CreateWorkOrderForm({ branches, assignees, onCreated, onCancel }: CreateWorkOrderFormProps) {
  const [branchId, setBranchId] = useState<number | "">("");
  const [discipline, setDiscipline] = useState<Discipline>("hvac");
  const [type, setType] = useState<WorkOrderType>("preventive");
  const [day, setDay] = useState("");
  const [windowStart, setWindowStart] = useState("09:00");
  const [windowEnd, setWindowEnd] = useState("11:00");
  const [durationMin, setDurationMin] = useState(120);
  const [assigneeId, setAssigneeId] = useState<number | "">("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedBranch = branches.find((b) => b.id === branchId);
  // Only assignees covering the chosen discipline AND the chosen branch's region can be assigned
  // (the backend 422s otherwise — this keeps the picker honest).
  const eligibleAssignees = assignees.filter(
    (a) =>
      a.disciplines.includes(discipline) &&
      (!selectedBranch || a.regions.includes(selectedBranch.region)),
  );

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (branchId === "" || assigneeId === "" || day === "") {
      setError("יש למלא סניף, יום ומבצע");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await apiFetch<WorkOrderOut>("/api/work-orders", {
        method: "POST",
        body: JSON.stringify({
          branch_id: branchId,
          day,
          discipline,
          type,
          window_start: `${windowStart}:00`,
          window_end: `${windowEnd}:00`,
          duration_est_min: durationMin,
          assignee_id: assigneeId,
        }),
      });
      onCreated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "שגיאה ביצירת העבודה");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      aria-label="יצירת עבודה"
      onSubmit={submit}
      className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2"
    >
      <label className="text-sm text-slate-700">
        סניף
        <select
          aria-label="סניף"
          value={branchId === "" ? "" : String(branchId)}
          onChange={(e) => setBranchId(e.target.value === "" ? "" : Number(e.target.value))}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="">בחר סניף</option>
          {branches.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>

      <label className="text-sm text-slate-700">
        תחום
        <select
          aria-label="תחום"
          value={discipline}
          onChange={(e) => setDiscipline(e.target.value as Discipline)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          {DISCIPLINES.map((d) => (
            <option key={d} value={d}>
              {DISCIPLINE_LABELS[d]}
            </option>
          ))}
        </select>
      </label>

      <label className="text-sm text-slate-700">
        סוג
        <select
          aria-label="סוג"
          value={type}
          onChange={(e) => setType(e.target.value as WorkOrderType)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          {CREATABLE_TYPES.map((t) => (
            <option key={t} value={t}>
              {TYPE_LABEL[t]}
            </option>
          ))}
        </select>
      </label>

      <label className="text-sm text-slate-700">
        יום
        <input
          aria-label="יום"
          type="date"
          value={day}
          onChange={(e) => setDay(e.target.value)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        />
      </label>

      <label className="text-sm text-slate-700">
        תחילת חלון
        <input
          aria-label="תחילת חלון"
          type="time"
          value={windowStart}
          onChange={(e) => setWindowStart(e.target.value)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        />
      </label>

      <label className="text-sm text-slate-700">
        סיום חלון
        <input
          aria-label="סיום חלון"
          type="time"
          value={windowEnd}
          onChange={(e) => setWindowEnd(e.target.value)}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        />
      </label>

      <label className="text-sm text-slate-700">
        משך משוער (דק')
        <input
          aria-label="משך משוער"
          type="number"
          min={1}
          value={durationMin}
          onChange={(e) => setDurationMin(Number(e.target.value))}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        />
      </label>

      <label className="text-sm text-slate-700">
        מבצע
        <select
          aria-label="מבצע"
          value={assigneeId === "" ? "" : String(assigneeId)}
          onChange={(e) => setAssigneeId(e.target.value === "" ? "" : Number(e.target.value))}
          className="mt-1 w-full rounded-lg border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="">בחר מבצע</option>
          {eligibleAssignees.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
      </label>

      {error && <p className="text-xs text-red-600 sm:col-span-2">{error}</p>}

      <div className="flex justify-end gap-2 sm:col-span-2">
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          ביטול
        </button>
        <button
          type="submit"
          disabled={busy}
          className="rounded-lg bg-red-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
        >
          צור עבודה
        </button>
      </div>
    </form>
  );
}
