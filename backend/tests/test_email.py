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
