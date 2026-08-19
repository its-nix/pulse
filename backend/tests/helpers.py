"""Shared test helpers."""

import pyotp
from starlette.requests import Request

from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User


def fake_request() -> Request:
    """A minimal `Request` for calling a `@limiter.limit`-decorated endpoint
    function directly (bypassing HTTP) — some tests invoke e.g.
    `signup_request`/`signup_complete`/`password_reset_request` directly to
    drive true cross-session concurrency (`asyncio.gather` over independent
    DB connections), which the ASGI test client can't express. slowapi's
    wrapper unconditionally touches `request.state` even though the rate
    limiter itself is disabled under `ENV=test` (`app.core.ratelimit`), so a
    real `Request`-shaped object is still required — a bare placeholder
    isn't enough."""
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "client": ("testclient", 0),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )


async def login_as(
    client,
    db,
    role: Role,
    region: str | None = None,
    username: str = "u1",
    password: str = "pass123!",
) -> None:
    """Create a user with a fresh TOTP secret and log in via the API.

    Sets the session cookie on `client` for subsequent requests.
    """
    secret = new_totp_secret()
    db.add(
        User(
            username=username,
            password_hash=hash_password(password),
            totp_secret=secret,
            role=role,
            region=region,
            display_name="בדיקה",
        )
    )
    await db.commit()
    resp = await client.post(
        "/api/auth/login",
        json={
            "username": username,
            "password": password,
            "totp_code": pyotp.TOTP(secret).now(),
        },
    )
    assert resp.status_code == 200
