"""Web Push subscription API tests (Plan 5 Task 7): subscribe shape
validation + storage, vapid-key exposure.
"""

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.user import Role, User
from tests.helpers import login_as


@pytest.mark.asyncio
async def test_subscribe_stores_subscription_on_user(client, db):
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז", username="dana")
    body = {
        "endpoint": "https://push.example.com/abcd",
        "keys": {"p256dh": "p256dh-value", "auth": "auth-value"},
    }
    resp = await client.post("/api/push/subscribe", json=body)
    assert resp.status_code == 204

    user = (await db.execute(select(User).where(User.username == "dana"))).scalar_one()
    assert user.push_subscription == body


@pytest.mark.asyncio
async def test_subscribe_requires_auth(client):
    body = {
        "endpoint": "https://push.example.com/abcd",
        "keys": {"p256dh": "x", "auth": "y"},
    }
    resp = await client.post("/api/push/subscribe", json=body)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_subscribe_rejects_missing_keys(client, db):
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post("/api/push/subscribe", json={"endpoint": "https://x.example.com"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_rejects_non_url_endpoint(client, db):
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        "/api/push/subscribe",
        json={"endpoint": "not-a-url", "keys": {"p256dh": "a", "auth": "b"}},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_rejects_non_https_endpoint(client, db):
    """Plan 6 Task 5 push hardening: http:// is no longer accepted, only https://."""
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        "/api/push/subscribe",
        json={
            "endpoint": "http://push.example.com/abcd",
            "keys": {"p256dh": "a", "auth": "b"},
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_rejects_oversized_payload(client, db):
    """Plan 6 Task 5 push hardening: the serialized subscription is capped at 4KB."""
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        "/api/push/subscribe",
        json={
            "endpoint": "https://push.example.com/abcd",
            "keys": {"p256dh": "a" * 5000, "auth": "b"},
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_subscribe_accepts_payload_at_the_boundary(client, db):
    """A subscription comfortably under the 4KB cap (a real one is a few
    hundred bytes) must not be rejected — the cap is generous headroom, not
    a trap for legitimate payloads."""
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        "/api/push/subscribe",
        json={
            "endpoint": "https://push.example.com/abcd",
            "keys": {"p256dh": "a" * 200, "auth": "b" * 50},
        },
    )
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_subscribe_rejects_empty_key_values(client, db):
    await login_as(client, db, Role.REGIONAL_MANAGER, region="מרכז")
    resp = await client.post(
        "/api/push/subscribe",
        json={"endpoint": "https://x.example.com", "keys": {"p256dh": "", "auth": "b"}},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_vapid_key_endpoint_returns_configured_key(client, db, monkeypatch):
    monkeypatch.setattr(settings, "vapid_public_key", "the-public-key")
    await login_as(client, db, Role.TECHNICIAN, region="מרכז")
    resp = await client.get("/api/push/vapid-key")
    assert resp.status_code == 200
    assert resp.json() == {"key": "the-public-key"}


@pytest.mark.asyncio
async def test_vapid_key_endpoint_empty_when_unconfigured(client, db, monkeypatch):
    monkeypatch.setattr(settings, "vapid_public_key", "")
    await login_as(client, db, Role.NATIONAL_MANAGER)
    resp = await client.get("/api/push/vapid-key")
    assert resp.status_code == 200
    assert resp.json() == {"key": ""}


@pytest.mark.asyncio
async def test_vapid_key_endpoint_is_public(client, monkeypatch):
    """VAPID public keys are not secret; no session cookie is required."""
    monkeypatch.setattr(settings, "vapid_public_key", "the-public-key")
    resp = await client.get("/api/push/vapid-key")
    assert resp.status_code == 200
    assert resp.json() == {"key": "the-public-key"}
