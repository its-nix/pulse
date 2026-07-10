"""Post-`sync_alerts` narration pass (Plan 5 Task 5, spec §4.5, ADR 0002).

`narrate_new_alerts` is wired as a scheduler post-hook, called right after
`app.engine.alerts.sync_alerts` in both `main._run_tick_job` and
`main._run_forecast_job`, wrapped so any exception is logged and swallowed
(never fails the tick/forecast job). It is intentionally decoupled from
`sync_alerts`'s own commit: it picks up work by querying
`Alert.explanation IS NULL AND status = open` rather than being handed a
specific batch, which makes it **self-healing** — an alert that misses a
narration pass (job crashed mid-way, provider hung past the scheduler's own
patience, etc.) simply gets narrated on the *next* cycle, because it still
matches that query. Nothing about alert visibility depends on narration
having run (Task 4's hook: alerts are created with `explanation=None` and
are fully usable that way).

ADR 0002 boundary (structural, not just documented): this module only reads
`Alert`/`Finding`/`Equipment`/`Branch` and UPDATEs `explanation`,
`recommended_action`, `narration_source` on rows that already exist. There is
no `db.add(Alert(...))` anywhere in this file — narration cannot create,
close, or otherwise decide alert existence.

Provider-exception policy (binding, brief's "pick one, test it, document"):
if the LLM provider raises instead of returning `None`, the exception is
caught right at the call site and treated exactly like a `None` result —
the alert still gets narrated by `TemplateNarrator` in the same pass, rather
than being left `NULL` for next cycle. Rationale: a raising provider is a
bug in that provider, not a signal that narration should be deferred, and
the whole point of the fallback is that alerts are never left unexplained
longer than necessary when a deterministic, free alternative exists.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.llm.opencode import OpenCodeProvider
from app.llm.provider import LLMProvider, NarrationContext, TemplateNarrator
from app.models.alert import Alert, AlertStatus
from app.models.finding import Finding
from app.models.fleet import Branch, Equipment

_DEFAULT_LIMIT = 20


async def narrate_new_alerts(db: AsyncSession, *, limit: int = _DEFAULT_LIMIT) -> int:
    """Narrate up to `limit` open, un-narrated alerts (oldest first). Returns count narrated.

    Provider selection: `OpenCodeProvider` when `settings.opencode_api_key`
    is set, else `TemplateNarrator` directly (no key -> fallback silently,
    demo must not require the key). Either way, a `None`/exception result
    from the primary provider falls back to `TemplateNarrator` for that
    alert so every row selected by this call gets narrated.
    """
    stmt = (
        select(Alert, Finding, Equipment, Branch)
        .join(Finding, Alert.finding_id == Finding.id)
        .join(Equipment, Alert.equipment_id == Equipment.id)
        .join(Branch, Alert.branch_id == Branch.id)
        .where(Alert.status == AlertStatus.OPEN, Alert.explanation.is_(None))
        .order_by(Alert.opened_at)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return 0

    primary: LLMProvider = OpenCodeProvider() if settings.opencode_api_key else TemplateNarrator()
    template = TemplateNarrator()
    primary_is_template = isinstance(primary, TemplateNarrator)

    count = 0
    for alert, finding, equipment, branch in rows:
        parameter = str((finding.details or {}).get("parameter", ""))
        context = NarrationContext(
            alert_title=alert.title,
            parameter=parameter,
            finding_kind=finding.kind.value,
            details=finding.details or {},
            equipment_label=equipment.label,
            equipment_kind=equipment.kind,
            branch_name=branch.name,
        )

        source = "template" if primary_is_template else "llm"
        try:
            narration = await primary.narrate(context)
        except Exception:
            narration = None
        if narration is None:
            narration = await template.narrate(context)
            source = "template"

        alert.explanation = narration["explanation"]
        alert.recommended_action = narration["recommended_action"]
        alert.narration_source = source
        count += 1

    await db.commit()
    return count
