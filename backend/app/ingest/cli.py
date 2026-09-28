"""Ingest admin CLI (ingestion spec §4.4, §6): gateway tokens and point
mappings, with no UI. Runnable as `python -m app.ingest.cli <command> ...`.

    issue     --branch ID --name NAME --source replay|device
              Prints the bearer token ONCE; only its SHA-256 is stored.
    revoke    --id TOKEN_ID
    list
    map-point --branch ID --key EQUIPMENT-KEY/PARAM --parameter PARAM
              --source replay|device [--equipment ID] [--rated-current-a AMPS]
    add-branch --name NAME --region REGION [--size small|medium|large]
              [--address TEXT]
              Creates an EMPTY branch (no simulated equipment) for ingest
              points, e.g. the public demo's labelled replay branch; prints
              its id on the last line.

Same shape as `app.demo.cli`: each subcommand opens its own session, and any
error exits nonzero with the reason on stderr. `issue`/`revoke` are
audit-logged with `actor=None` (no HTTP-authenticated caller in play — the
`app.demo.cli` convention).

Instance guard (§5): a source outside `settings.ingest_allowed_sources` is
refused for both `issue` and `map-point`, so a `device` token or point cannot
even be created on the public demo (which allows `replay` only).

`map-point` without `--equipment` finds-or-creates the equipment named by the
key's `<equipment-key>` part on that branch (its label, and
`baseline["ingest_key"]`), with the equipment kind implied by the parameter.
Mapping `panel_current_lN` also creates the `phase_load_lN` sibling (same
source, no key — devices never post it) that ingest derives % load into.
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_token
from app.ingest.service import DERIVED_PHASE_LOAD, TOKEN_PREFIX, allowed_sources
from app.models.audit import AuditLog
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
from app.simulator.catalog import PARAMS

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

_INGEST_SOURCES = (PointSource.REPLAY.value, PointSource.DEVICE.value)

# Equipment kind for a find-or-created ingest equipment, by parameter.
_EQUIPMENT_KIND: dict[str, tuple[BuildingSystem, str]] = {
    "vibration_rms": (BuildingSystem.HVAC, "compressor"),
    **{p: (BuildingSystem.ELECTRICAL, "panel_main") for p in DERIVED_PHASE_LOAD},
}


def _default_session_factory() -> SessionFactory:
    from app.core.db import SessionLocal

    return SessionLocal


def _now() -> datetime:
    return datetime.now(UTC)


def _err(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def _source_refusal(source: str) -> str | None:
    if source in allowed_sources():
        return None
    return (
        f"source {source!r} is not allowed on this instance "
        f"(INGEST_ALLOWED_SOURCES={settings.ingest_allowed_sources!r})"
    )


async def _cmd_issue(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    refusal = _source_refusal(args.source)
    if refusal:
        return _err(refusal)
    async with session_factory() as db:
        if await db.get(Branch, args.branch) is None:
            return _err(f"branch {args.branch} not found")
        secret = TOKEN_PREFIX + secrets.token_urlsafe(32)
        token = IngestToken(
            branch_id=args.branch, name=args.name, source=args.source,
            token_hash=hash_token(secret),
        )
        db.add(token)
        await db.flush()
        db.add(
            AuditLog(
                actor=None,
                action="ingest_token_issued",
                entity=f"ingest_token:{token.id}",
                details={"branch_id": args.branch, "name": args.name, "source": args.source},
            )
        )
        await db.commit()
        print(f"Issued ingest token {token.id} ({args.source}) for branch {args.branch}.")
        print("Store it now; it is not shown again:")
        print(secret)
    return 0


async def _cmd_revoke(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    async with session_factory() as db:
        token = await db.get(IngestToken, args.id)
        if token is None:
            return _err(f"ingest token {args.id} not found")
        if token.revoked_at is None:
            token.revoked_at = _now()
            db.add(
                AuditLog(
                    actor=None,
                    action="ingest_token_revoked",
                    entity=f"ingest_token:{token.id}",
                    details={"branch_id": token.branch_id, "name": token.name},
                )
            )
            await db.commit()
        print(f"Revoked ingest token {token.id} ({token.name}).")
    return 0


async def _cmd_list(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    async with session_factory() as db:
        tokens = (await db.execute(select(IngestToken).order_by(IngestToken.id))).scalars().all()
        if not tokens:
            print("No ingest tokens.")
        for t in tokens:
            print(
                f"{t.id}\t{t.name}\tbranch={t.branch_id}\tsource={t.source}\t"
                f"revoked={t.revoked_at.isoformat() if t.revoked_at else '-'}\t"
                f"last_seen={t.last_seen_at.isoformat() if t.last_seen_at else '-'}\t"
                f"skew_s={t.last_skew_s if t.last_skew_s is not None else '-'}"
            )
    return 0


async def _ensure_point(
    db: AsyncSession, equipment: Equipment, parameter: str, source: str, key: str | None
) -> MonitoringPoint:
    existing = (
        await db.execute(
            select(MonitoringPoint).where(
                MonitoringPoint.equipment_id == equipment.id,
                MonitoringPoint.parameter == parameter,
                MonitoringPoint.source == source,
                MonitoringPoint.external_key.is_(None) if key is None
                else MonitoringPoint.external_key == key,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    spec = PARAMS[parameter]
    point = MonitoringPoint(
        equipment_id=equipment.id, parameter=parameter, unit=spec.unit,
        nominal=spec.nominal, source=source, external_key=key,
    )
    db.add(point)
    await db.flush()
    return point


async def _cmd_map_point(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    refusal = _source_refusal(args.source)
    if refusal:
        return _err(refusal)
    if args.parameter not in PARAMS:
        return _err(f"unknown parameter {args.parameter!r}")
    equipment_key, sep, _ = args.key.partition("/")
    if not sep or not equipment_key:
        return _err("--key must be <equipment-key>/<parameter>")

    async with session_factory() as db:
        if await db.get(Branch, args.branch) is None:
            return _err(f"branch {args.branch} not found")
        taken = (
            await db.execute(
                select(MonitoringPoint.id)
                .join(Equipment, MonitoringPoint.equipment_id == Equipment.id)
                .where(Equipment.branch_id == args.branch, MonitoringPoint.external_key == args.key)
            )
        ).first()
        if taken is not None:
            return _err(f"key {args.key!r} is already mapped on branch {args.branch}")

        if args.equipment is not None:
            equipment = await db.get(Equipment, args.equipment)
            if equipment is None or equipment.branch_id != args.branch:
                return _err(f"equipment {args.equipment} not found on branch {args.branch}")
        else:
            equipment = (
                await db.execute(
                    select(Equipment).where(
                        Equipment.branch_id == args.branch,
                        Equipment.baseline["ingest_key"].astext == equipment_key,
                    )
                )
            ).scalar_one_or_none()
            if equipment is None:
                if args.parameter not in _EQUIPMENT_KIND:
                    return _err(f"no equipment kind known for {args.parameter!r}; pass --equipment")
                system, kind = _EQUIPMENT_KIND[args.parameter]
                equipment = Equipment(
                    branch_id=args.branch, system=system, kind=kind, label=equipment_key,
                    baseline={"ingest_key": equipment_key},
                )
                db.add(equipment)
                await db.flush()
        if args.rated_current_a is not None:
            # a brand-new dict so SQLAlchemy sees the JSONB change
            equipment.baseline = {**equipment.baseline, "rated_current_a": args.rated_current_a}

        point = await _ensure_point(db, equipment, args.parameter, args.source, args.key)
        sibling = DERIVED_PHASE_LOAD.get(args.parameter)
        if sibling is not None:
            await _ensure_point(db, equipment, sibling, args.source, None)
        await db.commit()
        print(
            f"Mapped {args.key!r} -> point {point.id} ({args.parameter}, {args.source}) "
            f"on equipment {equipment.id}, branch {args.branch}."
        )
    return 0


async def _cmd_add_branch(args: argparse.Namespace, session_factory: SessionFactory) -> int:
    async with session_factory() as db:
        taken = (await db.execute(select(Branch.id).where(Branch.name == args.name))).first()
        if taken is not None:
            return _err(f"a branch named {args.name!r} already exists (id {taken[0]})")
        branch = Branch(
            name=args.name, region=Region(args.region), size=BranchSize(args.size),
            address=args.address,
        )
        db.add(branch)
        await db.flush()
        db.add(
            AuditLog(
                actor=None,
                action="ingest_branch_created",
                entity=f"branch:{branch.id}",
                details={"branch_id": branch.id, "name": args.name},
            )
        )
        await db.commit()
        print(f"Created branch {args.name!r} ({args.region}) with no equipment. Its id:")
        print(branch.id)
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.ingest.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    issue = sub.add_parser("issue", help="issue a gateway token (printed once)")
    issue.add_argument("--branch", type=int, required=True)
    issue.add_argument("--name", required=True)
    issue.add_argument("--source", choices=_INGEST_SOURCES, required=True)

    revoke = sub.add_parser("revoke", help="revoke a gateway token")
    revoke.add_argument("--id", type=int, required=True)

    sub.add_parser("list", help="list gateway tokens (never their secrets)")

    mp = sub.add_parser("map-point", help="create a replay/device point with its key")
    mp.add_argument("--branch", type=int, required=True)
    mp.add_argument("--key", required=True, help="<equipment-key>/<parameter>")
    mp.add_argument("--parameter", required=True)
    mp.add_argument("--source", choices=_INGEST_SOURCES, required=True)
    mp.add_argument("--equipment", type=int, default=None)
    mp.add_argument("--rated-current-a", type=float, default=None)

    ab = sub.add_parser("add-branch", help="create an empty branch for ingest points")
    ab.add_argument("--name", required=True)
    ab.add_argument("--region", choices=[r.value for r in Region], required=True)
    ab.add_argument("--size", choices=[s.value for s in BranchSize], default="small")
    ab.add_argument("--address", default="")
    return parser


_COMMANDS = {
    "issue": _cmd_issue,
    "revoke": _cmd_revoke,
    "list": _cmd_list,
    "map-point": _cmd_map_point,
    "add-branch": _cmd_add_branch,
}


async def main(
    argv: list[str] | None = None, *, session_factory: SessionFactory | None = None
) -> int:
    args = _build_parser().parse_args(argv)
    factory = session_factory or _default_session_factory()
    return await _COMMANDS[args.command](args, factory)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
