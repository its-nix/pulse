# PdM v0.2 — Plan 10: Recursive Action-Led Situation View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the three scattered core screens (national overview + branch screen + alerts center) with ONE role-adaptive "situation view" (`תמונת מצב`) that tells the same story — *how is this scope → what needs me → what's being done* — at every aggregation level (national → region → branch → system/equipment), so the operator reads a holistic status instead of assembling it from tiles (spec Track A).

**Architecture:** A new read-only `GET /api/situation?scope=…` endpoint composes EXISTING data (`branch_scores`, open `Alert`s, trend `Finding`s, the priority-branch rollup, `InsightCard`s, `WorkOrder`s) into `{verdict, feed[], rail{}, breadcrumb[]}` for the requested scope — no new tables, region-scoped + role-gated + identical-404 exactly like every existing endpoint. A deterministic Hebrew verdict summarizer (no new LLM dependency) turns scores + the top issue into a plain-language sentence. A new `situation/` frontend module renders the identical frame at every level (verdict banner + action-feed spine + secondary rail + breadcrumb), reusing `HealthRing`, the 4 chart components (as on-demand evidence), the alert-action and insight-convert flows, and the work-plan module. Insights and Energy stay as their own lens tabs with bidirectional deep-links; the tab set collapses to `תמונת מצב | תובנות AI | אנרגיה`.

**Tech Stack:** Backend FastAPI + SQLAlchemy 2 async (compose-only, no migration); frontend React 19 + TS + Vite + Tailwind v4 RTL, react-router-dom 7, ECharts 6, Vitest. No new dependencies.

## Global Constraints

- **Spec:** docs/superpowers/specs/2026-07-14-v0.2-operator-journey-and-oauth-design.md (Track A binds). Approved mocks (already user-approved): `scratchpad/mock-national.html`, `scratchpad/mock-branch.html`.
- **NO new tables, NO migration.** The situation endpoint is a pure rollup/composition layer over existing data. `/api/overview`, `/api/branches/{id}/summary|charts|points|work-plan`, `/api/alerts`, `/api/insights`, `/api/energy/*` all REMAIN (they back the lenses, the evidence charts, and the situation composition).
- **Region-scoped + role-gated + identical-404 on every path.** Reuse `region_filter(user)` (`app/api/rbac.py`) ANDed onto `Branch`-joined queries; a nonexistent OR out-of-scope scope target returns an IDENTICAL `404 {"detail":"not_found"}` (the `_scoped_branch` pattern in `app/api/branch_detail.py:163-172`), never leaking existence. `region_filter` returns `None` for national/executive (whole fleet), `false()` for a null-region non-national (fail-closed), else `Branch.region == user.region`.
- **Executive is read-only:** the endpoint SERVES executives read data at national scope; the frontend renders NO action buttons for `role === "executive"` (mirrors `canAck = role !== "executive"` in `alerts/AlertsPage.tsx`).
- **Hebrew verbatim, RTL.** All user-facing strings Hebrew; reuse `overview/band.ts` (`BAND_TEXT_CLASS`/`BAND_RING_STROKE`/`SIZE_LABEL`/`SYSTEM_LABEL`) and `lib/time.ts` (`relativeTimeHe`) — do not re-derive band colors or Hebrew system labels.
- **Deterministic verdict summarizer — no new LLM dependency.** The verdict sentence is composed from the scope's top issue + counts by a template function (like the existing `TemplateNarrator`), NOT an LLM call.
- **Frozen v0.1 invariants bind:** frozen scoring/enums untouched (`SYSTEM_WEIGHTS`, `DEDUCTIONS`, band thresholds `≥85 green / ≥70 orange / else red` in `app/scoring/health.py`), `require_roles` least-privilege, DB-backed sessions, append-only audit (this endpoint is read-only → no audit rows), conventional commits, ORM owns indexes, full gates every commit (`uv run pytest -q` + `ruff check .` + `mypy app`; frontend `npm run test -- --run` + `npx tsc -b` + `npm run lint`), route-level lazy code-splitting, code-only redeploy from repo ROOT. RISKY composition tasks (T1 scope layer, T6 endpoint assembly) get a Codex review.
- **Backend base facts (verified against current code):** health in `app/scoring/health.py` — `branch_scores(db, branch_ids=None) -> dict[int, BranchScore]` where `BranchScore{score: float, band: str, systems: dict[str, SystemScore]}` and `SystemScore{score, band, open_critical, open_warning, open_trend}`; `national_score(scores, sizes) -> float`; `band(score) -> str`. Priority-branch sort is inlined at `app/api/overview.py:148-162` (`sorted(ids, key=lambda b:(scores[b].score, name))[:4]`) — NOT a shared helper; re-implement in a shared situation helper. Trend forecasts: `Finding` where `kind=FindingKind.TREND, closed_at IS NULL`, ETA in `details["eta_iso"]` (real) / `details["eta_simulated_iso"]` (warp display). Alerts carry narration as `Alert.explanation` + `Alert.recommended_action`. Region enum values are Hebrew: `צפון|מרכז|שפלה ודרום|ירושלים` (`app/models/fleet.py`). No fleet-wide work-count aggregate exists (`chips` is per-branch-per-day only) — T5 writes one.

