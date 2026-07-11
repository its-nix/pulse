import { useEffect, useMemo, useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { BranchListItem, BranchPoint, DemoRun, DemoStorylineCatalogEntry } from "../api/types";
import { demoErrorMessage } from "./errorMessages";

const WARP_PRESETS = [500, 2016, 5000] as const;
const DEFAULT_WARP = 2016;
const MIN_WARP = 1;
const MAX_WARP = 10000;

type WarpChoice = (typeof WARP_PRESETS)[number] | "custom";

interface EquipmentOption {
  /** `undefined` until `BranchPointOut` gains an `equipment_id` field — see `api/types.ts`'s
   * `BranchPoint.equipment_id` doc comment and `task-5-report.md`. */
  id: number | undefined;
  label: string;
}

interface TriggerScenarioFormProps {
  branches: BranchListItem[];
  /** The storyline catalog fetched from `GET /api/demo/storylines` (Plan 8 Task 6) — the
   * `gateway_outage` entry is filtered out below, it has its own dedicated section
   * (`OutagePanel.tsx`), same as the old hand-kept `storylines.ts` excluded it via
   * `Exclude<DemoStorylineKey, "gateway_outage">`. */
  storylines: DemoStorylineCatalogEntry[];
  /** Called with the newly created run after a successful trigger, so the parent can refresh. */
  onTriggered: (run: DemoRun) => void;
}

/** Section 1 of the demo panel (Plan 7 Task 5 brief): storyline + branch + equipment + warp
 * factor, "הפעל תרחיש" -> `POST /api/demo/scenarios`. */
export default function TriggerScenarioForm({ branches, storylines, onTriggered }: TriggerScenarioFormProps) {
  const triggerableStorylines = useMemo(
    () => storylines.filter((s) => !s.is_outage),
    [storylines],
  );
  const [storylineKey, setStorylineKey] = useState<string>("");
  const [branchId, setBranchId] = useState<number | "">("");
  const [points, setPoints] = useState<BranchPoint[] | null>(null);
  const [equipmentLabel, setEquipmentLabel] = useState("");
  const [warpChoice, setWarpChoice] = useState<WarpChoice>(DEFAULT_WARP);
  const [customWarp, setCustomWarp] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const storyline = triggerableStorylines.find((s) => s.key === storylineKey) ?? null;

  // Default to the first storyline once the catalog arrives (fetched asynchronously in the parent).
  useEffect(() => {
    if (storylineKey === "" && triggerableStorylines.length > 0) {
      setStorylineKey(triggerableStorylines[0].key);
    }
  }, [triggerableStorylines, storylineKey]);

  // Default to the first branch once the list arrives (branches load asynchronously in the parent).
  useEffect(() => {
    if (branchId === "" && branches.length > 0) setBranchId(branches[0].id);
  }, [branches, branchId]);

  // Equipment candidates depend on the selected branch — refetch its points whenever it changes.
  useEffect(() => {
    if (branchId === "") {
      setPoints(null);
      return;
    }
    let cancelled = false;
    apiFetch<BranchPoint[]>(`/api/branches/${branchId}/points`)
      .then((result) => {
        if (!cancelled) setPoints(result);
      })
      .catch(() => {
        if (!cancelled) setPoints([]);
      });
    return () => {
      cancelled = true;
    };
  }, [branchId]);

  // Filtered by the selected storyline's system, deduplicated by equipment_label (a branch's
  // points list has one row per monitored parameter, so one piece of equipment with several
  // parameters — e.g. a comms room's temp+humidity — would otherwise appear more than once).
  const equipmentOptions = useMemo<EquipmentOption[]>(() => {
    if (!points || !storyline) return [];
    const seen = new Map<string, EquipmentOption>();
    for (const p of points) {
      if (p.system !== storyline.system) continue;
      if (!seen.has(p.equipment_label)) {
        seen.set(p.equipment_label, { id: p.equipment_id, label: p.equipment_label });
      }
    }
    return [...seen.values()];
  }, [points, storyline]);

  // Reset the chosen equipment whenever the candidate list changes (branch or storyline switch).
  useEffect(() => {
    setEquipmentLabel("");
  }, [equipmentOptions]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (storylineKey === "") {
      setError("יש לבחור תרחיש");
      return;
    }
    if (branchId === "") {
      setError("יש לבחור סניף");
      return;
    }
    const chosen = equipmentOptions.find((o) => o.label === equipmentLabel);
    if (!chosen) {
      setError("יש לבחור ציוד");
      return;
    }
    if (chosen.id === undefined) {
      setError("נתוני מזהה הציוד חסרים בתגובת השרת — לא ניתן להפעיל תרחיש עבור ציוד זה");
      return;
    }
    const warpFactor = warpChoice === "custom" ? Number(customWarp) : warpChoice;
    if (!Number.isFinite(warpFactor) || warpFactor < MIN_WARP || warpFactor > MAX_WARP) {
      setError(`מקדם האצה מותאם חייב להיות בין ${MIN_WARP} ל-${MAX_WARP}`);
      return;
    }

    setSubmitting(true);
    try {
      const run = await apiFetch<DemoRun>("/api/demo/scenarios", {
        method: "POST",
        body: JSON.stringify({
          storyline: storylineKey,
          branch_id: Number(branchId),
          equipment_id: chosen.id,
          warp_factor: warpFactor,
        }),
      });
      setEquipmentLabel("");
      onTriggered(run);
    } catch (err) {
      setError(err instanceof ApiError ? demoErrorMessage(err) : "שגיאה בהפעלת התרחיש");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section aria-label="הפעלת תרחיש" className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="text-sm font-semibold text-slate-700">הפעלת תרחיש</h3>
      <form onSubmit={handleSubmit} className="space-y-3">
        <label className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">תרחיש</span>
          <select
            value={storylineKey}
            onChange={(e) => setStorylineKey(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            {triggerableStorylines.length === 0 && <option value="">טוען תרחישים...</option>}
            {triggerableStorylines.map((s) => (
              <option key={s.key} value={s.key}>
                {s.name_he}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">סניף</span>
          <select
            value={branchId}
            onChange={(e) => setBranchId(e.target.value ? Number(e.target.value) : "")}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            {branches.length === 0 && <option value="">טוען סניפים...</option>}
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-slate-700">ציוד</span>
          <select
            value={equipmentLabel}
            onChange={(e) => setEquipmentLabel(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            <option value="">בחר ציוד</option>
            {equipmentOptions.map((opt) => (
              <option key={opt.label} value={opt.label}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <fieldset className="space-y-1">
          <legend className="text-sm font-medium text-slate-700">מקדם האצה</legend>
          <div role="radiogroup" aria-label="מקדם האצה" className="flex flex-wrap items-center gap-3 text-sm">
            {WARP_PRESETS.map((preset) => (
              <label key={preset} className="flex items-center gap-1.5">
                <input
                  type="radio"
                  name="warp-factor"
                  checked={warpChoice === preset}
                  onChange={() => setWarpChoice(preset)}
                />
                {`×${preset}`}
              </label>
            ))}
            <label className="flex items-center gap-1.5">
              <input
                type="radio"
                name="warp-factor"
                checked={warpChoice === "custom"}
                onChange={() => setWarpChoice("custom")}
              />
              מותאם
              <input
                type="number"
                min={MIN_WARP}
                max={MAX_WARP}
                value={customWarp}
                disabled={warpChoice !== "custom"}
                onChange={(e) => {
                  setWarpChoice("custom");
                  setCustomWarp(e.target.value);
                }}
                className="w-24 rounded-lg border border-slate-300 px-2 py-1 text-sm disabled:bg-slate-100"
                aria-label="מקדם האצה מותאם"
              />
            </label>
          </div>
        </fieldset>

        {error && <p className="text-xs text-red-600">{error}</p>}

        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
        >
          {submitting ? "מפעיל..." : "הפעל תרחיש"}
        </button>
      </form>
    </section>
  );
}
