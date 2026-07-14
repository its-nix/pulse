import type { CrumbOut } from "../api/types";

interface BreadcrumbProps {
  crumbs: CrumbOut[];
  onNavigate: (scope: string) => void;
}

/**
 * Plan 10 Task 10: the scope breadcrumb — matches mock-branch.html's `.crumb`
 * ("תמונת מצב ארצית › צפון › סניף רחובות ב'"). The last crumb is the current scope (bold, not a
 * link); earlier crumbs are clickable and navigate via `onNavigate`.
 */
export default function Breadcrumb({ crumbs, onNavigate }: BreadcrumbProps) {
  return (
    <div className="text-sm text-slate-500">
      {crumbs.map((crumb, index) => {
        const isLast = index === crumbs.length - 1;
        return (
          <span key={crumb.scope}>
            {index > 0 && " › "}
            {isLast ? (
              <span className="font-semibold text-slate-900">{crumb.label}</span>
            ) : (
              <button
                type="button"
                onClick={() => onNavigate(crumb.scope)}
                className="text-blue-600 hover:underline"
              >
                {crumb.label}
              </button>
            )}
          </span>
        );
      })}
    </div>
  );
}
