"""ORM models. Import all model modules here so Alembic sees them."""

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.approved_email import ApprovedEmail
from app.models.audit import AuditLog
from app.models.finding import Finding, FindingKind, FindingSeverity
from app.models.fleet import (
    Branch,
    BranchSize,
    BuildingSystem,
    Equipment,
    MonitoringPoint,
    PointSource,
    Region,
)
from app.models.ingest import IngestToken
from app.models.insight import INSIGHT_ICONS, INSIGHT_LABELS, InsightCard, InsightCategory
from app.models.notification import MuteRule, NotificationDelivery, OutboxMessage
from app.models.oauth_state import OAuthState
from app.models.reading import Reading
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.score_snapshot import ScoreSnapshot
from app.models.signup import EmailVerificationCode, PasswordResetSession, SignupSession
from app.models.threshold import ThresholdConfig
from app.models.user import AuthSession, Role, User
from app.models.workorder import (
    Assignee,
    AssigneeKind,
    Discipline,
    WorkOrder,
    WorkOrderStatus,
    WorkOrderType,
)

__all__ = [
    "Alert",
    "AlertSeverity",
    "AlertStatus",
    "ApprovedEmail",
    "Assignee",
    "AssigneeKind",
    "AuditLog",
    "AuthSession",
    "Branch",
    "BranchSize",
    "BuildingSystem",
    "Discipline",
    "EmailVerificationCode",
    "Equipment",
    "Finding",
    "FindingKind",
    "FindingSeverity",
    "INSIGHT_ICONS",
    "IngestToken",
    "INSIGHT_LABELS",
    "InsightCard",
    "InsightCategory",
    "MonitoringPoint",
    "MuteRule",
    "NotificationDelivery",
    "OAuthState",
    "OutboxMessage",
    "PasswordResetSession",
    "PointSource",
    "Reading",
    "Region",
    "Role",
    "ScenarioRun",
    "ScenarioStatus",
    "ScoreSnapshot",
    "SignupSession",
    "ThresholdConfig",
    "User",
    "WorkOrder",
    "WorkOrderStatus",
    "WorkOrderType",
]
