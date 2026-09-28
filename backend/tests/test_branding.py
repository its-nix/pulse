"""UI branding (`GET /api/branding`): what the frontend shows as product
name, organisation, partner logo and the "all data is simulated" notice.

Defaults are today's branding, so an instance that sets nothing (the
private tailnet one) looks exactly as before; the public demo overrides them
from its compose file (deploy/public-demo).
"""

import pytest

from app.core.config import settings


@pytest.mark.asyncio
async def test_defaults_are_the_current_branding(client):
    resp = await client.get("/api/branding")
    assert resp.status_code == 200
    assert resp.json() == {
        "product_name": "בניין חכם",
        "org_name": "בנק הפועלים",
        "partner_logo": True,
        "data_notice": "",
    }


@pytest.mark.asyncio
async def test_settings_override_every_field(client, monkeypatch):
    monkeypatch.setattr(settings, "brand_product_name", "Pulse")
    monkeypatch.setattr(settings, "brand_org_name", "בנק לדוגמה")
    monkeypatch.setattr(settings, "brand_partner_logo", False)
    monkeypatch.setattr(settings, "brand_data_notice", "כל הנתונים בהדגמה זו מדומים")
    resp = await client.get("/api/branding")
    assert resp.json() == {
        "product_name": "Pulse",
        "org_name": "בנק לדוגמה",
        "partner_logo": False,
        "data_notice": "כל הנתונים בהדגמה זו מדומים",
    }


@pytest.mark.asyncio
async def test_readable_without_a_session_on_the_public_demo(client, monkeypatch):
    # The login screen and the page title need it before anyone signs in.
    monkeypatch.setattr(settings, "public_demo", True)
    resp = await client.get("/api/branding")
    assert resp.status_code == 200
