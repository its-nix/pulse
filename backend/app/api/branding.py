"""UI branding the frontend reads at startup (`GET /api/branding`): product
name, organisation name, whether to show the partner logo, and an optional
one-line data notice. Unauthenticated, because the login screen and the page
title need it before anyone signs in; it carries only display strings.

Driven by `settings.brand_*` so the public demo's neutral branding is a
settings change, not a separate frontend build. The defaults are the
current branding, so the private instance is unchanged.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter(prefix="/api/branding")


class Branding(BaseModel):
    product_name: str
    org_name: str
    partner_logo: bool
    data_notice: str


@router.get("", response_model=Branding)
async def branding() -> Branding:
    return Branding(
        product_name=settings.brand_product_name,
        org_name=settings.brand_org_name,
        partner_logo=settings.brand_partner_logo,
        data_notice=settings.brand_data_notice,
    )
