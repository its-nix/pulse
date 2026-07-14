import { NavLink } from "react-router-dom";
import { NAV_ITEMS } from "./navItems";

/** Mobile-only (`md:hidden`) fixed bottom bar — the three NAV_ITEMS as vertical icon-over-label
 * cells. Desktop shows the same items as top tabs in TabNav instead. */
export default function BottomNav() {
  return (
    <nav
      aria-label="ניווט תחתון"
      className="fixed inset-x-0 bottom-0 z-20 flex border-t bg-white pb-[env(safe-area-inset-bottom)] shadow-[0_-1px_3px_rgba(0,0,0,0.06)] md:hidden"
    >
      {NAV_ITEMS.map(({ label, to, Icon }) => (
        <NavLink
          key={to}
          to={to}
          end
          className={({ isActive }) =>
            `flex flex-1 flex-col items-center gap-0.5 py-2 text-xs font-medium transition-colors ${
              isActive ? "text-blue-700" : "text-slate-500"
            }`
          }
        >
          <Icon />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );
}
