"""Demo scenario CLI: trigger/abort/list/reset without the API/UI (spec §4.7
"also usable via CLI"). Runnable as `python -m app.demo.cli <command> ...`.

Each subcommand opens its own session (`app.core.db.SessionLocal`, same
pattern as `app.engine.seed_thresholds`'s `__main__` block) and exits
nonzero on any error, printing the reason to stderr — a scripted/CI caller
can check the exit code without parsing stdout.

Actor convention: `trigger` needs a real `User.id` for `ScenarioRun
.created_by` (a non-nullable FK) — there is no "system" pseudo-user in this
project's `users` table (every row is a real login account, see
`app.seed`), so the CLI resolves the first `national_manager` user by id and
attributes the trigger to them (their username ends up as the audit actor,
via `service.trigger`'s own resolution — see that module's docstring).
`abort` and `reset`, which don't need a "creator" identity, write their own
supplementary audit trail with `actor=None` instead — the same convention
`app.demo.service.abort`/`complete_recovery` already use for the tick's own
auto-recovery hook (T1 precedent), extended here to mean "no HTTP-authenticated
caller in play" for CLI-driven actions specifically. `reset`'s audit row is
written by `app.api.demo.perform_reset` (shared with the API route) with
`actor=None` for exactly this reason.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.demo import service
from app.demo.storylines import STORYLINES
from app.models.scenario import ScenarioRun, ScenarioStatus
from app.models.user import Role, User

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]


def _default_session_factory() -> SessionFactory:
    from app.core.db import SessionLocal

    return SessionLocal


def _now() -> datetime:
    return datetime.now(UTC)


async def _resolve_cli_user(db: AsyncSession) -> User | None:
    stmt = select(User).where(User.role == Role.NATIONAL_MANAGER).order_by(User.id)
    return (await db.execute(stmt)).scalars().first()


async def _cmd_list(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    async with session_factory() as db:
        runs = await service.active_runs(db)
        if not runs:
            print("No active or recovering scenario runs.")
            return 0
        for r in runs:
            print(
                f"{r.id}\t{r.storyline}\t{r.status.value}\tbranch={r.branch_id}\t"
                f"equipment={r.equipment_id}\twarp={r.warp_factor}\t"
                f"started_at={r.started_at.isoformat()}"
            )
    return 0


async def _cmd_trigger(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    if args.storyline not in STORYLINES:
        print(f"error: unknown storyline {args.storyline!r}", file=sys.stderr)
        return 1

    async with session_factory() as db:
        user = await _resolve_cli_user(db)
        if user is None:
            print(
                "error: no national_manager user exists to attribute this CLI trigger to",
                file=sys.stderr,
            )
            return 1
        try:
            run = await service.trigger(
                db,
                storyline_key=args.storyline,
                branch_id=args.branch_id,
                equipment_id=args.equipment_id,
                warp_factor=args.warp,
                created_by=user.id,
                now=_now(),
            )
        except (service.ScenarioValidationError, service.ScenarioConflictError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(
            f"Triggered run {run.id}: {run.storyline} on branch {run.branch_id} "
            f"(warp x{run.warp_factor}, actor={user.username})"
        )
    return 0


async def _cmd_abort(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    async with session_factory() as db:
        run = await db.get(ScenarioRun, args.run_id)
        if run is None:
            print(f"error: run {args.run_id} not found", file=sys.stderr)
            return 1
        if run.status != ScenarioStatus.ACTIVE:
            print(
                f"error: run {args.run_id} is not active (status={run.status.value})",
                file=sys.stderr,
            )
            return 1
        try:
            if run.equipment_id is None:
                run = await service.abort_outage(db, run, now=_now())
            else:
                run = await service.abort(db, run, now=_now())
        except service.ScenarioValidationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Aborted run {run.id}: status={run.status.value}")
    return 0


async def _cmd_reset(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    from app.api.demo import ResetPhaseError, perform_reset

    # No semantic validation here on purpose: `perform_reset` itself floors
    # `since` at `now - 7d` and rejects a future or naive (no-tzinfo) `since`
    # with `ValueError` (see its "Since floor" / "Since bounds" docstring
    # sections) before any phase runs, and handles/reports mid-run failures,
    # so both callers (this CLI and the API route) get identical protection
    # without duplicating any guard here. The `fromisoformat` parse below is
    # purely syntactic (malformed --since text, e.g. not a real ISO string)
    # and is wrapped so it reports through the CLI's own controlled `error:
    # ...` contract instead of an uncaught traceback -- naive-but-parseable
    # values sail through here and are caught by `perform_reset` above.
    if args.since:
        try:
            since = datetime.fromisoformat(args.since)
        except ValueError as exc:
            print(f"error: invalid --since value {args.since!r}: {exc}", file=sys.stderr)
            return 1
    else:
        since = None
    async with session_factory() as db:
        try:
            counts = await perform_reset(db, since=since, actor=None, now=_now())
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        except ResetPhaseError as exc:
            print(
                f"error: reset failed during phase '{exc.phase}': {exc.original}",
                file=sys.stderr,
            )
            print(
                "Re-running `reset` (same --since) is safe -- see "
                "perform_reset's docstring for what a retry repeats.",
                file=sys.stderr,
            )
            return 1
        print("Reset complete:")
        for key, value in counts.items():
            printed = value.isoformat() if isinstance(value, datetime) else value
            print(f"  {key}: {printed}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.demo.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list active/recovering scenario runs")

    trigger = sub.add_parser("trigger", help="trigger a storyline")
    # No `choices=` here (deliberately): an invalid storyline should surface
    # through `_cmd_trigger`'s own friendly `error: ...` + nonzero exit, not
    # argparse's `SystemExit(2)` — a caller checking the exit code shouldn't
    # need to special-case "argparse rejected it" vs. "the service rejected
    # it" as two different failure shapes.
    trigger.add_argument("--storyline", required=True)
    trigger.add_argument("--branch-id", type=int, required=True)
    trigger.add_argument("--equipment-id", type=int, default=None)
    trigger.add_argument("--warp", type=float, default=2016.0)

    abort = sub.add_parser("abort", help="abort an active run")
    abort.add_argument("run_id", type=int)

    reset = sub.add_parser("reset", help="the logical demo reset")
    reset.add_argument("--since", type=str, default=None, help="ISO timestamp")

    return parser

_HANDLERS: dict[str, Callable[[argparse.Namespace, SessionFactory], Awaitable[int]]] = {
    "list": _cmd_list,
    "trigger": _cmd_trigger,
    "abort": _cmd_abort,
    "reset": _cmd_reset,
}


async def main(
    argv: list[str] | None = None, *, session_factory: SessionFactory | None = None
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    factory = session_factory or _default_session_factory()
    return await _HANDLERS[args.command](args, factory)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
