from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.core.deps import CurrentUser
from app.core.errors import BadRequest, Forbidden, Unauthorized
from app.core.security import hash_password, sha256_hex, utc_now
from app.modules.identity import service
from app.modules.identity.schemas import ChangePasswordIn, LoginIn, ProfileUpdateIn, RegisterIn


def _current_user(user_id=None) -> CurrentUser:
    return CurrentUser(
        id=user_id or uuid4(),
        email="student@astu.edu.et",
        email_verified_at=None,
        affiliation_status="unaffiliated",
        roles=frozenset({"student"}),
    )


def test_allowed_domain_and_verification_url(monkeypatch):
    monkeypatch.setattr(service.settings, "allowed_email_domains", "astu.edu.et, astu.et")
    monkeypatch.setattr(service.settings, "app_origin", "http://localhost:5173/")

    assert service.is_allowed_email_domain("Abebe@ASTU.EDU.ET") is True
    assert service.is_allowed_email_domain("abebe@astu.et") is True
    assert service.is_allowed_email_domain("abebe@fake.astu.edu.et") is False
    assert service.is_allowed_email_domain("abebe@gmail.com") is False
    assert service.build_verification_url("tok123") == "http://localhost:5173/verify?token=tok123"


def test_validate_origin(monkeypatch):
    monkeypatch.setattr(service.settings, "app_origin", "https://beforecode.app")

    service.validate_origin("https://beforecode.app")

    for bad_origin in (None, "", "https://evil.example", "http://beforecode.app"):
        with pytest.raises(Forbidden):
            service.validate_origin(bad_origin)


def test_register_duplicate_email_returns_without_mutation(monkeypatch):
    db = MagicMock()
    db.begin.return_value.__enter__.return_value = None
    db.begin.return_value.__exit__.return_value = False

    monkeypatch.setattr(service.repo, "get_user_by_email", MagicMock(return_value=object()))
    create_user_mock = MagicMock()
    send_mail_mock = MagicMock()
    monkeypatch.setattr(service.repo, "create_user", create_user_mock)
    monkeypatch.setattr(service, "send_verification_email", send_mail_mock)

    service.register(
        db,
        RegisterIn(
            full_name="Existing User",
            email="existing@astu.edu.et",
            password="Unique!StrongPassword2026",
        ),
    )

    create_user_mock.assert_not_called()
    send_mail_mock.assert_not_called()


def test_login_commits_lockout_before_raising_and_resets_after_expiry(monkeypatch):
    now = utc_now()
    user = SimpleNamespace(
        id=uuid4(),
        email="abebe@astu.edu.et",
        password_hash=hash_password("Correct!StrongPassword2026"),
        failed_logins=4,
        locked_until=None,
        token_version=0,
    )
    db = MagicMock()
    db.begin.return_value.__enter__.return_value = None
    db.begin.return_value.__exit__.return_value = False

    monkeypatch.setattr(service.repo, "get_user_by_email", MagicMock(return_value=user))
    monkeypatch.setattr(service, "record_audit", MagicMock())
    lock_mail = MagicMock(return_value=True)
    monkeypatch.setattr(service, "send_lockout_email", lock_mail)

    # 5th failure locks the account and sends lockout email after commit
    with pytest.raises(Unauthorized):
        service.login(db, LoginIn(email="abebe@astu.edu.et", password="WrongPassword123"))

    assert user.locked_until is not None and user.locked_until > now
    assert user.failed_logins == 0
    lock_mail.assert_called_once_with("abebe@astu.edu.et", lock_minutes=15)

    # Attempt inside lock window with the CORRECT password is still refused
    lock_mail.reset_mock()
    with pytest.raises(Unauthorized):
        service.login(
            db,
            LoginIn(email="abebe@astu.edu.et", password="Correct!StrongPassword2026"),
        )
    lock_mail.assert_not_called()

    # Once lock expires, user gets a fresh 5-attempt window
    user.locked_until = now - timedelta(seconds=1)
    user.failed_logins = 3
    with pytest.raises(Unauthorized):
        service.login(db, LoginIn(email="abebe@astu.edu.et", password="WrongPassword123"))
    assert user.locked_until is None
    assert user.failed_logins == 1


