import smtplib

import pytest

import services.email_service as email_service
from services.email_service import send_email


@pytest.fixture
def real_mode(monkeypatch):
    """As if a real mail account were set up. The mail server is still the fake one."""
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("TEST_EMAILS", "me@example.com, Other@Example.com")
    monkeypatch.setenv("SMTP_EMAIL", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "fake")


@pytest.mark.parametrize("receiver", [
    "customer@mail.test", "", "me@example.com, customer@mail.test",
    "me@example.com\nBcc: customer@mail.test", "xme@example.com",
])
def test_other_addresses_are_refused(real_mode, smtp, receiver):
    assert send_email(receiver, "Hi", "Text") is False
    assert smtp == []


def test_everyone_is_refused_without_a_list(real_mode, smtp, monkeypatch):
    monkeypatch.setenv("TEST_EMAILS", "")
    assert send_email("me@example.com", "Hi", "Text") is False
    assert smtp == []


def test_listed_address_is_sent(real_mode, smtp):
    assert send_email("me@example.com", "Hi", "Text") is True
    assert send_email("other@example.com", "Hi", "Text") is True
    assert smtp == ["me@example.com", "other@example.com"]


@pytest.mark.parametrize("value", [None, "", "true", "flase"])
def test_dry_run_is_the_default(real_mode, smtp, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("DRY_RUN")
    else:
        monkeypatch.setenv("DRY_RUN", value)
    assert send_email("me@example.com", "Hi", "Text") is False
    assert smtp == []


def test_logs_hide_address_and_text(real_mode, monkeypatch, caplog):
    caplog.set_level("DEBUG")

    def broken(*args, **kwargs):
        raise OSError("me@example.com was refused")

    send_email("me@example.com", "My subject", "My text")
    send_email("customer@mail.test", "My subject", "My text")
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", broken)
    assert send_email("me@example.com", "My subject", "My text") is False
    assert len(caplog.records) >= 3
    for secret in ("me@example.com", "customer@mail.test", "My subject", "My text"):
        assert secret not in caplog.text


# --- What a broken connection means. "unknown" must never be sent again. ---

def fake_server(monkeypatch, fail_at, error):
    """A fake mail server that raises error at one step: connect, login, sendmail or quit."""
    log = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            if fail_at == "connect":
                raise error

        def login(self, user, password):
            if fail_at == "login":
                raise error

        def sendmail(self, sender, receiver, message):
            log.append("sendmail")
            if fail_at == "sendmail":
                raise error

        def quit(self):
            log.append("quit")
            if fail_at == "quit":
                raise error

        def close(self):
            log.append("close")

    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", FakeSMTP)
    return log


@pytest.mark.parametrize("fail_at, error, status", [
    ("connect", TimeoutError(), "failed"),
    ("connect", OSError("no route"), "failed"),
    ("login", smtplib.SMTPAuthenticationError(535, b"bad login"), "failed"),
    ("sendmail", smtplib.SMTPSenderRefused(550, b"no", "sender@example.com"), "failed"),
    ("sendmail", smtplib.SMTPRecipientsRefused({"me@example.com": (550, b"no")}), "failed"),
    ("sendmail", smtplib.SMTPDataError(554, b"content refused"), "failed"),
    ("sendmail", TimeoutError(), "unknown"),
    ("sendmail", smtplib.SMTPServerDisconnected("gone"), "unknown"),
    ("quit", TimeoutError(), "sent"),
    ("quit", smtplib.SMTPServerDisconnected("gone"), "sent"),
])
def test_status_depends_on_when_the_connection_breaks(real_mode, monkeypatch, caplog, fail_at, error, status):
    log = fake_server(monkeypatch, fail_at, error)
    found, reason = send_email("me@example.com", "Hi", "Text", with_reason=True)
    assert found == status
    assert "me@example.com" not in reason and "me@example.com" not in caplog.text
    # Old callers still get True or False
    fake_server(monkeypatch, fail_at, error)
    assert send_email("me@example.com", "Hi", "Text") is (status == "sent")
    if fail_at != "connect":
        assert "quit" in log  # the connection is always closed


def test_checks_still_come_first(real_mode, monkeypatch):
    log = fake_server(monkeypatch, "sendmail", TimeoutError())
    assert send_email("customer@mail.test", "Hi", "Text", with_reason=True)[0] == "refused"
    monkeypatch.setenv("DRY_RUN", "true")
    assert send_email("me@example.com", "Hi", "Text", with_reason=True)[0] == "dry_run"
    assert log == []
