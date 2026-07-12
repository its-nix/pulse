/** The role gate for `/demo` (Plan 7 Task 5 brief, spec §4.7) — also the role `Header.tsx` checks
 * to show/hide the "פאנל הדגמה" link.
 *
 * Kept in its own module (Plan 9 Task 4) so `Header.tsx` can statically import just this constant
 * without pulling the (lazy-loaded) `DemoPage` component and its dependencies into the eager
 * app-shell bundle. */
export const NATIONAL_MANAGER_ROLE = "national_manager";