def test_refresh_reuse_revokes_family_and_commits_before_raising(monkeypatch):
    monkeypatch.setattr(service.settings, "app_origin", "https://beforecode.app")
    family_id = uuid4()
    tok = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        family_id=family_id,
        used_at=utc_now() - timedelta(minutes=1),
        revoked_at=None,
        expires_at=utc_now() + timedelta(days=6),
    )
    db = MagicMock()
    db.begin.return_value.__enter__.return_value = None
    db.begin.return_value.__exit__.return_value = False

    revoke_family = MagicMock(return_value=2)
    monkeypatch.setattr(service.repo, "get_token_by_hash", MagicMock(return_value=tok))
    monkeypatch.setattr(service.repo, "revoke_token_family", revoke_family)
    monkeypatch.setattr(service, "record_audit", MagicMock())

    with pytest.raises(Unauthorized):
        service.refresh(
            db,
            raw_refresh_token="reused-raw-token",
            origin="https://beforecode.app",
        )

    revoke_family.assert_called_once()
    assert revoke_family.call_args.args[1] == family_id
    # Transaction context exited cleanly (exc_type is None -> committed before raising 401)
    assert db.begin.return_value.__exit__.call_args.args[0] is None


def test_change_password_wrong_old_password_returns_400_field_error(monkeypatch):
    user = SimpleNamespace(
        id=uuid4(),
        password_hash=hash_password("RealCurrent!Password2026"),
        token_version=0,
    )
    db = MagicMock()
    db.begin.return_value.__enter__.return_value = None
    db.begin.return_value.__exit__.return_value = False

    monkeypatch.setattr(service.repo, "get_user_by_id", MagicMock(return_value=user))
    revoke_all = MagicMock()
    monkeypatch.setattr(service.repo, "revoke_all_refresh_tokens", revoke_all)

    with pytest.raises(BadRequest) as exc_info:
        service.change_password(
            db,
            _current_user(user.id),
            ChangePasswordIn(
                old_password="wrong-current-password",
                new_password="BrandNew!Password2026",
            ),
        )

    assert exc_info.value.status == 400
    assert exc_info.value.fields == {"old_password": "Current password is incorrect"}
    assert user.token_version == 0
    revoke_all.assert_not_called()


def test_update_me_rejects_explicit_null_for_required_profile_fields():
    db = MagicMock()
    with pytest.raises(BadRequest) as exc_info:
        service.update_me(
            db,
            _current_user(),
            ProfileUpdateIn(full_name=None, skills=None, interests=None),
        )

    assert exc_info.value.status == 400
    assert set(exc_info.value.fields.keys()) == {"full_name", "skills", "interests"}
    db.begin.assert_not_called()


def test_verify_email_token_hash_matches_repository_lookup(monkeypatch):
    raw = "sample-verify-token"
    expected_hash = sha256_hex(raw.encode("utf-8"))
    tok = SimpleNamespace(
        user_id=uuid4(),
        used_at=None,
        revoked_at=None,
        expires_at=utc_now() + timedelta(hours=1),
    )
    user = SimpleNamespace(
        id=tok.user_id,
        email="student@astu.edu.et",
        email_verified_at=None,
        affiliation_status="unaffiliated",
    )
    db = MagicMock()
    db.begin.return_value.__enter__.return_value = None
    db.begin.return_value.__exit__.return_value = False

    get_tok = MagicMock(return_value=tok)
    monkeypatch.setattr(service.repo, "get_token_by_hash", get_tok)
    monkeypatch.setattr(service.repo, "get_user_by_id", MagicMock(return_value=user))
    monkeypatch.setattr(service, "record_audit", MagicMock())

    from app.modules.identity.schemas import VerifyEmailIn

    service.verify_email(db, VerifyEmailIn(token=raw))

    get_tok.assert_called_once_with(db, expected_hash, "verify_email", for_update=True)
    assert tok.used_at is not None
    assert user.email_verified_at is not None
    assert user.affiliation_status == "affiliated"
