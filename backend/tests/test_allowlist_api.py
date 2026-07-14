"""Approved-email allowlist admin API tests (Plan 11 Task 4): national-only
RBAC on every route, validation (email format / role / region-per-role /
dup-active), audit rows, email normalization, and the revoke → kill that
email's active Google sessions step (+ the resulting OAuth-denied
integration with Task 3's callback).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

import app.api.oauth as oauth_module
from app.auth.provider import IDClaims
from app.main import app as fastapi_app
from app.models.approved_email import ApprovedEmail, normalize_email
from app.models.audit import AuditLog
from app.models.oauth_state import OAuthState
from app.models.user import AuthSession, Role, User
from tests.helpers import login_as

LIST = "/api/allowlist"
CALLBACK = "/api/auth/google/callback"


class FakeProvider:
    """Minimal `OIDCProvider` double, same shape as `test_oauth_api.py`'s."""

    def __init__(self, *, claims: IDClaims | None = None) -> None:
        self._claims = claims

    def enabled(self) -> bool:
        return True

    def authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        return f"https://accounts.google.com/o/oauth2/v2/auth?state={state}"

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> IDClaims:
        assert self._claims is not None
        return self._claims


def _override_provider(provider: FakeProvider) -> None:
    from app.main import app

    app.dependency_overrides[oauth_module._get_provider] = lambda: provider


@pytest.fixture(autouse=True)
def _clear_provider_override():
    yield
    from app.main import app

    app.dependency_overrides.pop(oauth_module._get_provider, None)


async def _seed_state(client, db, *, state: str = "state-1", nonce: str = "nonce-1",
                       verifier: str = "verifier-1") -> str:
    db.add(OAuthState(state=state, nonce=nonce, code_verifier=verifier,
                       created_at=datetime.now(UTC)))
    await db.commit()
    client.cookies.set(oauth_module._OAUTH_STATE_COOKIE, state)
    return state


async def _add_entry(db, email: str, *, role: Role = Role.TECHNICIAN,
                      region: str | None = None, revoked: bool = False) -> ApprovedEmail:
    entry = ApprovedEmail(
        email=normalize_email(email), role=role, region=region,
        revoked_at=datetime.now(UTC) if revoked else None,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def _google_login(client, db, email: str, *, sub: str = "g-sub") -> User:
    """Drives a real OAuth callback (Task 3) so a `User` is JIT-provisioned
    and an `oauth_login` audit row (with `email`/`user_id`) is written —
    exactly the trail Task 4's revoke-session mapping reads."""
    state = await _seed_state(client, db, state=f"state-{sub}", nonce=f"nonce-{sub}",
                               verifier=f"verifier-{sub}")
    _override_provider(FakeProvider(claims=IDClaims(
        sub=sub, email=email, email_verified=True, raw={"name": "Someone"},
    )))
    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/"
    user = (await db.execute(select(User).where(User.google_sub == sub))).scalar_one()
    return user


# ------------------------------------------------------------------- RBAC --


@pytest.mark.asyncio
async def test_anonymous_401_on_all_routes(client):
    assert (await client.get(LIST)).status_code == 401
    assert (await client.post(LIST, json={"email": "a@b.com", "role": "technician"})
            ).status_code == 401
    assert (await client.delete(f"{LIST}/1")).status_code == 401


@pytest.mark.asyncio
async def test_non_national_403_on_all_routes(client, db):
    entry = await _add_entry(db, "someone@example.com")

    for role, region in (
        (Role.REGIONAL_MANAGER, "צפון"),
        (Role.TECHNICIAN, "צפון"),
        (Role.EXECUTIVE, None),
    ):
        await login_as(client, db, role, region=region, username=f"u-{role.value}")
        assert (await client.get(LIST)).status_code == 403
        assert (await client.post(
            LIST, json={"email": "new@example.com", "role": "technician"}
        )).status_code == 403
        assert (await client.delete(f"{LIST}/{entry.id}")).status_code == 403


@pytest.mark.asyncio
async def test_national_manager_can_use_all_routes(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    assert (await client.get(LIST)).status_code == 200
    r = await client.post(
        LIST, json={"email": "ok@example.com", "role": "technician", "region": "צפון"}
    )
    assert r.status_code == 201
    entry_id = r.json()["id"]
    assert (await client.delete(f"{LIST}/{entry_id}")).status_code == 200


# -------------------------------------------------------------------- GET --


@pytest.mark.asyncio
async def test_list_newest_first_and_shape(client, db):
    older = await _add_entry(db, "older@example.com", role=Role.TECHNICIAN)
    # ensure distinct added_at ordering regardless of clock resolution
    older.added_at = datetime.now(UTC) - timedelta(minutes=5)
    await db.commit()
    newer = await _add_entry(db, "newer@example.com", role=Role.REGIONAL_MANAGER, region="צפון")

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.get(LIST)
    assert r.status_code == 200
    body = r.json()
    assert [row["id"] for row in body][:2] == [newer.id, older.id]

    newer_row = next(row for row in body if row["id"] == newer.id)
    assert newer_row["email"] == "newer@example.com"
    assert newer_row["role"] == "regional_manager"
    assert newer_row["role_label_he"] == "מנהל אזורי"
    assert newer_row["region"] == "צפון"
    assert newer_row["active"] is True
    assert newer_row["revoked_at"] is None
    assert newer_row["added_by_username"] is None


# -------------------------------------------------------------------- POST --


@pytest.mark.asyncio
async def test_post_creates_entry_and_audits(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={
        "email": "New.Hire@Example.com", "role": "regional_manager", "region": "צפון",
    })
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new.hire@example.com"  # normalized
    assert body["role"] == "regional_manager"
    assert body["region"] == "צפון"
    assert body["added_by_username"] == "national"
    assert body["active"] is True

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "allowlist_added"))
    ).scalar_one()
    assert audit.actor == "national"
    assert audit.details["email"] == "new.hire@example.com"
    assert audit.details["role"] == "regional_manager"
    assert audit.details["region"] == "צפון"


