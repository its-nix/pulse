import { NavLink } from "react-router-dom";

interface Tab {
  label: string;
  to: string;
}

// Plan 10 Task 7 (spec A.5): the three scattered screens (national overview, branch screen,
// alerts center) collapse into the single role-adaptive situation view — its feed subsumes the
// old alerts tab, so the standalone "מסך סניף"/"התראות" nav items go with it.
const TABS: Tab[] = [
  { label: "תמונת מצב", to: "/situation" },
  { label: "תובנות AI", to: "/insights" },
  { label: "אנרגיה", to: "/energy" },
];

/** Kept for possible reuse (e.g. a feed-count badge in the collapsed situation tab) even though
 * no tab renders it since the alerts tab it used to decorate was retired above. */
export function AlertsCounterBadge({ count }: { count: number }) {
  if (count <= 0) return null;
  return (
    <span className="inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-red-600 px-1.5 py-0.5 text-xs font-bold leading-none text-white">
      {count}
    </span>
  );
}

interface TabNavProps {
  /** No tab consumes this since the alerts-badge branch was removed (Plan 10 Task 7) — kept so
   * `Header.tsx`'s existing pass-through (`<TabNav alertsCount={alertsCount} />`) keeps
   * compiling untouched; a future task can wire it into the collapsed feed tab or drop it. */
  alertsCount?: number;
}

export default function TabNav({ alertsCount: _alertsCount = 0 }: TabNavProps) {
  return (
    <nav className="flex gap-1 px-4" aria-label="ניווט ראשי">
      {TABS.map((tab) => (
        <NavLink
          key={tab.to}
          to={tab.to}
          end
          className={({ isActive }) =>
            `flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-medium transition-colors ${
              isActive
                ? "border-red-600 text-red-700"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`
          }
        >
          {tab.label}
        </NavLink>
      ))}
    </nav>
  );
}
