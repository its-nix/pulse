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


class SituationOut(BaseModel):
    scope: ScopeOut
    breadcrumb: list[CrumbOut]
    verdict: VerdictOut
    feed: list[FeedItemOut]
    rail: RailOut