@pytest.mark.asyncio
async def test_post_technician_without_region_422(client, db):
    """Region is REQUIRED for technician (Plan 11 whole-plan re-review MED
    fix): `region_filter` scopes technicians by `User.region` exactly like a
    regional manager, so a region-less technician would fail closed to zero
    visible branches and get no notifications (see the module docstring)."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={"email": "tech@example.com", "role": "technician"})
    assert r.status_code == 422
    assert r.json()["detail"] == "region_required"


@pytest.mark.asyncio
async def test_post_technician_with_region_201_persists_region(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(
        LIST, json={"email": "tech@example.com", "role": "technician", "region": "צפון"}
    )
    assert r.status_code == 201
    assert r.json()["region"] == "צפון"


@pytest.mark.asyncio
async def test_post_bad_email_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={"email": "not-an-email", "role": "technician"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_post_bad_role_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={"email": "a@b.com", "role": "ceo"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_post_regional_without_region_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={"email": "a@b.com", "role": "regional_manager"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_post_regional_with_invalid_region_422(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={
        "email": "a@b.com", "role": "regional_manager", "region": "atlantis",
    })
    assert r.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["national_manager", "executive"])
async def test_post_non_regional_with_region_422(client, db, role):
    """`national_manager`/`executive` already see the whole fleet — a region
    is meaningless for them. `technician` is deliberately NOT in this list
    (it moved to the region-REQUIRED side, see
    `test_post_technician_without_region_422`/`test_post_regional_without_region_422`-
    style tests above)."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(LIST, json={"email": "a@b.com", "role": role, "region": "צפון"})
    assert r.status_code == 422
    assert r.json()["detail"] == "region_not_allowed_for_role"


@pytest.mark.asyncio
async def test_post_dup_active_409(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r1 = await client.post(
        LIST, json={"email": "dup@example.com", "role": "technician", "region": "צפון"}
    )
    assert r1.status_code == 201
    r2 = await client.post(
        LIST, json={"email": "DUP@Example.com", "role": "technician", "region": "צפון"}
    )
    assert r2.status_code == 409


@pytest.mark.asyncio
async def test_post_allowed_again_after_revoke(client, db):
    """A previously-revoked entry for the same email doesn't block a fresh
    active one — only an ACTIVE duplicate 409s."""
    await _add_entry(db, "again@example.com", revoked=True)
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(
        LIST, json={"email": "again@example.com", "role": "technician", "region": "צפון"}
    )
    assert r.status_code == 201


@pytest.mark.asyncio
async def test_reactivation_audit_records_previous_role_region(client, db):
    """LOW fix (Task 4 re-review): reactivating a revoked entry at a
    DIFFERENT role/region must record the grant it overwrote (before) on the
    SAME audit row as the new grant (after) — the reactivation is fully
    reconstructable from that one row, without digging up the entry's
    earlier allowlist_added/allowlist_revoked rows."""
    await _add_entry(
        db, "was-regional@example.com", role=Role.REGIONAL_MANAGER, region="צפון", revoked=True,
    )
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    r = await client.post(LIST, json={
        "email": "was-regional@example.com", "role": "technician", "region": "מרכז",
    })
    assert r.status_code == 201

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "allowlist_added"))
    ).scalar_one()
    assert audit.details["reactivated"] is True
    assert audit.details["role"] == "technician"  # after
    assert audit.details["region"] == "מרכז"  # after
    assert audit.details["previous_role"] == "regional_manager"  # before
    assert audit.details["previous_region"] == "צפון"  # before


