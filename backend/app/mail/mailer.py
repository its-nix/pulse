"""SMTP mailer seam (Plan 12 Task 1, spec: self-service allowlisted
registration).

`Mailer` is the Protocol Task 2's `/api/auth/signup/request` sends a
verification code through: `SMTPMailer` talks to a real relay via stdlib
`smtplib`/`email.message.EmailMessage` (deliberately NO new dependency —
this is a plain-text single-recipient send, nothing a third-party mail
library buys us here); `DisabledMailer` is the sentinel returned when no
SMTP host is configured, mirroring `app.auth.google`'s
`_DisabledOIDCProvider` pattern: `enabled()` is False and `send()` raises
defensively rather than silently no-op'ing, because every caller is
expected to gate on `enabled()` (or the module-level `signup_enabled()`
convenience) before ever calling `send()`.

`smtplib.SMTP(...)`/`.starttls()`/`.login()`/`.send_message()`/`.quit()`
are all synchronous, blocking network calls — every one of them runs
inside a single `await asyncio.to_thread(...)` call in `SMTPMailer.send`
so the connect+login+send round trip never blocks the event loop this
app's scheduler and every WebSocket connection share (same rationale as
`app.notify.transport.send_web_push` wrapping `pywebpush`'s sync
`requests` call).

`get_mailer()` is a fresh-per-call factory reading current `settings`,
mirroring `app.auth.google.get_oidc_provider()` / `app.llm.narrate`'s
per-call provider selection: no stale singleton, toggling config takes
effect immediately.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)


class Mailer(Protocol):
    async def send(self, *, to: str, subject: str, text: str) -> None: ...

    def enabled(self) -> bool: ...


class SMTPMailer:
    """Sends plain-text mail via `settings.smtp_*` through stdlib
    `smtplib`. Always enabled — only constructed by `get_mailer()` when
    `settings.smtp_host` is non-empty."""

    def enabled(self) -> bool:
        return True

    async def send(self, *, to: str, subject: str, text: str) -> None:
        msg = EmailMessage()
        msg["From"] = settings.smtp_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        await asyncio.to_thread(self._send_blocking, msg)

    def _send_blocking(self, msg: EmailMessage) -> None:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port)
        try:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
        finally:
            smtp.quit()


class DisabledMailer:
    """Sentinel returned by `get_mailer()` when `settings.smtp_host` is
    empty (the default) — self-service sign-up is off. Callers are
    expected to check `enabled()` (or `signup_enabled()`) first; `send()`
    raises defensively rather than silently no-op'ing, matching
    `app.auth.google._DisabledOIDCProvider`."""

    def enabled(self) -> bool:
        return False

    async def send(self, *, to: str, subject: str, text: str) -> None:
        raise RuntimeError("mailer disabled")


def get_mailer() -> Mailer:
    """Fresh `SMTPMailer` reading current settings when `smtp_host` is
    configured, else `DisabledMailer` — same optional-feature gate as
    `google_oauth_client_id`/`opencode_api_key`/`vapid_private_key`."""
    return SMTPMailer() if settings.smtp_host else DisabledMailer()


def signup_enabled() -> bool:
    """Convenience for `GET /api/auth/signup/enabled` (Task 2) and any
    other caller that only needs the yes/no gate without a mailer
    instance."""
    return get_mailer().enabled()
