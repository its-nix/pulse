import type { WasteBranch } from "../api/types";

const kwhFormatter = new Intl.NumberFormat("he-IL", { maximumFractionDigits: 1 });

/**
 * Drill-down for the "סניפים עם בזבוז מזוהה" KPI: the actual branches behind the count (name +
 * region + that day's off-hours excess), worst offender first — so the number is inspectable
 * instead of opaque. Renders nothing on a healthy fleet (empty list), the same "clean when
 * nothing's wrong" stance the profile chart takes with its off-hours shading.
 */
export default function WasteBranchList({ branches }: { branches: WasteBranch[] }) {
  if (branches.length === 0) return null;

  return (
    <section className="rounded-xl border border-orange-200 bg-orange-50 p-4 shadow-sm">
      <h2 className="text-sm font-semibold text-orange-800">סניפים בזבזניים</h2>
      <ul className="mt-2 flex flex-wrap gap-2">
        {branches.map((b) => (
          <li
            key={b.branch_id}
            className="flex items-center gap-2 rounded-lg border border-orange-200 bg-white px-3 py-1.5 text-sm"
          >
            <span className="font-medium text-slate-800">{b.branch_name}</span>
            <span className="text-slate-500">{b.region}</span>
            <span className="text-orange-600">
              {kwhFormatter.format(b.excess_kwh)} kWh עודף
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
