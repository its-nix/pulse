"""Shared test helpers."""

import pyotp

from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User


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