---

### Task 1: Scope layer + response schema + breadcrumb (RISKY — Codex)

**Files:**
- Create: `backend/app/api/situation_models.py` (all Pydantic response models, shared by every later task)
- Create: `backend/app/situation/__init__.py`, `backend/app/situation/scope.py` (parse + resolve + breadcrumb)
- Test: `backend/tests/test_situation_scope.py`

**Interfaces — Produces (every later task imports these):**
- `situation_models.py`: `ScopeLevel` (`StrEnum`: `national|region|branch|equipment|mywork`); `ScopeOut{level: str, id: str}`; `CrumbOut{label: str, scope: str}` (`scope` = the raw `?scope=` value to navigate to); `KpiOut{label: str, value: str, tone: str}`; `VerdictOut{title: str, score: float, band: str, trend_delta: float | None, trend_label: str | None, sentence: str, meta: dict[str,str], kpis: list[KpiOut]}`; `EvidenceRef{branch_id: int, system: str}`; `ActionRef{kind: str, label: str, alert_id: int | None = None, insight_id: int | None = None, branch_id: int | None = None}`; `FeedItemOut{id: str, kind: str, severity: str, title: str, context: str, narration: str | None, recommended_action: str | None, eta_label: str | None, value_ils: int | None, score: float | None, band: str | None, target_scope: str | None, evidence: EvidenceRef | None, primary_action: ActionRef | None}`; `ChildTileOut{label: str, score: float | None, band: str | None, target_scope: str, count: int | None}`; `WorkStatusOut{open: int, in_progress: int, done: int, mode: str}`; `RailOut{children_title: str, children: list[ChildTileOut], work: WorkStatusOut}`; `SituationOut{scope: ScopeOut, breadcrumb: list[CrumbOut], verdict: VerdictOut, feed: list[FeedItemOut], rail: RailOut}`.
- `scope.py`: `@dataclass(frozen=True) Scope{level: ScopeLevel, region: str | None = None, branch_id: int | None = None, equipment_id: int | None = None}`; `parse_scope(raw: str | None, user: User) -> Scope` (raw grammar: `national` | `region:<hebrew-name>` | `branch:<int>` | `equipment:<int>` | `mywork`; a `None`/empty raw resolves to the ROLE DEFAULT — national_manager/executive→`national`, regional_manager→`region:<user.region>`, technician→`mywork`; a malformed raw → `HTTPException(400, "bad_scope")`); `async resolve_branch_ids(db, scope, user) -> list[int]` (returns the in-scope, region-filtered branch id set; `national`→all region-filtered branches; `region:X`→branches in X ∩ region_filter; `branch:N`/`equipment:N`→the single branch via the identical-404 `_scoped_branch` guard, resolving equipment→its branch first; `mywork`→branches with an open `WorkOrder` whose `Assignee.user_id == user.id`, region-filtered); `async build_breadcrumb(db, scope, user) -> list[CrumbOut]` (national → `[תמונת מצב ארצית]`; region → `[ארצית, <region>]` (drop the national crumb for a regional/technician user who can't go up); branch → `[ארצית, <region>, <branch name>]`; equipment → `+[<equipment label>]`; mywork → `[העבודות שלי]`).

**Behavior + guards:** `resolve_branch_ids` MUST apply `region_filter(user)` on the `Branch` join for EVERY level (a regional manager requesting `branch:<id>` outside their region gets the identical `404 {"detail":"not_found"}` as a nonexistent id — reuse/extract the `_scoped_branch` logic from `app/api/branch_detail.py:163-172`; do NOT import the route function, factor a shared `_scoped_branch(db, branch_id, user)` helper into `scope.py` and have branch_detail keep its own or import the shared one — implementer's call, but no behavior change to branch_detail). `region:<name>` where `<name>` is not a real `Region` value → 404 not_found (not 400) so region existence never leaks by error-code. A regional/technician user requesting `region:<other>` or `national` → resolve against their region_filter, which yields their own scope or empty — return their permitted data, never 403-vs-404-distinguishable behavior; `national`/`region` scope for a non-national simply narrows to `region_filter`. `mywork` for a non-technician → treat as their role default (national/region) rather than erroring (keeps the endpoint total).

**Tests:** parse each grammar form + role defaults (national mgr→national, regional→region:theirs, technician→mywork); malformed raw→400; `region:<bogus>`→(resolve)→404 not_found; regional manager resolving `branch:<in-region>`→ok, `branch:<out-of-region>`→404 identical to `branch:<nonexistent>`→404 (same status+detail); equipment→resolves to its branch id, out-of-scope equipment→404; national resolves whole fleet for a national mgr but only their region for a regional mgr; mywork resolves exactly the technician's assigned-open-WO branches; breadcrumb shapes per level + regional user's branch breadcrumb omits the un-navigable national crumb.

### Task 2: Deterministic Hebrew verdict summarizer

**Files:**
- Create: `backend/app/situation/verdict.py`
- Test: `backend/tests/test_situation_verdict.py`

**Interfaces:**
- Consumes: `Scope` (T1), `branch_scores`/`national_score`/`band` (`app/scoring/health.py`), `ScoreSnapshot` (`app/models/score_snapshot.py`), `VerdictOut`/`KpiOut` (T1).
- Produces: `async def build_verdict(db, scope, branch_ids, user) -> VerdictOut`.

**Behavior:** Compose the scope's `score`+`band` (branch/equipment → the single `branch_scores[id]`; region/national/mywork → `national_score` over `branch_ids` with their sizes) and a **plain-language Hebrew sentence** naming the SINGLE most urgent thing plus counts, deterministically:
- `title`: branch→branch name; region→the Hebrew region name; national→`הצי הארצי`; equipment→equipment label; mywork→`העבודות שלי`.
- `sentence`: pick the top issue across the scope (rank: any open critical alert > soonest-ETA open trend forecast > open warning > none). Branch example (matches mock-branch): `הבעיה הדחופה: כשל מיסב צפוי במדחס 2 בעוד ~9 ימים.` + a tail clause with secondary counts (`בנוסף N אזהרות; M קריאות פתוחות`). Healthy scope → `הצי הארצי תקין.` / `הסניף תקין.`. National example (matches mock-national): `N סניפים דורשים טיפול, K מהם קריטיים.` Build the ETA phrase from the trend finding's `details["eta_simulated_iso"] or details["eta_iso"]` → `בעוד ~<days> ימים` (deterministic day rounding; never a raw timestamp).
- `trend_delta`/`trend_label`: compare current score to the most recent prior `ScoreSnapshot` for this scope (yesterday). `None`→`יציב`; up→`עלה ▴`; down→`ירד מ‑<prev> ▾`. Round to the snapshot's precision.
- `meta`: branch→`{size, points, online, updated}` (Hebrew labels, reuse `SIZE_LABEL`); aggregate→`{branches, regions, gateways}`.
- `kpis`: aggregate levels only — `open_critical` (tone `red`), `open_warning` (tone `orange`), monthly savings `₪…` (tone `neutral`) summed from `branch_scores` counters + `monthly_savings(db, branch_ids, now)` (`app/scoring/savings.py`, already used by overview). Leaf levels → `kpis=[]`.

**Tests:** branch with a seeded predicted-failure trend finding → sentence names it with `~N ימים`; healthy national → `תקין` sentence, no urgent clause; counts (crit/warn) correct and scoped; trend_delta sign + label from a seeded prior snapshot vs none→`יציב`; aggregate kpis present with correct tones, leaf kpis empty; the ETA phrase uses simulated-iso when present.

### Task 3: Leaf + mywork feed (concrete alert / forecast / work items)

**Files:**
- Create: `backend/app/situation/feed_leaf.py`
- Test: `backend/tests/test_situation_feed_leaf.py`

**Interfaces:**
- Consumes: `Scope`, `FeedItemOut`/`EvidenceRef`/`ActionRef` (T1), `Alert`/`AlertSeverity` (`app/models/alert.py`), `Finding`/`FindingKind` (`app/models/finding.py`), `WorkOrder`/`WorkOrderStatus`/`Assignee` (`app/models/workorder.py`), `BuildingSystem` (`app/models/fleet.py`).
- Produces: `async def build_leaf_feed(db, scope, branch_ids, user) -> list[FeedItemOut]`.

**Behavior:** For `branch`/`equipment` scope → ranked feed of open `Alert`s + open trend `Finding`s on that scope's equipment (equipment scope filters to that equipment). Item mapping:
- **alert item** (`kind="alert"`): `id=f"alert:{a.id}"`, `severity=a.severity`, `title=a.title`, `context` = `<system_label> · <equipment_label>` (Hebrew via `SYSTEM_LABEL`), `narration=a.explanation`, `recommended_action=a.recommended_action`, `evidence=EvidenceRef(branch_id, system)` (so the frontend opens the matching chart), `primary_action=ActionRef(kind="service_call", label="פתח קריאת שירות", alert_id=a.id, branch_id=…)` when `a.status=="open"` (omit for executives — see below), `score=None`.
- **forecast item** (`kind="forecast"`): from open trend `Finding`s not yet materialized into an alert; `severity="critical"` tone but tagged predicted; `eta_label` from `details["eta_simulated_iso"] or eta_iso` → `בעוד ~<days> ימים`; `narration` = a deterministic Hebrew sentence from slope/parameter; `recommended_action` = `תזמן טיפול מונע`; `evidence` set; `primary_action` service_call.
- **Ranking:** critical alert > forecast by soonest ETA > warning > info; stable tiebreak by score impact then id.
- For `mywork` scope → items = the technician's open `WorkOrder`s (`kind="alert"` styled as work, `title`=discipline label + branch name, `context`=window + assignee, `primary_action=ActionRef(kind="work_order", …)`) interleaved with any open **critical** alerts on those branches. (No `require_roles` here — the endpoint is read; action refs are advisory and re-checked by the existing mutation endpoints.)
- **Executive read-only:** when `user.role == "executive"`, set `primary_action=None` on every item (verdict/feed still returned).

**Tests:** branch feed orders critical>forecast>warning; forecast item carries `eta_label` and evidence; alert item carries `recommended_action` + a `service_call` primary_action when open, none when already `service_call_created`; equipment scope filters to that equipment's items only; executive gets items with `primary_action=None`; mywork lists the technician's own open work orders + critical alerts on their branches, and NOT other technicians' work.

### Task 4: Aggregate hybrid feed (scope-items + AI pattern-items)

**Files:**
- Create: `backend/app/situation/feed_aggregate.py`
- Test: `backend/tests/test_situation_feed_aggregate.py`

**Interfaces:**
- Consumes: `Scope`, `FeedItemOut`/`ActionRef` (T1), `branch_scores` (health), `Branch` (fleet), `InsightCard`/`InsightCategory`/`INSIGHT_LABELS` (`app/models/insight.py`), the leaf top-issue helper from T3 (extract `_branch_top_issue(db, branch_id) -> str | None` if useful, else re-query).
- Produces: `async def build_aggregate_feed(db, scope, branch_ids, user) -> list[FeedItemOut]`.

**Behavior:** For `region`/`national` scope → HYBRID feed interleaving two item kinds by urgency:
- **scope-item** (`kind="scope"`): the worst branches needing attention (the priority-branch logic — worst by ascending `branch_scores[id].score`, name tiebreak; re-implement the `overview.py:148-162` sort as a shared `situation/rollup.py` helper `priority_branch_ids(scores, branches, limit)` and use it here AND note overview may later dedupe to it — do NOT modify overview in this task). Each scope-item: `id=f"branch:{b.id}"`, `title=b.name`, `severity` from the branch band (red→critical, orange→warning), `context` = `<worst open issue inline> · <region>`, `score=branch score`, `band`, `target_scope=f"branch:{b.id}"` (drill-in), `primary_action=None` (drilling in is the action). At national scope the scope-items are branches (per the approved mock — the mock lists branches at national), region tiebreak in context.
- **pattern-item** (`kind="pattern"`): cross-fleet `InsightCard`s (region-scoped: `branch_id IS NULL OR branch.region ∈ scope` via the same `or_(InsightCard.branch_id.is_(None), scope)` pattern as `app/api/insights.py:255-256`, filtered to non-dismissed, non-converted actionable cards). Map: `title=card.title`, `context=card.body` (trimmed) + category label (`INSIGHT_LABELS`), `value_ils=card.value_ils`, `severity="info"`, `primary_action=ActionRef(kind="convert_insight", label="המר לתוכנית עבודה", insight_id=card.id)` (omit for executive), `target_scope=None` but include an `evidence=None` + a deep-link marker (frontend routes convert to the Insights lens).
- **Interleave** scope-items and pattern-items into one list ranked by urgency: critical scope-items first, then high-₪ pattern-items and warning scope-items by a combined key, info last. Deterministic ordering (no randomness).
- Region scope EXCLUDES other regions' branches and region-specific insights; national includes fleet-wide insights.

**Tests:** national feed contains branch scope-items (worst-first) + insight pattern-items; scope-item carries the branch's worst open issue in context + a `branch:<id>` target_scope; pattern-item carries `value_ils` + a `convert_insight` primary_action (None for executive); region scope excludes another region's branches AND a branch-specific insight from another region; fleet-wide (`branch_id=None`) insight appears at both national and region scope; ordering is deterministic + critical-first.

### Task 5: Secondary rail + fleet-wide work-status aggregate

**Files:**
- Create: `backend/app/situation/rail.py`
- Test: `backend/tests/test_situation_rail.py`

**Interfaces:**
- Consumes: `Scope`, `RailOut`/`ChildTileOut`/`WorkStatusOut` (T1), `branch_scores`/`SystemScore` (health), `Branch`/`Region`/`BuildingSystem`/`SYSTEM_LABEL-equiv` (fleet), `WorkOrder`/`WorkOrderStatus` (workorder), `region_filter` (rbac).
- Produces: `async def build_rail(db, scope, branch_ids, user) -> RailOut`; `async def work_status(db, branch_ids) -> WorkStatusOut` (the NEW fleet-wide aggregate).

**Behavior:**
- **children tiles** (structural breakdown, `children_title` + `children`):
  - branch scope → the 4 systems: `children_title="פירוק לפי מערכת"`, one `ChildTileOut` per `BuildingSystem` in fixed order `[hvac, electrical, ups, environment]` with `score/band` from `branch_scores[id].systems[sys]`, `target_scope=f"equipment:… "`? — NO: system is a FILTER not a scope; set `target_scope=f"branch:{id}"` unchanged and add a `count=None`; the frontend uses the system tile to filter the feed (a system click filters, an equipment drill uses feed-item target_scope). Label via Hebrew system names (reuse the backend `_BAND_NOTES`/frontend `SYSTEM_LABEL` mapping — expose the 4 Hebrew system labels from a shared constant).
  - region scope → its branches: `children_title="פירוק לפי סניף"`, one tile per in-scope branch with `score/band`, `target_scope=f"branch:{b.id}"`.
  - national scope → the 4 regions: `children_title="פירוק לפי אזור"`, one tile per region present in scope with a size-weighted rolled `national_score` over that region's branches + `band`, `target_scope=f"region:{name}"`.
  - equipment/mywork → `children=[]` (equipment shows its own systems=itself; mywork shows no structural children), `children_title` accordingly (`""` or `"העבודות שלי"`).
- **work status** (`מה מתבצע`): branch scope → reuse the per-branch chips shape by counting that branch's `WorkOrder`s by status for the current day window (or reuse `chips` semantics) → `WorkStatusOut{open, in_progress, done, mode="branch"}` (map PLANNED→open). region/national/mywork → `work_status(db, branch_ids)`: a NEW single grouped query `SELECT status, count(*) FROM work_orders JOIN branch … WHERE region_filter AND branch_id IN branch_ids GROUP BY status`, mapped to `{open=planned, in_progress, done, mode="aggregate"}`. This is the fleet-wide aggregate that does not exist yet — region-scoped via the `Branch` join.

**Tests:** branch rail = exactly 4 system tiles in fixed order with sub-scores from `branch_scores`; region rail = its branches only (not another region's); national rail = 4 region tiles with rolled scores; `work_status` counts by status and is region-scoped (a regional manager's aggregate excludes other regions' work orders); branch work mode="branch", aggregate mode="aggregate"; equipment/mywork children empty.

### Task 6: Assemble `GET /api/situation` endpoint + wire router (RISKY — Codex)

**Files:**
- Create: `backend/app/api/situation.py` (the router)
- Modify: `backend/app/main.py` (import + `include_router`)
- Test: `backend/tests/test_situation_api.py`

**Interfaces:**
- Consumes: all of T1–T5 (`parse_scope`, `resolve_branch_ids`, `build_breadcrumb`, `build_verdict`, `build_leaf_feed`, `build_aggregate_feed`, `build_rail`), `CurrentUser` (`app/api/deps.py`), `SituationOut` (T1).
- Produces: `GET /api/situation?scope=<raw>` → `SituationOut`. Router `APIRouter(prefix="/api")`.

**Behavior:** `async def get_situation(user: CurrentUser, db, scope: str | None = None) -> SituationOut`: `s = parse_scope(scope, user)`; `branch_ids = await resolve_branch_ids(db, s, user)` (this is the single identical-404 chokepoint); dispatch the feed by level — `s.level in {branch, equipment, mywork}` → `build_leaf_feed`; `{region, national}` → `build_aggregate_feed`; assemble `SituationOut(scope=ScopeOut(level=s.level, id=<raw resolved>), breadcrumb=await build_breadcrumb(...), verdict=await build_verdict(...), feed=…, rail=await build_rail(...))`. Wire `from app.api.situation import router as situation_router` + `app.include_router(situation_router)` in `main.py` (after `overview_router`, before `live_router` — order is cosmetic). Read-only: NO audit rows, NO mutation.

**Tests (full endpoint, region/role matrix — this is the composition-doesn't-leak gate):** national mgr `scope=national` → verdict+aggregate feed+region rail+breadcrumb; `scope=branch:<id>` → leaf feed + system rail; `scope=region:<name>` → its branches only; regional mgr with no `scope` param → role-defaults to their region, and CANNOT see another region's branch (`scope=branch:<other-region-id>` → 404 identical to nonexistent); technician no-scope → mywork; executive `scope=national` → data present, every feed item `primary_action=None`; a null-region regional user → empty/fail-closed scope (no fleet leak); malformed `scope` → 400; equipment scope → leaf feed for that equipment. Assert a regional manager's national/region response NEVER contains a branch outside their region (the anti-leak assertion).

### Task 7: Frontend — situation module scaffold, types, routing, role-defaulted entry, tab collapse

**Files:**
- Create: `frontend/src/situation/SituationView.tsx`, `frontend/src/situation/scope.ts` (scope helpers + role default)
- Modify: `frontend/src/api/types.ts` (situation response types), `frontend/src/App.tsx` (lazy `/situation` route), `frontend/src/shell/TabNav.tsx` (collapse tabs)
- Test: `frontend/src/situation/SituationView.test.tsx`, `frontend/src/situation/scope.test.ts`

**Interfaces:**
- `api/types.ts`: mirror T1's models verbatim as exported interfaces (`SituationOut`, `VerdictOut`, `FeedItemOut`, `ChildTileOut`, `WorkStatusOut`, `RailOut`, `CrumbOut`, `KpiOut`, `EvidenceRef`, `ActionRef`, `ScopeOut`) — doc-comment each citing `GET /api/situation`.
- `scope.ts`: `defaultScopeFor(user: {role: string; region: string | null}): string` (national_manager/executive→`"national"`, regional_manager→`` `region:${user.region}` ``, technician→`"mywork"`); pure, unit-tested.
- `SituationView.tsx`: default export, route `/situation`. Reads `?scope=` via `useSearchParams()` (like `branch/BranchPage.tsx:31-33`); if absent, `navigate` to `?scope=${defaultScopeFor(user)}` (replace). Fetches `apiFetch<SituationOut>(\`/api/situation?scope=${encodeURIComponent(scope)}\`)` keyed on scope; 60s refresh + stale-while-refresh + request-seq guard (copy the DemoPage/BranchPage pattern). Renders child components (T8–T11) — in THIS task, render a minimal placeholder tree (`<VerdictBanner>` slot as a stub div, feed/rail counts) proving the data loads and role-default routing works; T8–T11 fill the real components.

**Tab collapse (`shell/TabNav.tsx`):** reduce `TABS` to `[{label:"תמונת מצב", to:"/situation"}, {label:"תובנות AI", to:"/insights"}, {label:"אנרגיה", to:"/energy"}]`. The alerts-badge branch (`tab.to === "/alerts"`) is now dead — remove it (the alerts count is folded into the feed; keep `AlertsCounterBadge` file for possible reuse but stop rendering it here). Header's national-only demo/allowlist links are independent — untouched.

**Tests:** role-defaulted landing (national→`?scope=national`, regional→`region:<theirs>`, technician→`mywork`, executive→national) via a mutable `authMock`; fetch is called with the correct scope; tab set renders exactly the 3 Hebrew labels linking to `/situation|/insights|/energy`; loading/error states. Follow the exact test skeleton (hoisted `apiFetchMock`, `authMock`, `MemoryRouter initialEntries`, `flush()`).

### Task 8: Frontend — VerdictBanner

**Files:**
- Create: `frontend/src/situation/VerdictBanner.tsx`
- Test: `frontend/src/situation/VerdictBanner.test.tsx`

**Interfaces:** Consumes `VerdictOut` (T7 types), `HealthRing` (`overview/HealthRing.tsx`, props `{score, band, size}`), `band.ts` (`BAND_TEXT_CLASS`). Produces `VerdictBanner({ verdict }: { verdict: VerdictOut })`.

**Behavior:** Render the verdict card matching mock-branch/mock-national: right-border colored by band, `<HealthRing score band size={78} />`, `title` heading, `trend_label` in band color, the `sentence` paragraph (bold the urgent clause is optional — render plain), the `meta` as compact lines, and `kpis` as a stat row (each `KpiOut` colored by `tone` → red/orange/neutral) at aggregate levels. Card class `rounded-xl border border-slate-200 bg-white p-4 shadow-sm` + `border-r-4` band color. RTL.

**Tests:** renders the sentence text, the ring with the score, the trend label, and (aggregate fixture) the KPI values with tone classes; (leaf fixture) no KPI row; band drives the border/text color class.

### Task 9: Frontend — IssueFeed + FeedItem variants (the spine)

**Files:**
- Create: `frontend/src/situation/IssueFeed.tsx`, `frontend/src/situation/FeedItem.tsx`
- Modify: (none — reuse existing action flows via callbacks passed from `SituationView`)
- Test: `frontend/src/situation/FeedItem.test.tsx`, `frontend/src/situation/IssueFeed.test.tsx`

**Interfaces:** Consumes `FeedItemOut`/`ActionRef`/`EvidenceRef` (T7 types). Produces `IssueFeed({ items, onDrill, onAction, onEvidence }: { items: FeedItemOut[]; onDrill: (targetScope: string) => void; onAction: (action: ActionRef) => void; onEvidence: (ev: EvidenceRef) => void })`; `FeedItem({ item, onDrill, onAction, onEvidence })`.

**Behavior:** One `FeedItem` per row, styled by `kind`/`severity` (colored dot: red/orange/blue/purple like the mocks). Variants:
- **alert / forecast** (leaf): title + severity tag, `context` line, `narration`, a dashed `recommended_action` box (mock-branch), a `הצג נתונים ↗` link → `onEvidence(item.evidence)` (T11 drawer), and the `primary_action` button (`פתח קריאת שירות`) → `onAction(item.primary_action)`; forecast shows `eta_label` on the left. Hidden action button when `primary_action` is null (executive).
- **scope** (aggregate): branch name + band score badge + worst-issue context + `היכנס לסניף ↗` → `onDrill(item.target_scope)`.
- **pattern** (aggregate): insight title + `תובנת AI` tag + `value_ils` (₪) + `המר לתוכנית עבודה` button → `onAction` and a `הצג פירוט ↗` deep-link to the Insights lens.
Section header `מה דורש ממני טיפול (<n>)`. `SituationView` supplies `onAction` (dispatch by `action.kind`: `service_call`→`POST /api/alerts/{id}/service-call`; `convert_insight`→open `ConvertDialog` / route to `/insights`; `work_order`→route to the work order), `onDrill` (setSearchParams scope), `onEvidence` (open T11 drawer). Reuse the optimistic/`ApiError` handling pattern from `AlertsPage`.

**Tests:** each variant renders its distinguishing elements (forecast→eta_label + recommended box; scope→score badge + drill link; pattern→₪ + convert button); `onDrill`/`onAction`/`onEvidence` fire with the right args; executive item (null primary_action) renders no action button; feed count in the header.

### Task 10: Frontend — ScopeRail + Breadcrumb

**Files:**
- Create: `frontend/src/situation/ScopeRail.tsx`, `frontend/src/situation/Breadcrumb.tsx`
- Test: `frontend/src/situation/ScopeRail.test.tsx`, `frontend/src/situation/Breadcrumb.test.tsx`

**Interfaces:** Consumes `RailOut`/`ChildTileOut`/`WorkStatusOut`/`CrumbOut` (T7 types), `band.ts`, `WorkPlanModule` (`branch/workplan/WorkPlanModule.tsx`, props `{branchId}`). Produces `ScopeRail({ rail, scopeLevel, branchId, onDrill }: { rail: RailOut; scopeLevel: string; branchId: number | null; onDrill: (targetScope: string) => void })`; `Breadcrumb({ crumbs, onNavigate }: { crumbs: CrumbOut[]; onNavigate: (scope: string) => void })`.

**Behavior:**
- `ScopeRail` box 1 = `rail.children_title` + child tiles (`ChildTileOut`): each row = label + score pill (band color via `band.ts`); click → `onDrill(tile.target_scope)` (region/national tiles drill; branch-scope system tiles filter the feed — for v1 a system tile click also calls `onDrill` to the same branch scope, i.e. no-op filter, and is documented as a future feed-filter; keep it simple and clickable). Box 2 = `מה מתבצע`: at branch scope render the existing `<WorkPlanModule branchId={branchId} />` (the day-strip reuse); at aggregate scope render `rail.work` counts (`קריאות פתוחות/בביצוע/הושלמו`).
- `Breadcrumb`: render `crumbs` as `a › a › b` (last is bold/current, earlier are clickable → `onNavigate(crumb.scope)`), matching mock-branch's crumb.

**Tests:** branch rail renders 4 system tiles + mounts WorkPlanModule (stub its fetch); aggregate rail renders child tiles that call `onDrill` with the tile's target_scope + the work-count trio; breadcrumb renders the chain, last crumb not a link, earlier crumbs call `onNavigate`.

### Task 11: Frontend — charts-as-evidence drawer + wire feed actions

**Files:**
- Create: `frontend/src/situation/EvidenceDrawer.tsx`
- Modify: `frontend/src/situation/SituationView.tsx` (mount the drawer + wire `onEvidence`/`onAction`)
- Test: `frontend/src/situation/EvidenceDrawer.test.tsx`

**Interfaces:** Consumes `EvidenceRef` (T7 types), the 4 chart components (`branch/charts/VibrationChart|LiveCurrentChart|PhaseBalanceChart|UpsImpedanceChart`) + their data via `GET /api/branches/{branchId}/charts` → `BranchCharts` (existing `types.ts`). Produces `EvidenceDrawer({ evidence, onClose }: { evidence: EvidenceRef | null; onClose: () => void })`.

**Behavior:** When `evidence` is non-null, render a right-side drawer/modal that lazy-fetches `/api/branches/{evidence.branch_id}/charts` and mounts the chart matching `evidence.system` (`hvac`→VibrationChart, `electrical`→PhaseBalanceChart + LiveCurrentChart, `ups`→UpsImpedanceChart, `environment`→a simple message if no chart). This is the "charts become on-demand evidence, not the default layout" requirement (spec A.4). Reuse the chart components as-is (they take series props). `SituationView` owns `evidence` state, sets it from `onEvidence`, clears on close. Also finalize `onAction` wiring in `SituationView`: `service_call`→`apiFetch POST /api/alerts/{id}/service-call` (optimistic, refresh feed), `convert_insight`→navigate to `/insights` (deep-link; a full inline ConvertDialog is optional — routing to the lens satisfies the bidirectional deep-link requirement), `work_order`→navigate to the branch's work context.

**Tests:** drawer closed when `evidence` null; open → fetches the branch charts endpoint once and renders the mapped chart (stub `EChart` per the test convention); close clears; unknown/environment system shows the fallback message; `onEvidence` from a feed item opens the correct branch+system.

### Task 12: Frontend — retire the three core screens + bidirectional lens deep-links

**Files:**
- Modify: `frontend/src/App.tsx` (redirect `/`, `/branch`, `/alerts` → situation; drop their lazy imports/routes), `frontend/src/insights/InsightsPage.tsx` + `frontend/src/energy/EnergyPage.tsx` (add a back-to-situation affordance / accept a deep-link param if needed), any component that hard-links to `/branch?id=`/`/alerts` (`overview/RegionMap.tsx`, `overview/PriorityBranches.tsx`, `overview/RecentAlerts.tsx` — but those pages are being retired) 
- Test: `frontend/src/App.test.tsx` (redirects), update/retire `overview/*.test.tsx`, `branch/branch.test.tsx`, `alerts/alerts.test.tsx`
- Delete/keep: KEEP the reusable sub-components (`HealthRing`, `charts/*`, `AlertCard`, `InsightCardView`, `workplan/*`, `band.ts`, `SystemScores` if reused); the page shells (`OverviewPage`, `BranchPage`, `AlertsPage`) are removed from routing.

**Behavior:** `App.tsx` routes: `/situation`→SituationPage; redirect `/`→`/situation` (`<Navigate to="/situation" replace />`), `/branch`→`/situation?scope=branch:<id>` (read the old `?id=` and translate — a small redirect component), `/alerts`→`/situation` (the feed is the alerts view); keep `/insights`, `/energy`, `/demo`, `/admin/allowlist`. The old page components stop being routed; their still-referenced children survive as imports from the situation module. **Bidirectional deep-links (spec A.4/A.5):** a feed pattern-item → the Insights lens (T11); an energy feed item → the Energy lens; and the lenses get a subtle `→ תמונת מצב` link back. Verify nothing else in the app imports the retired page defaults.

**Tests:** `/`→redirects to `/situation`; `/branch?id=5`→`/situation?scope=branch:5`; `/alerts`→`/situation`; the 3 collapsed tabs are the only nav; a pattern-item deep-links to `/insights`; retired-page tests removed or converted; full suite green (no dangling imports).

### Task 13: Smoke + docs + redeploy

**Files:**
- Modify: docs as needed (`SECURITY.md` — the situation endpoint is read-only + region-scoped, add a one-line note under §4 Authorization that `/api/situation` reuses `region_filter` + identical-404; `deploy/README.md` if any operational note); `CONTEXT.md` / spec status if tracked.
- Test: full backend + frontend suites green.

**Behavior:** Backend `uv run pytest -q` + `ruff` + `mypy` green; frontend `npm run test -- --run` + `npx tsc -b` + `npm run lint` green + `npm run build` produces the new `SituationPage` lazy chunk. Local smoke: hit `/api/situation?scope=national|region:<n>|branch:<id>` (mocked/seeded) and confirm the envelope. **Code-only redeploy from repo ROOT to the VPS** (ship HEAD via `git archive | ssh vps 'tar -x -C /root/pdm'`, build frontend on the VPS, `docker compose build backend && up -d --force-recreate --no-deps backend`; NO migration this plan). Live verification: `GET /api/situation?scope=national` returns a verdict+feed+rail for a logged-in national manager; a regional manager sees only their region; the collapsed tab set renders; Insights + Energy lenses still work; local password+TOTP login unaffected (regression). **Each production redeploy needs a fresh explicit user approval** (the auto-mode classifier blocks it otherwise). FULL GATES on every fix commit.

---

## Self-Review

**1. Spec coverage (Track A):**
- A.1 one role-adaptive situation view at every level ✔ (T1 scope layer + T6 endpoint + T7 SituationView).
- A.2 verdict banner (score ring + plain-language sentence + trend delta + meta) ✔ (T2 + T8); action-feed spine ✔ (T3/T4 + T9); secondary rail (structural + מה מתבצע) ✔ (T5 + T10).
- A.3 feed taxonomy + roll-up: leaf = alerts + trend forecasts ✔ (T3); aggregate = hybrid scope-items + AI pattern-items ✔ (T4).
- A.4 mapping: overview→national view, branch→branch view, alerts→feed, charts→on-demand evidence ✔ (T9/T11/T12); Insights+Energy stay as lenses with deep-links ✔ (T12).
- A.5 nav: single `/situation?scope=` + breadcrumb + role-defaulted landing ✔ (T1/T7/T10); tab collapse ✔ (T7).
- A.6 backend: scoped `/api/situation` composing existing data, region-scoped + role-gated + identical-404, NO new tables, deterministic Hebrew verdict ✔ (T1–T6); existing endpoints remain ✔ (Global Constraints).
- A.7 frontend: `situation/` module (`SituationView`, `VerdictBanner`, `IssueFeed`+`FeedItem`, `ScopeRail`, `Breadcrumb`) reusing HealthRing/charts/alert-actions/insight-convert/day-strip ✔ (T7–T11).
**2. Placeholder scan:** interfaces carry exact model field lists + function signatures + the scope grammar; the one deliberately-deferred simplification (system-tile click = filter, rendered as a clickable no-op drill in v1) is called out explicitly in T5/T10, not hidden. No TBD/TODO.
**3. Type consistency:** the `SituationOut` envelope + nested models (`VerdictOut`/`FeedItemOut`/`ChildTileOut`/`WorkStatusOut`/`RailOut`/`ActionRef`/`EvidenceRef`/`ScopeOut`/`CrumbOut`/`KpiOut`) are defined ONCE in T1 (`situation_models.py`) and consumed unchanged by T2–T6 (backend) and mirrored verbatim in T7 (`api/types.ts`) for T8–T11 (frontend); scope grammar (`national|region:<name>|branch:<id>|equipment:<id>|mywork`) is identical across T1 (parse), T6 (endpoint), T7 (scope.ts default), and T9/T10 (`target_scope`/breadcrumb navigation).
