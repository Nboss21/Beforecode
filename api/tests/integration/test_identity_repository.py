import os
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest

from app.core.db import SessionLocal
from app.core.security import generate_token, hash_password, sha256_hex, utc_now
from app.modules.identity import email as identity_email
from app.modules.identity import repository as repo


def test_repository_user_profile_roles_and_rollback(seeded_users):
    with SessionLocal() as db:
        with db.begin():
            user = repo.create_user(
                db,
                email="  NewStudent@ASTU.EDU.ET ",
                password_hash=hash_password("Unique!LongPassword2026"),
            )
            profile = repo.create_profile(db, user_id=user.id, full_name="New Student")
            repo.add_role_assignment(db, user_id=user.id, role="student")
            revoked = repo.add_role_assignment(db, user_id=user.id, role="supervisor")
            revoked.revoked_at = utc_now()
            user_id = user.id
            assert profile.full_name == "New Student"

    # Separate session verifies case-insensitive lookup and active-only roles
    with SessionLocal() as db:
        found = repo.get_user_by_email(db, "NEWSTUDENT@astu.edu.et")
        assert found is not None
        assert found.id == user_id
        assert found.email == "newstudent@astu.edu.et"

        pair = repo.get_user_with_profile(db, user_id)
        assert pair is not None
        assert pair[1].full_name == "New Student"
        assert repo.get_active_roles(db, user_id) == ["student"]

    # Repository functions do not commit on their own
    with SessionLocal() as db:
        repo.create_user(
            db,
            email="uncommitted@astu.edu.et",
            password_hash=hash_password("Unique!LongPassword2026"),
        )
        db.rollback()

    with SessionLocal() as db:
        assert repo.get_user_by_email(db, "uncommitted@astu.edu.et") is None


def test_repository_token_lifecycle_and_revocations(seeded_users):
    user = seeded_users["owner"]
    now = utc_now()
    verify_hash_1 = sha256_hex(generate_token().encode("utf-8"))
    verify_hash_2 = sha256_hex(generate_token().encode("utf-8"))
    family_a = uuid4()
    family_b = uuid4()
    refresh_a1 = sha256_hex(generate_token().encode("utf-8"))
    refresh_a2 = sha256_hex(generate_token().encode("utf-8"))
    refresh_b1 = sha256_hex(generate_token().encode("utf-8"))

    with SessionLocal() as db:
        with db.begin():
            repo.create_token(
                db,
                user_id=user.id,
                token_type="verify_email",
                token_hash=verify_hash_1,
                expires_at=now + timedelta(hours=24),
            )
            revoked_count = repo.revoke_unused_tokens(db, user.id, "verify_email", now)
            assert revoked_count == 1
            repo.create_token(
                db,
                user_id=user.id,
                token_type="verify_email",
                token_hash=verify_hash_2,
                expires_at=now + timedelta(hours=24),
            )
            repo.create_token(
                db,
                user_id=user.id,
                token_type="refresh",
                token_hash=refresh_a1,
                family_id=family_a,
                expires_at=now + timedelta(days=7),
            )
            repo.create_token(
                db,
                user_id=user.id,
                token_type="refresh",
                token_hash=refresh_a2,
                family_id=family_a,
                expires_at=now + timedelta(days=7),
            )
            repo.create_token(
                db,
                user_id=user.id,
                token_type="refresh",
                token_hash=refresh_b1,
                family_id=family_b,
                expires_at=now + timedelta(days=7),
            )

    with SessionLocal() as db:
        with db.begin():
            v1 = repo.get_token_by_hash(db, verify_hash_1, "verify_email")
            v2 = repo.get_token_by_hash(db, verify_hash_2, "verify_email", for_update=True)
            assert v1 is not None and v1.revoked_at is not None
            assert v2 is not None and v2.revoked_at is None

            assert repo.revoke_token_family(db, family_a, now) == 2
            rb1 = repo.get_token_by_hash(db, refresh_b1, "refresh")
            assert rb1 is not None and rb1.revoked_at is None

            assert repo.revoke_all_refresh_tokens(db, user.id, now) == 1
            assert repo.get_token_by_hash(db, refresh_b1, "refresh").revoked_at is not None


@pytest.mark.skipif(
    not os.getenv("MAILPIT_HOST"),
    reason="MAILPIT_HOST not configured for live Mailpit delivery test",
)
def test_live_mailpit_delivery(monkeypatch):
    mail_host = os.environ["MAILPIT_HOST"]
    mail_port = int(os.getenv("MAILPIT_SMTP_PORT", "1025"))
    mail_api_port = int(os.getenv("MAILPIT_API_PORT", "8025"))

    monkeypatch.setattr(identity_email.settings, "smtp_host", mail_host)
    monkeypatch.setattr(identity_email.settings, "smtp_port", mail_port)
    monkeypatch.setattr(identity_email.settings, "smtp_user", "")
    monkeypatch.setattr(identity_email.settings, "smtp_password", "")
    monkeypatch.setattr(identity_email.settings, "smtp_from", "noreply@beforecode.local")
    monkeypatch.setattr(identity_email.settings, "smtp_starttls", False)

    sent = identity_email.send_verification_email(
        "mailpit-check@astu.edu.et",
        "https://app.example/verify-email?token=mailpit-test-token",
    )
    assert sent is True

    resp = httpx.get(f"http://{mail_host}:{mail_api_port}/api/v1/messages", timeout=5.0)
    assert resp.status_code == 200
    messages = resp.json().get("messages", [])
    assert any(
        any(r.get("Address") == "mailpit-check@astu.edu.et" for r in m.get("To", []))
        for m in messages
    )
