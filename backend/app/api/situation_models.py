"""Response models for `GET /api/situation` (Plan 10 Task 1).

Every field/type below is defined ONCE here and imported unchanged by every
later situation task (verdict summarizer, leaf/aggregate feed builders,
secondary rail, and the endpoint itself) — mirrors the Pydantic style of
`app.api.overview`/`app.api.alerts` (plain `BaseModel` subclasses, no extra
config).
"""

from enum import StrEnum

from pydantic import BaseModel


class ScopeLevel(StrEnum):
    NATIONAL = "national"
    REGION = "region"
    BRANCH = "branch"
    EQUIPMENT = "equipment"
    MYWORK = "mywork"


class ScopeOut(BaseModel):
    level: str
    id: str


class CrumbOut(BaseModel):
    """`scope` is the raw `?scope=` value to navigate to (never a display id)."""

    label: str
    scope: str


class KpiOut(BaseModel):
    label: str
    value: str
    tone: str
    # Optional one-line explanation of how `value` was arrived at, rendered
    # under the stat (ICP review 2026-09-08: the economic buyer asked for the
    # method beside the number, and a savings figure they cannot reconstruct
    # is worth less to them than a smaller one they can). `None` for KPIs that
    # are a plain count and need no method.
    detail: str | None = None


class VerdictOut(BaseModel):
    title: str
    score: float
    band: str
    trend_delta: float | None = None
    trend_label: str | None = None
    sentence: str
    meta: dict[str, str] = {}
    kpis: list[KpiOut] = []


class EvidenceRef(BaseModel):
    branch_id: int
    system: str


class ActionRef(BaseModel):
    kind: str
    label: str
    alert_id: int | None = None
    insight_id: int | None = None
    branch_id: int | None = None


class FeedItemOut(BaseModel):
    id: str
    kind: str
    severity: str
    title: str
    context: str
    narration: str | None = None
    recommended_action: str | None = None
    eta_label: str | None = None
    # Fit quality of the trend regression behind a `kind="forecast"` item,
    # 0..1, straight from the finding's `details["confidence"]` (the R² the
    # forecaster already computes). Exposed per the ICP review 2026-09-08: the
    # engine has always computed this and the UI discarded it, while the
    # operations buyer asked for the horizon AND its accuracy on the alert
    # itself rather than in the pitch. `None` for every non-forecast kind.
    confidence: float | None = None
    value_ils: int | None = None
    score: float | None = None
    band: str | None = None
    target_scope: str | None = None
    evidence: EvidenceRef | None = None
    primary_action: ActionRef | None = None
    # Deep-link target lens for a `kind="pattern"` item's "הצג פירוט"/convert actions (Plan 10
    # review A.4): "energy" for an `InsightCategory.ENERGY` card, "insights" for every other
    # insight pattern-item, `None` for non-pattern (`scope`/leaf) items, which don't deep-link
    # to a lens at all.
    lens: str | None = None


class ChildTileOut(BaseModel):
    label: str
    score: float | None = None
    band: str | None = None
    target_scope: str
    count: int | None = None


class WorkStatusOut(BaseModel):
    open: int
    in_progress: int
    done: int
    mode: str


class RailOut(BaseModel):
    children_title: str
    children: list[ChildTileOut] = []
    work: WorkStatusOut


class BandDistributionOut(BaseModel):
    """How many in-scope branches sit in each health band (fleet snapshot)."""

    green: int = 0
    orange: int = 0
    red: int = 0


class BreakdownRowOut(BaseModel):
    """One row of the snapshot's structural breakdown — a region (national
    scope) or a building system (region scope). `count` is that row's branch
    count (national) or open-issue count (region)."""

    label: str
    score: float
    band: str
    count: int


class ActivityItemOut(BaseModel):
    """One recently-opened alert in the snapshot's activity list, already
    scoped to `branch_ids`. `kind` is a Hebrew severity label."""

    title: str
    branch_name: str
    when_label: str
    kind: str


class CoverageOut(BaseModel):
    branches: int = 0
    monitoring_points: int = 0
    gateways_online: int = 0


class SnapshotOut(BaseModel):
    """Aggregate-scope (national/region) fleet snapshot — the density win for
    healthy states where the action feed is empty. Every field is computed
    ONLY over the endpoint-resolved `branch_ids` (region-scoped), never the
    whole fleet. `None` at leaf/mywork scopes."""

    band_distribution: BandDistributionOut
    breakdown_title: str
    breakdown: list[BreakdownRowOut] = []
    recent_activity: list[ActivityItemOut] = []
    coverage: CoverageOut


class BranchTileOut(BaseModel):
    """One branch in the situation view's branch picker + traffic-light grid
    (רמזור סניפים). Populated ONLY at aggregate scopes (national/region), and
    ONLY over the endpoint-resolved `branch_ids` — same anti-leak contract as
    the snapshot: a regional manager's list never carries another region's
    branch. Empty at leaf/mywork. `band` is the branch's health band
    (green/orange/red) straight from `branch_scores`, driving the traffic
    light. One scoped source backs BOTH the picker and the grid."""

    branch_id: int
    name: str
    region: str
    score: float
    band: str


class SituationOut(BaseModel):
    scope: ScopeOut
    breadcrumb: list[CrumbOut]
    verdict: VerdictOut
    feed: list[FeedItemOut]
    rail: RailOut
    # Aggregate scopes (national/region) only; `None` for leaf/mywork.
    snapshot: SnapshotOut | None = None
    # Aggregate scopes only, scoped to `branch_ids` (anti-leak); empty at
    # leaf/mywork. Backs both the branch picker and the traffic-light grid.
    branches: list[BranchTileOut] = []
