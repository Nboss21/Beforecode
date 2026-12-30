import logging
import smtplib
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.modules.identity import email as identity_email
from app.modules.identity.schemas import (
    ChangePasswordIn,
    ProfileUpdateIn,
    RegisterIn,
    VerifyEmailIn,
)


def test_register_schema_valid_and_strips_name():
    data = RegisterIn(
        full_name="  Abebe Bikila  ",
        email="Abebe@astu.edu.et",
        password="Unique!LongPassword2026",
    )
    assert data.full_name == "Abebe Bikila"
    assert data.email == "Abebe@astu.edu.et"


def test_register_schema_rejects_short_and_common_passwords():
    with pytest.raises(ValidationError):
        RegisterIn(
            full_name="Abebe Bikila",
            email="abebe@astu.edu.et",
            password="short1234",
        )

    for weak in ("password123", "PASSWORD123", "1234567890", "qwerty12345"):
        with pytest.raises(ValidationError):
            RegisterIn(
                full_name="Abebe Bikila",
                email="abebe@astu.edu.et",
                password=weak,
            )


def test_register_schema_rejects_blank_name_and_bad_email():
    with pytest.raises(ValidationError):
        RegisterIn(
            full_name="   ",
            email="abebe@astu.edu.et",
            password="Unique!LongPassword2026",
        )

    with pytest.raises(ValidationError):
        RegisterIn(
            full_name="Abebe Bikila",
            email="not-an-email",
            password="Unique!LongPassword2026",
        )


def test_change_password_schema_enforces_policy():
    with pytest.raises(ValidationError):
        ChangePasswordIn(old_password="old-secret-pw", new_password="password123")

    ok = ChangePasswordIn(
        old_password="old-secret-pw",
        new_password="Another!StrongPassword2026",
    )
    assert ok.new_password == "Another!StrongPassword2026"


def test_verify_email_schema_rejects_blank_token():
    with pytest.raises(ValidationError):
        VerifyEmailIn(token="   ")


def test_profile_update_allows_arbitrary_academic_year_and_forbids_role_fields():
    ok_study_year = ProfileUpdateIn(academic_year=3, department="SWE")
    assert ok_study_year.academic_year == 3

    ok_calendar_year = ProfileUpdateIn(academic_year=2026, skills=["Python"])
    assert ok_calendar_year.academic_year == 2026

    with pytest.raises(ValidationError):
        ProfileUpdateIn(roles=["admin"])

    with pytest.raises(ValidationError):
        ProfileUpdateIn(affiliation_status="affiliated")


def test_email_unconfigured_returns_false_without_connecting(monkeypatch):
    monkeypatch.setattr(identity_email.settings, "smtp_host", "")
    smtp_cls = MagicMock()
    monkeypatch.setattr(identity_email.smtplib, "SMTP", smtp_cls)

    sent = identity_email.send_verification_email(
        "student@astu.edu.et",
        "https://app.example/verify-email?token=secret-tok",
    )
    assert sent is False
    smtp_cls.assert_not_called()


def test_email_brevo_starttls_flow(monkeypatch):
    monkeypatch.setattr(identity_email.settings, "smtp_host", "smtp-relay.brevo.com")
    monkeypatch.setattr(identity_email.settings, "smtp_port", 587)
    monkeypatch.setattr(identity_email.settings, "smtp_user", "brevo-user")
    monkeypatch.setattr(identity_email.settings, "smtp_password", "brevo-secret-pw")
    monkeypatch.setattr(identity_email.settings, "smtp_from", "noreply@beforecode.app")
    monkeypatch.setattr(identity_email.settings, "smtp_starttls", True)

    client = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = client
    cm.__exit__.return_value = False
    smtp_cls = MagicMock(return_value=cm)
    monkeypatch.setattr(identity_email.smtplib, "SMTP", smtp_cls)

    sent = identity_email.send_verification_email(
        "student@astu.edu.et",
        "https://app.example/verify-email?token=secret-verify-token",
    )
    assert sent is True
    smtp_cls.assert_called_once_with("smtp-relay.brevo.com", 587, timeout=10)
    assert client.ehlo.call_count == 2
    client.starttls.assert_called_once_with()
    client.login.assert_called_once_with("brevo-user", "brevo-secret-pw")
    client.send_message.assert_called_once()


def test_email_mailpit_plain_smtp_flow(monkeypatch):
    monkeypatch.setattr(identity_email.settings, "smtp_host", "mail")
    monkeypatch.setattr(identity_email.settings, "smtp_port", 1025)
    monkeypatch.setattr(identity_email.settings, "smtp_user", "")
    monkeypatch.setattr(identity_email.settings, "smtp_password", "")
    monkeypatch.setattr(identity_email.settings, "smtp_from", "noreply@beforecode.local")
    monkeypatch.setattr(identity_email.settings, "smtp_starttls", False)

    client = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = client
    cm.__exit__.return_value = False
    smtp_cls = MagicMock(return_value=cm)
    monkeypatch.setattr(identity_email.smtplib, "SMTP", smtp_cls)

    sent = identity_email.send_lockout_email("student@astu.edu.et", lock_minutes=15)
    assert sent is True
    smtp_cls.assert_called_once_with("mail", 1025, timeout=10)
    client.starttls.assert_not_called()
    client.login.assert_not_called()
    client.send_message.assert_called_once()


def test_email_failure_returns_false_and_redacts_logs(monkeypatch, caplog):
    monkeypatch.setattr(identity_email.settings, "smtp_host", "smtp-relay.brevo.com")
    monkeypatch.setattr(identity_email.settings, "smtp_port", 587)
    monkeypatch.setattr(identity_email.settings, "smtp_user", "brevo-user")
    monkeypatch.setattr(identity_email.settings, "smtp_password", "super-secret-smtp-pass")
    monkeypatch.setattr(identity_email.settings, "smtp_from", "noreply@beforecode.app")
    monkeypatch.setattr(identity_email.settings, "smtp_starttls", True)

    def _boom(*args, **kwargs):
        raise smtplib.SMTPAuthenticationError(
            535, b"bad auth super-secret-smtp-pass for secret-verify-token"
        )

    monkeypatch.setattr(identity_email.smtplib, "SMTP", _boom)
    monkeypatch.setattr(identity_email.logger, "disabled", False)

    with caplog.at_level(logging.WARNING, logger="beforecode.email"):
        sent = identity_email.send_verification_email(
            "sensitive.student@astu.edu.et",
            "https://app.example/verify-email?token=secret-verify-token",
        )
    assert sent is False
    assert "Email delivery failed via SMTP" in caplog.text
    for sensitive in (
        "super-secret-smtp-pass",
        "secret-verify-token",
        "sensitive.student@astu.edu.et",
        "https://app.example",
        "brevo-user",
    ):
        assert sensitive not in caplog.text