@pytest.mark.asyncio
async def test_fresh_add_audit_has_no_previous_role_region(client, db):
    """A brand-new (never-before-seen) entry has no "previous" grant to
    record — `previous_role`/`previous_region` must be absent, not present
    with `None`/misleading values, on a non-reactivation add."""
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.post(
        LIST, json={"email": "brand-new@example.com", "role": "technician", "region": "צפון"}
    )
    assert r.status_code == 201

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "allowlist_added"))
    ).scalar_one()
    assert audit.details["reactivated"] is False
    assert "previous_role" not in audit.details
    assert "previous_region" not in audit.details


# ------------------------------------------------------------------ DELETE --


@pytest.mark.asyncio
async def test_delete_sets_revoked_and_audits(client, db):
    entry = await _add_entry(db, "revoke-me@example.com")
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")

    r = await client.delete(f"{LIST}/{entry.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["active"] is False
    assert body["revoked_at"] is not None

    await db.refresh(entry)
    assert entry.revoked_at is not None

    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "allowlist_revoked"))
    ).scalar_one()
    assert audit.actor == "national"
    assert audit.details["email"] == "revoke-me@example.com"


@pytest.mark.asyncio
async def test_delete_nonexistent_404(client, db):
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.delete(f"{LIST}/999999")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_delete_already_revoked_409(client, db):
    entry = await _add_entry(db, "already@example.com", revoked=True)
    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    r = await client.delete(f"{LIST}/{entry.id}")
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_delete_kills_active_google_sessions(client, db):
    """Two independent "browsers": `client` is the national admin's,
    `victim_client` is the revoked user's own — a separate httpx client
    (own cookie jar) rather than juggling a shared jar's single
    `pdm_session` slot, mirroring reality (two different browsers)."""
    await _add_entry(db, "victim@example.com", role=Role.TECHNICIAN)

    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as victim_client:
        victim = await _google_login(victim_client, db, "victim@example.com", sub="g-victim")

        # Victim's session works before revoke.
        me = await victim_client.get("/api/me")
        assert me.status_code == 200

        entry = (
            await db.execute(
                select(ApprovedEmail).where(ApprovedEmail.email == "victim@example.com")
            )
        ).scalar_one()

        await login_as(client, db, Role.NATIONAL_MANAGER, username="national-admin")
        r = await client.delete(f"{LIST}/{entry.id}")
        assert r.status_code == 200

        # DB-level: the victim's AuthSession row is revoked.
        session_row = (
            await db.execute(select(AuthSession).where(AuthSession.user_id == victim.id))
        ).scalar_one()
        assert session_row.revoked_at is not None

        # Endpoint-level: the victim's own cookie no longer authenticates.
        me_after = await victim_client.get("/api/me")
        assert me_after.status_code == 401


@pytest.mark.asyncio
async def test_delete_then_oauth_denied(client, db):
    """Integration with Task 3: once an entry is revoked via this admin API,
    a fresh Google login attempt for that email is denied at the callback
    (reuses Task 3's allowlist-gate check, `find_active`)."""
    await _add_entry(db, "gone@example.com", role=Role.TECHNICIAN)
    entry = (
        await db.execute(select(ApprovedEmail).where(ApprovedEmail.email == "gone@example.com"))
    ).scalar_one()

    await login_as(client, db, Role.NATIONAL_MANAGER, username="national")
    assert (await client.delete(f"{LIST}/{entry.id}")).status_code == 200

    state = await _seed_state(client, db, state="post-revoke", nonce="n", verifier="v")
    _override_provider(FakeProvider(claims=IDClaims(
        sub="g-gone", email="gone@example.com", email_verified=True, raw={},
    )))
    r = await client.get(CALLBACK, params={"code": "c", "state": state}, follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=denied"
    assert "pdm_session" not in r.cookies
