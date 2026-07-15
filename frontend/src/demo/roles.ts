/** The role gate for `/demo` (Plan 7 Task 5 brief, spec §4.7) — also the role `Header.tsx` checks
 * to show/hide the "פאנל הדגמה" link.
 *
 * Kept in its own module (Plan 9 Task 4) so `Header.tsx` can statically import just this constant
 * without pulling the (lazy-loaded) `DemoPage` component and its dependencies into the eager
 * app-shell bundle. */
export const NATIONAL_MANAGER_ROLE = "national_manager";

/** Regional manager — together with the national manager, the two "manager" roles that build the
 * cross-branch work plan (`/work-plan`, `GET /api/work-orders`). Kept alongside the national
 * constant so `Header.tsx`/`MobileMenu.tsx` can gate the "תכנית עבודה" link without importing the
 * lazy-loaded `WorkPlanPage`. */
export const REGIONAL_MANAGER_ROLE = "regional_manager";

/** Whether a role is a work-plan manager (national or regional). */
export function isManagerRole(role: string | undefined): boolean {
  return role === NATIONAL_MANAGER_ROLE || role === REGIONAL_MANAGER_ROLE;
}
