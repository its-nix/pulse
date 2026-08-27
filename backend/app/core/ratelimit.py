"""Shared IP-keyed rate limiter for the credential-guessing/enumeration-
sensitive endpoints (login, signup, password reset).

Defense-in-depth alongside the existing per-account lockout
(`app.services.auth.MAX_FAILED_ATTEMPTS`) and per-email throttling
(`app.api.signup`/`app.api.password_reset`'s `_recently_requested`), neither
of which bounds how fast a single IP can hit these endpoints across many
distinct accounts/emails. In-memory storage is sufficient here: the backend
runs as a single process (`deploy/docker-compose.yml` has one `backend`
service, no horizontal scaling), so there's no cross-instance state to share.

Keyed on `get_remote_address`, which reads `request.client.host` — accurate
only because `backend/Dockerfile`'s uvicorn command passes
`--proxy-headers --forwarded-allow-ips='*'`, so it trusts the
`X-Forwarded-For` Caddy sets. Trusting `*` is safe specifically because the
backend container has no host port mapping (see `docker-compose.yml`) — the
only peer that can ever reach `backend:8000` is the `caddy` container.
"""

import os

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

# Disabled under pytest (mirrors `app.main.should_start_scheduler`'s
# ENV=test gate): the in-memory limiter's counters live for the whole test
# process, not per-test, so dozens of tests posting to the same endpoint
# within a minute would otherwise 429 each other regardless of which test
# file runs. `os.environ` (not `settings.env`, which may already be frozen)
# is read fresh here because `tests/conftest.py` sets `ENV=test` in a
# session-scoped fixture BEFORE `app.main`/this module are first imported.
_enabled = os.environ.get("ENV", settings.env) != "test"

limiter = Limiter(key_func=get_remote_address, enabled=_enabled)
