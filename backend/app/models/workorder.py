"""Work orders + assignees: spec §4.3 work-plan module (Plan 6 Task 2).

`Discipline` is the work-plan module's own taxonomy (PRD §4.3 day-strip
headers: מיזוג אוויר | חשמל ולוחות | UPS וגנרטור | אינסטלציה | תאורה ומבנה) —
distinct from `app.models.fleet.BuildingSystem` (the simulator/rule-engine's
monitoring taxonomy: hvac | electrical | ups | environment). Task 3's
service-call auto-assignment derives a WorkOrder's discipline from its
triggering alert's `equipment.system`, via `SYSTEM_TO_DISCIPLINE` below —
documented here since this module owns both enums and their relationship
(work-plan Global Constraints "System→discipline mapping"):

    BuildingSystem.HVAC        -> Discipline.HVAC          (מיזוג אוויר)
    BuildingSystem.ELECTRICAL  -> Discipline.ELECTRICAL    (חשמל ולוחות)
    BuildingSystem.UPS         -> Discipline.UPS           (UPS וגנרטור)
    BuildingSystem.ENVIRONMENT -> Discipline.PLUMBING      (אינסטלציה)

`Discipline.LIGHTING_BUILDING` (תאורה ומבנה) has no `BuildingSystem` source —
it exists for manually-planned works only (`POST /api/work-orders`, Task 3),
never auto-assigned from an alert.
"""

import enum
from datetime import date, datetime, time

from sqlalchemy import (
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.fleet import BuildingSystem


def _enum_values(e: type[enum.Enum]) -> list[str]:
    return [m.value for m in e]


class Discipline(enum.StrEnum):
    HVAC = "hvac"
    ELECTRICAL = "electrical"
    UPS = "ups"
    PLUMBING = "plumbing"
    LIGHTING_BUILDING = "lighting_building"


DISCIPLINE_LABELS: dict[Discipline, str] = {
    Discipline.HVAC: "מיזוג אוויר",
    Discipline.ELECTRICAL: "חשמל ולוחות",
    Discipline.UPS: "UPS וגנרטור",
    Discipline.PLUMBING: "אינסטלציה",
    Discipline.LIGHTING_BUILDING: "תאורה ומבנה",
}

SYSTEM_TO_DISCIPLINE: dict[BuildingSystem, Discipline] = {
    BuildingSystem.HVAC: Discipline.HVAC,
    BuildingSystem.ELECTRICAL: Discipline.ELECTRICAL,
    BuildingSystem.UPS: Discipline.UPS,
    BuildingSystem.ENVIRONMENT: Discipline.PLUMBING,
}


class WorkOrderType(enum.StrEnum):
    PREVENTIVE = "preventive"
    INSPECTION = "inspection"
    AI = "ai"


class WorkOrderStatus(enum.StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class AssigneeKind(enum.StrEnum):
    CONTRACTOR = "contractor"
    TECHNICIAN = "technician"


class Assignee(Base):
    """A person/company a WorkOrder can be assigned to (PRD §4.3 work-card "assignee").

    `disciplines`/`regions` are JSONB lists of plain strings (`Discipline` /
    `app.models.fleet.Region` `.value`s), not PG array/enum columns — one
    Assignee can legitimately serve several disciplines and/or regions (e.g.
    a national single-discipline contractor, or an in-house technician
    covering every discipline in their own region — see `app.seed`'s
    `SEED_ASSIGNEES` for both patterns). Validated at seed/write time by the
    seeder and by Task 3's assignment logic, not at the DB level — see
    `app.models.notification` module docstring for this project's rationale
    on minimizing PG enum surface.

    `user_id` links a `kind=technician` Assignee to its login `User` account.
    Added now (ahead of Task 3) to avoid a second migration: Task 3 uses it
    to restrict a technician's `PATCH /api/work-orders/{id}` to only work
    orders assigned to *them* (assigned-only enforcement, brief/mandate).
    Nullable: contractor assignees never log in, and not every technician
    Assignee row need be linked to a User.
    """

    __tablename__ = "assignees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[AssigneeKind] = mapped_column(
        Enum(AssigneeKind, name="assignee_kind", values_callable=_enum_values)
    )
    disciplines: Mapped[list[str]] = mapped_column(JSONB, default=list)
    regions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), default=None
    )


class WorkOrder(Base):
    """A single planned/in-progress/done piece of work on the day strip (PRD §4.3).

    `alert_id` is unique + nullable: a work order created manually (Task 3
    `POST /api/work-orders`) carries no alert; one created via the
    "פתח קריאת שירות" service-call flow (`type=ai`) carries exactly one, and
    the uniqueness means an already-serviced alert can never get a second
    work order (Task 3's 409 check reads this constraint's shadow — the DB
    is the backstop). `(branch_id, day)` is composite-indexed (not just each
    column singly) because that pair is exactly the work-plan day-strip
    query's filter (`GET /api/branches/{id}/work-plan?day=...`, Task 3).
    """

    __tablename__ = "work_orders"
    __table_args__ = (Index("ix_work_orders_branch_day", "branch_id", "day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column(Date, index=True)
    discipline: Mapped[Discipline] = mapped_column(
        Enum(Discipline, name="discipline", values_callable=_enum_values)
    )
    type: Mapped[WorkOrderType] = mapped_column(
        Enum(WorkOrderType, name="work_order_type", values_callable=_enum_values)
    )
    status: Mapped[WorkOrderStatus] = mapped_column(
        Enum(WorkOrderStatus, name="work_order_status", values_callable=_enum_values),
        default=WorkOrderStatus.PLANNED,
        index=True,
    )
    window_start: Mapped[time] = mapped_column(Time)
    window_end: Mapped[time] = mapped_column(Time)
    duration_est_min: Mapped[int] = mapped_column(Integer)
    assignee_id: Mapped[int] = mapped_column(ForeignKey("assignees.id", ondelete="CASCADE"))
    supervisor: Mapped[str | None] = mapped_column(String(128), default=None)
    execution_notes: Mapped[str | None] = mapped_column(Text, default=None)
    alert_id: Mapped[int | None] = mapped_column(
        ForeignKey("alerts.id", ondelete="CASCADE"), unique=True, default=None
    )
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
