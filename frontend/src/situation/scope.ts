/**
 * Plan 10 Task 7: frontend counterpart of the backend's role-default resolution
 * (`backend/app/situation/scope.py`'s `parse_scope` — a `None`/empty raw scope resolves to the
 * role default). The frontend needs its own copy so `SituationView` can pick the initial
 * `?scope=` query param BEFORE the first `/api/situation` fetch, instead of round-tripping to
 * find out where to land.
 */

const NATIONAL_ROLES = new Set(["national_manager", "executive"]);

/**
 * Pure role→default-scope mapping (grammar identical to the backend's `Scope`):
 * `national_manager`/`executive` → `"national"`; `regional_manager` → `region:<their region>`
 * (falls back to `"national"` if `region` is somehow null — fail-open on navigation only, the
 * backend's own `region_filter` still fails closed on the actual data); `technician` → `"mywork"`.
 */
export function defaultScopeFor(user: { role: string; region: string | null }): string {
  if (NATIONAL_ROLES.has(user.role)) return "national";
  if (user.role === "regional_manager") {
    return user.region ? `region:${user.region}` : "national";
  }
  return "mywork";
}
