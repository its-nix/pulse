import type { Band, VerdictOut } from "../api/types";
import { BAND_ACTION_HE, BAND_RING_STROKE, BAND_TEXT_CLASS } from "../overview/band";
import HealthRing from "../overview/HealthRing";

// KpiOut.tone is a loose backend string ("red"/"orange"/anything else falls back to neutral) —
// not the closed `Band` union, so this stays a plain lookup with a default rather than reusing
// band.ts's Record<Band, string> maps.
const KPI_TONE_CLASS: Record<string, string> = {
  red: "text-red-600",
  orange: "text-orange-600",
};

/**
 * Plan 10 Task 8: the verdict banner — the scope's situation as a sentence, not just a number.
 * Matches mock-branch.html/mock-national.html's `.verdict` card: a HealthRing, title + trend +
 * sentence, and (aggregate scopes only) a KPI stat row + compact meta lines.
 */
export default function VerdictBanner({ verdict }: { verdict: VerdictOut }) {
  // VerdictOut.band is typed as a loose `string` (backend doesn't want the API contract coupled
  // to the frontend's closed union) but is always one of the three bands in practice — cast once
  // here so HealthRing/band.ts's Record<Band, ...> lookups stay exhaustive-checked.
  const band = verdict.band as Band;
  const metaEntries = Object.entries(verdict.meta);

  return (
    <div
      className="flex flex-wrap items-center gap-5 rounded-xl border border-slate-200 border-r-4 bg-white p-4 shadow-sm"
      style={{ borderRightColor: BAND_RING_STROKE[band] }}
    >
      <HealthRing score={verdict.score} band={band} size={78} />

      <div className="min-w-0 flex-1">
        <h1 className="text-lg font-bold text-slate-900">{verdict.title}</h1>
        {verdict.trend_label !== null && (
          <p className={`mt-0.5 text-sm font-semibold ${BAND_TEXT_CLASS[band]}`}>
            {verdict.trend_label}
            {verdict.trend_delta !== null && (
              <span className="mr-1 font-normal">
                ({verdict.trend_delta > 0 ? "+" : ""}
                {verdict.trend_delta} נק')
              </span>
            )}
          </p>
        )}
        <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-slate-700">{verdict.sentence}</p>
        {/* What this band means you should do. Without it the score is decoration: the operator
            asked what the action at 72 is that differs from the action at 81. */}
        <p
          data-testid="band-action"
          className={`mt-1.5 text-sm font-semibold ${BAND_TEXT_CLASS[band]}`}
        >
          {BAND_ACTION_HE[band]}
        </p>
      </div>

      {verdict.kpis.length > 0 && (
        <div className="flex flex-none gap-4 text-center">
          {verdict.kpis.map((kpi) => (
            <div key={kpi.label}>
              <p className={`text-lg font-bold ${KPI_TONE_CLASS[kpi.tone] ?? "text-slate-900"}`}>{kpi.value}</p>
              <p className="text-xs text-slate-500">{kpi.label}</p>
              {/* The method under the number. A savings figure the reader cannot reconstruct is
                  worth less to them than a smaller one they can. */}
              {kpi.detail && (
                <p data-testid={`kpi-detail-${kpi.label}`} className="mt-0.5 text-[11px] text-slate-400">
                  {kpi.detail}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {metaEntries.length > 0 && (
        <div className="flex-none text-start text-xs text-slate-500">
          {metaEntries.map(([label, value]) => (
            <p key={label}>
              {label}: {value}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
