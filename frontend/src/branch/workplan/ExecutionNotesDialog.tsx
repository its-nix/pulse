import { useState } from "react";

interface ExecutionNotesDialogProps {
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onSubmit: (notes: string) => void | Promise<void>;
}

/**
 * PRD §4.3 technician "סיים עבודה" flow: closing a work order requires non-empty execution
 * notes (enforced here client-side via the disabled submit button, and again server-side —
 * `PATCH /api/work-orders/{id}` 422s `execution_notes_required` on an empty/whitespace body).
 */
export default function ExecutionNotesDialog({ busy, error, onCancel, onSubmit }: ExecutionNotesDialogProps) {
  const [notes, setNotes] = useState("");
  const trimmed = notes.trim();

  return (
    <div role="dialog" aria-label="תיעוד ביצוע" className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
      <label htmlFor="execution-notes" className="text-sm font-medium text-slate-700">
        תיעוד ביצוע
      </label>
      <textarea
        id="execution-notes"
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        rows={3}
        className="mt-1 w-full rounded-lg border border-slate-300 p-2 text-sm"
        placeholder="תיאור הפעולות שבוצעו..."
      />
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
      <div className="mt-2 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:text-slate-900 disabled:opacity-50"
        >
          ביטול
        </button>
        <button
          type="button"
          onClick={() => onSubmit(trimmed)}
          disabled={busy || trimmed.length === 0}
          className="rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
        >
          שמור וסיים
        </button>
      </div>
    </div>
  );
}
