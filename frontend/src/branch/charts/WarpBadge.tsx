interface WarpBadgeProps {
  factor: number;
}

/** Renders an integer factor bare ("2016"), else with 1-2 decimals ("1.5"). */
function formatFactor(factor: number): string {
  if (Number.isInteger(factor)) return String(factor);
  return factor.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
}

/**
 * Plan 7 Task 3 (spec §4.1): a subtle amber chip flagging chart data that's under an active,
 * accelerated demo scenario ("מואץ ×N (הדגמה)") — one badge per chart, deduped by the caller
 * (`VibrationChart`/`UpsImpedanceChart`) across however many of their series carry a non-null
 * `warp_factor`. Plain inline text, no directional margin utility — the page-level `dir="rtl"`
 * (see `index.html`) already lays it out correctly alongside the chart's other badges.
 */
export default function WarpBadge({ factor }: WarpBadgeProps) {
  return (
    <span className="mb-2 inline-block rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800">
      {`מואץ ×${formatFactor(factor)} (הדגמה)`}
    </span>
  );
}
