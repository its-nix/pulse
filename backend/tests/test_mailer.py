"""SMTP mailer seam tests (Plan 12 Task 1). No real network call is ever
made — `smtplib.SMTP` is replaced by a fake that records what it was
asked to do, mirroring `tests/test_notify_transport.py`'s
`monkeypatch.setattr("app.notify.transport.webpush", fake_webpush)`
pattern for `send_web_push`.
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.mail import mailer as mailer_module
from app.mail.mailer import DisabledMailer, SMTPMailer, get_mailer, signup_enabled


class FakeSMTP:
    """Records constructor args + every call made on the instance, in
    order, instead of talking to a real server."""

    instances: list[FakeSMTP] = []

    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self.calls: list[str] = []
        self.login_args: tuple[str, str] | None = None
        self.sent_message = None
        FakeSMTP.instances.append(self)

    def starttls(self) -> None:
        self.calls.append("starttls")

    def login(self, username: str, password: str) -> None:
        self.calls.append("login")
        self.login_args = (username, password)

    def send_message(self, msg) -> None:
        self.calls.append("send_message")
        self.sent_message = msg

    def quit(self) -> None:
        self.calls.append("quit")


@pytest.fixture(autouse=True)
def _reset_fake_smtp(monkeypatch: pytest.MonkeyPatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(mailer_module.smtplib, "SMTP", FakeSMTP)
    yield


@pytest.fixture(autouse=True)
def _default_smtp_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    monkeypatch.setattr(settings, "smtp_starttls", True)
    yield


def test_get_mailer_disabled_when_smtp_host_empty():
    assert isinstance(get_mailer(), DisabledMailer)


def test_get_mailer_enabled_when_smtp_host_set(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    assert isinstance(get_mailer(), SMTPMailer)


def test_disabled_mailer_enabled_is_false():
    assert DisabledMailer().enabled() is False


def test_smtp_mailer_enabled_is_true():
    assert SMTPMailer().enabled() is True


@pytest.mark.asyncio
async def test_disabled_mailer_send_raises():
    with pytest.raises(RuntimeError):
        await DisabledMailer().send(to="a@x.com", subject="s", text="t")


def test_signup_enabled_false_by_default():
    assert signup_enabled() is False


def test_signup_enabled_true_when_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    assert signup_enabled() is True


@pytest.mark.asyncio
async def test_smtp_mailer_send_builds_message_and_sends(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 2525)
    monkeypatch.setattr(settings, "smtp_from", "noreply@pdm.example.com")

    await SMTPMailer().send(to="user@example.com", subject="קוד אימות", text="הקוד שלך: ABCD1234")

    assert len(FakeSMTP.instances) == 1
    smtp = FakeSMTP.instances[0]
    assert smtp.host == "smtp.example.com"
    assert smtp.port == 2525
    assert smtp.calls == ["starttls", "send_message", "quit"]
    assert smtp.sent_message["From"] == "noreply@pdm.example.com"
    assert smtp.sent_message["To"] == "user@example.com"
    assert smtp.sent_message["Subject"] == "קוד אימות"
    body = smtp.sent_message.get_content()
    assert "ABCD1234" in body


@pytest.mark.asyncio
async def test_smtp_mailer_send_skips_starttls_when_disabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_starttls", False)

    await SMTPMailer().send(to="user@example.com", subject="s", text="t")

    smtp = FakeSMTP.instances[0]
    assert "starttls" not in smtp.calls
    assert smtp.calls == ["send_message", "quit"]


@pytest.mark.asyncio
async def test_smtp_mailer_send_skips_login_when_no_username(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_username", "")

    await SMTPMailer().send(to="user@example.com", subject="s", text="t")

    smtp = FakeSMTP.instances[0]
    assert "login" not in smtp.calls


@pytest.mark.asyncio
async def test_smtp_mailer_send_logs_in_when_username_set(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_username", "svc-account")
    monkeypatch.setattr(settings, "smtp_password", "hunter2")

    await SMTPMailer().send(to="user@example.com", subject="s", text="t")

    smtp = FakeSMTP.instances[0]
    assert "login" in smtp.calls
    assert smtp.login_args == ("svc-account", "hunter2")
    # login happens after starttls, before send_message
    assert smtp.calls == ["starttls", "login", "send_message", "quit"]


@pytest.mark.asyncio
async def test_smtp_mailer_send_quits_even_on_send_failure(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")

    class FailingSMTP(FakeSMTP):
        def send_message(self, msg) -> None:
            self.calls.append("send_message")
            raise RuntimeError("boom")

    monkeypatch.setattr(mailer_module.smtplib, "SMTP", FailingSMTP)

    with pytest.raises(RuntimeError):
        await SMTPMailer().send(to="user@example.com", subject="s", text="t")

    smtp = FakeSMTP.instances[0]
    assert "quit" in smtp.calls
