import { NavLink } from "react-router-dom";

interface Tab {
  label: string;
  to: string;
}

const TABS: Tab[] = [
  { label: "תמונת מצב", to: "/" },
  { label: "מסך סניף", to: "/branch" },
  { label: "התראות", to: "/alerts" },
  { label: "תובנות AI", to: "/insights" },
  { label: "אנרגיה", to: "/energy" },
];

function AlertsCounterBadge({ count }: { count: number }) {
  if (count <= 0) return null;
  return (
    <span className="inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-red-600 px-1.5 py-0.5 text-xs font-bold leading-none text-white">
      {count}
    </span>
  );
}

interface TabNavProps {
  /** Open-alert count for the alerts tab badge. Hardcoded to 0 for now; fed by real data later. */
  alertsCount?: number;
}

export default function TabNav({ alertsCount = 0 }: TabNavProps) {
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
          {tab.to === "/alerts" && <AlertsCounterBadge count={alertsCount} />}
        </NavLink>
      ))}
    </nav>
  );
}
