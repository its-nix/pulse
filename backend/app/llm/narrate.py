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

Rate-limit (429) policy — circuit breaker + bounded defer: a `429` is the
ONE exception NOT treated like `None`. On a rate-limited free tier the old
behavior was a storm — every alert in the pass hit the provider, got a 429,
logged a WARNING, and fell back to a template that stuck forever (observed:
~98 429s / 2 min, 453/459 alerts permanently templated). Instead:
  * `OpenCodeProvider` raises `RateLimitedError` on a 429 (logged at DEBUG,
    not WARNING — see `app.llm.opencode`).
  * The FIRST 429 in a pass trips a per-pass circuit breaker (an
    `asyncio.Event`): every remaining alert in the same pass short-circuits
    BEFORE calling the provider, so a rate-limited pass makes at most ~one
    concurrent wave (`_CONCURRENCY`) of doomed calls, not `limit` of them.
    The breaker is a local, so it resets every pass — the next cycle tries
    the provider again (self-healing once the window reopens).
  * A 429'd (deferred) alert is left `explanation = NULL` so a LATER cycle
    re-narrates it with a real LLM answer once the limit resets — NOT
    permanently templated on the first 429.
  * Bounded, so nothing is EVER un-narrated indefinitely: an alert older than
    `_DEFER_MAX_AGE` that is still un-narrated gets a template this pass
    regardless of the breaker. So under a *sustained* outage every alert
    still ends up narrated (by template) within `_DEFER_MAX_AGE`, using the
    cheap age check instead of a per-alert deferral counter column.

Concurrency (bounded batch wall time): the up-to-`limit` primary-provider
calls are issued concurrently via `asyncio.gather` under a semaphore capped
at `_CONCURRENCY` (5), instead of sequentially — sequential calls could take
up to `limit * 2 * OPENCODE_TIMEOUT_S` in the worst case (each row up to two
HTTP round trips, each bounded by `settings.opencode_timeout_s`, env-driven
via `OPENCODE_TIMEOUT_S`, default 60s — see `app/core/config.py`), stalling
the scheduler tick for minutes. Bounding concurrency to 5 drops the worst
case for the default `limit=20` to `ceil(20/5) * 2 * OPENCODE_TIMEOUT_S`
(~8 minutes at the 60s default, vs. the ~80s a since-removed hardcoded 10s
httpx timeout used to bound it — see `.superpowers/sdd/deploy-report.md` for
why 10s proved too short for the resolved production model in practice).
`NarrationContext` objects carry no ORM state (see docstring above), so
building the full list up front and gathering over it is safe; only the DB
writes (`alert.explanation = ...` etc.) happen afterward, sequentially, back
on the rows themselves.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.llm.opencode import OpenCodeProvider, RateLimitedError
from app.llm.provider import LLMProvider, Narration, NarrationContext, TemplateNarrator
from app.models.alert import Alert, AlertStatus
from app.models.finding import Finding
from app.models.fleet import Branch, Equipment

logger = logging.getLogger(__name__)

_DEFAULT_LIMIT = 20
# Bounds worst-case wall time for a narration pass to ~4 sequential provider
# round trips (20 rows / concurrency 5) instead of up to 20 sequential ones —
# see module docstring "Concurrency" section below.
_CONCURRENCY = 5

# How long an alert may stay deferred (explanation NULL) across 429'd cycles
# before this pass templates it unconditionally — the "never un-narrated
# indefinitely" bound (see module docstring "Rate-limit (429) policy"). At the
# 60s tick cadence this is ~10 retry cycles: plenty of chances for a real LLM
# answer once the free-tier window reopens, while guaranteeing a deterministic
# Hebrew explanation within ~10 minutes even under a sustained outage.
_DEFER_MAX_AGE = timedelta(minutes=10)

# Sentinel: the primary provider was rate-limited (429) for this alert and the
# breaker is (now) tripped — distinct from a real Narration or a None result.
_DEFERRED = object()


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

    contexts = [
        NarrationContext(
            alert_title=alert.title,
            parameter=str((finding.details or {}).get("parameter", "")),
            finding_kind=finding.kind.value,
            details=finding.details or {},
            equipment_label=equipment.label,
            equipment_kind=equipment.kind,
            branch_name=branch.name,
            severity=alert.severity.value,
        )
        for alert, finding, equipment, branch in rows
    ]

    semaphore = asyncio.Semaphore(_CONCURRENCY)
    # Per-pass circuit breaker: once any call sees a 429, every remaining call
    # short-circuits before touching the provider, so a rate-limited pass makes
    # at most ~one concurrent wave of doomed calls, not `limit` of them. A
    # local, so it resets next pass (self-healing once the window reopens).
    breaker = asyncio.Event()

    async def _call_primary(context: NarrationContext) -> Narration | object | None:
        async with semaphore:
            if breaker.is_set():
                return _DEFERRED
            try:
                return await primary.narrate(context)
            except RateLimitedError:
                breaker.set()
                return _DEFERRED
            except Exception:
                return None

    # Gather ONLY the provider calls (contexts are ORM-free) — DB writes below
    # stay sequential, applied back onto the already-materialized rows.
    primary_results = await asyncio.gather(*(_call_primary(context) for context in contexts))

    now = datetime.now(UTC)
    count = 0
    deferred = 0
    for (alert, _finding, _equipment, _branch), context, narration in zip(
        rows, contexts, primary_results, strict=True
    ):
        if narration is _DEFERRED:
            # Rate-limited: leave NULL so a later cycle re-narrates with a real
            # LLM answer — UNLESS the alert has been waiting too long, in which
            # case template it now so it's never un-narrated indefinitely.
            if now - alert.opened_at <= _DEFER_MAX_AGE:
                deferred += 1
                continue
            narration = await template.narrate(context)
            source = "template"
        elif narration is None:
            if not primary_is_template:
                logger.warning(
                    "Narration provider returned no result for alert %s; falling back to template",
                    alert.id,
                )
            narration = await template.narrate(context)
            source = "template"
        else:
            source = "template" if primary_is_template else "llm"

        narration = cast(Narration, narration)
        alert.explanation = narration["explanation"]
        alert.recommended_action = narration["recommended_action"]
        alert.narration_source = source
        count += 1

    if deferred:
        # One line per pass (not per call) — a rate-limited free tier must not
        # spam the logs (the storm this whole policy exists to stop).
        logger.debug(
            "Narration rate-limited (429): deferred %d alert(s) to a later cycle", deferred
        )

    await db.commit()
    return count
