# PdM v0.1 — Plan 3: National Overview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PRD §3 — the national status screen (תמונת מצב ארצית): KPI row, region map with traffic-light branch chips, priority branches, recent-alerts placeholder — plus the Finding model and the §9.1 Health-Score engine it needs. After this plan the app opens to a real, data-backed home screen.

**Architecture:** Scoring (spec §4.3) computes on the fly from open Findings (Plan 5's engine will populate them; until then everything scores 100/green — correct, not fake). The overview API is one aggregate endpoint, region-scoped. Frontend gets the PRD §2 persistent header (security badge, live clock, tab nav) and screen 1, with 60s background refresh (§1.3). Charts aren't needed yet (health rings are SVG).

**Tech Stack:** unchanged (FastAPI + SQLAlchemy/TimescaleDB · React/TS/Vite/Tailwind RTL).

## Global Constraints

- §9.1 scoring verbatim: system score = 100 − Σ(active deductions): critical −30, warning −12, significant-trend −8; floor 0. Branch = weighted mean HVAC 0.35 / electrical 0.25 / ups 0.25 / environment 0.15. National = branch scores weighted by size (small 1, medium 2, large 3). Bands: ≥85 `green`, 70–84 `orange`, <70 `red`.
- Finding severities (frozen enum values): `critical`, `warning`, `trend`. Finding kinds: `rule`, `trend`.
- Header strings verbatim (PRD §2): title "אחזקה חזויה — סניפי בנק הפועלים"; badge "רשת סלולרית נפרדת (APN פרטי) — מנותק מרשת הבנק"; tabs: תמונת מצב | מסך סניף | התראות | תובנות AI | אנרגיה.
- Overview refresh: background poll every 60s; manual navigation must not block on it.
- Region scoping: regional managers get their region's branches only; KPIs computed over the scoped set; national/executive see all.
- All prior plans' constraints bind (frozen enums/keys, conventional commits, alembic enum-drop-in-downgrade, tests measured not estimated).

---

### Task 1: Finding model + migration

**Files:** `backend/app/models/finding.py`, registry update, migration, `backend/tests/test_finding_model.py`

**Interfaces:**
- `FindingSeverity(StrEnum)`: `CRITICAL="critical"`, `WARNING="warning"`, `TREND="trend"`. `FindingKind(StrEnum)`: `RULE="rule"`, `TREND="trend"`.
- `Finding`: `id PK`, `monitoring_point_id FK(monitoring_points.id, ondelete=CASCADE) index`, `kind FindingKind`, `severity FindingSeverity`, `opened_at timestamptz server_default now index`, `closed_at timestamptz nullable`, `details JSONB default dict`. Property-style helper not required; "open" ≡ `closed_at IS NULL` (partial index on that predicate).
- Migration downgrade drops both enums (memory: alembic-enum-downgrade-pitfall) and is roundtrip-verified.
- Tests: roundtrip; open/closed filtering; cascade from monitoring_point.

Commit: `feat: finding model (rule/trend, open/close lifecycle)`

---

### Task 2: Scoring engine (§9.1 verbatim)

**Files:** `backend/app/scoring/__init__.py`, `backend/app/scoring/health.py`, `backend/tests/test_scoring.py`

**Interfaces:**
- `SYSTEM_WEIGHTS: dict[BuildingSystem, float]` = hvac .35 / electrical .25 / ups .25 / environment .15. `SIZE_WEIGHTS: dict[BranchSize, int]` = 1/2/3. `DEDUCTIONS: dict[FindingSeverity, int]` = critical 30 / warning 12 / trend 8.
- `def band(score: float) -> str` → `"green" | "orange" | "red"` per Global Constraints (boundaries: 85→green, 84.99→orange, 70→orange, 69.99→red).
- `async def branch_scores(db, branch_ids: list[int] | None = None) -> dict[int, BranchScore]` — ONE query: open findings joined to point→equipment→branch, grouped; `BranchScore` dataclass: `score: float`, `band: str`, `systems: dict[str, SystemScore]` (`SystemScore`: `score, band, open_critical, open_warning, open_trend`). Branches with no findings score 100 across the board. Score floor 0 per system.
- `def national_score(scores: dict[int, BranchScore], sizes: dict[int, BranchSize]) -> float` — size-weighted mean, 1 decimal.
- **§9.1 worked-example tests (fixtures, exact):**
  1. No findings → branch 100, all systems 100, band green.
  2. One open critical on an HVAC point → hvac 70, others 100 → branch = 70·.35+100·.65 = 89.5 → green (barely).
  3. HVAC critical + warning (70−12=58… i.e. 100−30−12=58) + electrical trend (92) → branch = 58·.35 + 92·.25 + 100·.25 + 100·.15 = 83.3 → orange.
  4. Closed findings don't deduct (same fixture as 2 but closed → 100).
  5. Deduction floor: four criticals on one system → system 0, not negative.
  6. `national_score`: two branches (small 100, large 40) → (100·1+40·3)/4 = 55.0.

Commit: `feat: §9.1 health scoring engine with worked-example fixtures`

---

### Task 3: Overview API

**Files:** `backend/app/api/overview.py`, wire in `main.py`, `backend/tests/test_overview_api.py`

**Interfaces:**
- `GET /api/overview` (auth, region-scoped) →
```json
{
  "kpis": {"national_score": 100.0, "national_band": "green",
            "open_critical": 0, "open_warning": 0,
            "gateways_online": 200, "gateways_total": 200,
            "realized_savings_ils": 0},
  "regions": [{"region": "צפון", "branches": [
      {"id": 1, "name": "סניף ...", "size": "small", "score": 100.0,
       "band": "green", "gateway_online": true}]}],
  "priority_branches": [ {"id":..., "name":..., "region":..., "size":...,
       "score":..., "band":...} ],
  "recent_alerts": []
}
```
- `priority_branches` = 4 lowest scores (ties by name) over the scoped set (PRD §3.3). `recent_alerts` fixed `[]` until Plan 5 (shape reserved). `realized_savings_ils` fixed 0 until Plan 6/8 (documented). Regions array only includes regions visible to the caller; ordering צפון, מרכז, שפלה ודרום, ירושלים.
- Tests: national sees 4 regions/200 branches & KPIs count all; regional manager sees 1 region/46 & scoped KPIs; seeded Finding (critical, on a known branch's hvac point) drops that branch's score & appears in priority_branches[0] and open_critical=1; offline gateway reflected in gateways_online; anonymous 401.

Commit: `feat: national overview aggregate API`

---

### Task 4: Frontend — app shell per PRD §2

**Files:** `frontend/src/shell/Header.tsx`, `frontend/src/shell/TabNav.tsx`, `frontend/src/App.tsx` (router), `frontend/src/shell/Header.test.tsx`

**Interfaces:**
- react-router routes: `/` (תמונת מצב), `/branch` placeholder, `/alerts` placeholder, `/insights` placeholder, `/energy` placeholder — placeholder pages render the tab name + "בקרוב".
- Header (fixed): title + subtitle (spec supplier line "A-Unite · v0.1"), security badge (verbatim string, green pulsing dot — CSS animation, respects `prefers-reduced-motion`), live clock HH:MM:SS (`Asia/Jerusalem` via `Intl.DateTimeFormat`, ticks 1s), tab nav with active-tab red underline; alerts tab shows a counter badge component (value 0 for now, fed later).
- Tests: header renders verbatim strings; clock ticks (fake timers); active tab underline follows route.

Commit: `feat: app shell — header, security badge, live clock, tab navigation`

---

### Task 5: Frontend — national overview screen

**Files:** `frontend/src/overview/OverviewPage.tsx`, `KpiRow.tsx`, `RegionMap.tsx`, `PriorityBranches.tsx`, `RecentAlerts.tsx`, `HealthRing.tsx`, `frontend/src/overview/overview.test.tsx`, `frontend/src/api/types.ts`

**Interfaces:**
- `OverviewPage` fetches `/api/overview` on mount + every 60s (interval cleaned up; stale-while-refresh: keep old data during refetch; show "עודכן לאחרונה HH:MM:SS").
- `KpiRow`: 5 stat tiles per PRD §3.1 (מדד בריאות ארצי with band color; התראות קריטיות פתוחות red-if->0; אזהרות במעקב orange; סניפים מקוונים "198/200" with חריגה highlight when <total; חיסכון ממומש החודש ₪ formatted `Intl.NumberFormat('he-IL')`).
- `RegionMap`: sections per region (PRD order), branch chips (name + colored dot + score), red halo class when band==red; color legend at top (ירוק תקין / כתום במעקב / אדום דורש טיפול); chip click → `navigate('/branch?id=<id>')`.
- `PriorityBranches`: 4 cards with `HealthRing` (SVG circle, stroke-dasharray by score, band color), region + size labels; clickable same as chips.
- `RecentAlerts`: renders items when present; empty state "אין התראות פתוחות" (feeds live in Plan 5).
- Tests (vitest, mocked fetch): KPI values render incl. ₪ formatting; region grouping & order; red-band chip gets halo class; priority list ordering; 401 → redirected to login (via existing auth context).

Commit: `feat: national overview screen (KPIs, region map, priority branches)`

---

### Task 6: Wire-up + smoke

- Rebuild frontend; compose smoke: login as arik → `/` shows 200 branches all green, KPIs 200/200; insert a Finding via SQL (critical, hvac point of a known branch) → refresh shows orange/red chip + priority placement + open_critical=1; delete finding; verify regional login (dana.north) sees only צפון; tick still green in logs. README: no changes expected beyond noting screen 1 exists. Report with real outputs.

Commit: `docs: plan-3 smoke evidence` (or code fixes if smoke finds any)

---

## Self-Review

1. **Spec coverage:** PRD §3.1 KPIs ✔ (T3/T5; savings placeholder documented), §3.2 map/banding/legend/click-through ✔ (T5), §3.3 priority + recent-alerts ✔ (T5, alerts shape reserved), §2 header/badge/clock/tabs ✔ (T4), §9.1 scoring ✔ (T2 worked examples), §1.3 refresh/reduced-motion ✔ (T4/T5). Scoring snapshots (spec §4.3 daily) deferred to Plan 5 when findings actually change — noted.
2. **Placeholder scan:** interfaces are contracts with exact shapes/strings; worked-example arithmetic verified by hand (89.5 green boundary case intentional).
3. **Type consistency:** BuildingSystem/BranchSize reuse Plan 2 enums; Finding severities align with §9.1 deduction table; band boundaries consistent between T2 and T5 chip classes.
