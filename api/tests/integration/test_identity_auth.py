import logging
import os
import re
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.ratelimit import limiter
from app.core.security import sha256_hex, utc_now, verify_password
from app.main import app
from app.modules.identity import email as identity_email
from app.modules.identity import service as identity_service
from app.modules.identity.models import Profile, RoleAssignment, Token, User
from app.modules.provenance.models import AuditLog

ORIGIN = settings.app_origin.rstrip("/")


class MailCollector:
    """Capture sent emails via live Mailpit when configured, else mocked SMTP."""

    def __init__(self, monkeypatch):
        self.mailpit_host = os.getenv("MAILPIT_HOST")
        self.mailpit_smtp_port = int(os.getenv("MAILPIT_SMTP_PORT", "1025"))
        self.mailpit_api_port = int(os.getenv("MAILPIT_API_PORT", "8025"))
        self.sent_messages: list = []

        if self.mailpit_host:
            monkeypatch.setattr(identity_email.settings, "smtp_host", self.mailpit_host)
            monkeypatch.setattr(identity_email.settings, "smtp_port", self.mailpit_smtp_port)
            monkeypatch.setattr(identity_email.settings, "smtp_user", "")
            monkeypatch.setattr(identity_email.settings, "smtp_password", "")
            monkeypatch.setattr(
                identity_email.settings, "smtp_from", "noreply@beforecode.local"
            )
            monkeypatch.setattr(identity_email.settings, "smtp_starttls", False)
            httpx.delete(
                f"http://{self.mailpit_host}:{self.mailpit_api_port}/api/v1/messages",
                timeout=5.0,
            )
        else:
            monkeypatch.setattr(identity_email.settings, "smtp_host", "mock-smtp.local")
            monkeypatch.setattr(identity_email.settings, "smtp_port", 587)
            monkeypatch.setattr(identity_email.settings, "smtp_user", "u")
            monkeypatch.setattr(identity_email.settings, "smtp_password", "p")
            monkeypatch.setattr(
                identity_email.settings, "smtp_from", "noreply@beforecode.local"
            )
            monkeypatch.setattr(identity_email.settings, "smtp_starttls", True)

            captured = self.sent_messages

            class FakeSMTP:
                def __init__(self, *args, **kwargs):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def ehlo(self):
                    pass

                def starttls(self):
                    pass

                def login(self, user, pw):
                    pass

                def send_message(self, msg):
                    captured.append(
                        {
                            "to": [msg["To"]],
                            "subject": msg["Subject"],
                            "text": msg.get_content(),
                        }
                    )

            monkeypatch.setattr(identity_email.smtplib, "SMTP", FakeSMTP)

    def fetch_messages(self) -> list[dict]:
        if not self.mailpit_host:
            return list(self.sent_messages)

        base = f"http://{self.mailpit_host}:{self.mailpit_api_port}/api/v1"
        listing = httpx.get(f"{base}/messages", timeout=5.0).json().get("messages", [])
        results: list[dict] = []
        for item in listing:
            detail = httpx.get(f"{base}/message/{item['ID']}", timeout=5.0).json()
            results.append(
                {
                    "to": [r.get("Address", "") for r in item.get("To", [])],
                    "subject": item.get("Subject", ""),
                    "text": detail.get("Text", ""),
                }
            )
        return results

    def extract_latest_verify_token(self, recipient: str) -> str:
        matching = [
            m
            for m in self.fetch_messages()
            if any(addr.lower() == recipient.lower() for addr in m["to"])
            and "/verify?token=" in m["text"]
        ]
        assert matching, f"No verification email found for {recipient}"
        match = re.search(r"/verify\?token=([A-Za-z0-9_-]+)", matching[0]["text"])
        assert match is not None
        return match.group(1)


@pytest.fixture
def https_client(seeded_users):
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def mail_collector(monkeypatch):
    return MailCollector(monkeypatch)


@pytest.fixture
def isolated_rate_limiter():
    prev_enabled = limiter.enabled
    limiter.enabled = True
    limiter.reset()
    try:
        yield limiter
    finally:
        limiter.reset()
        limiter.enabled = prev_enabled


def _assert_set_cookie_attrs(set_cookie_headers: list[str], *, cleared: bool = False) -> None:
    matching = [h for h in set_cookie_headers if h.startswith("refresh_token=")]
    assert matching, f"Missing refresh_token Set-Cookie in {set_cookie_headers}"
    header = matching[-1]
    lower = header.lower()
    assert "httponly" in lower
    assert "secure" in lower
    assert "samesite=strict" in lower
    assert "path=/api/v1/auth" in lower
    if cleared:
        assert "max-age=0" in lower or 'refresh_token=""' in header
    else:
        assert "max-age=604800" in lower


def _register_and_verify(
    https_client: TestClient,
    mail_collector: MailCollector,
    *,
    email: str,
    password: str = "Strong!UniquePass2026",
    full_name: str = "Abebe Kebede",
) -> str:
    reg = https_client.post(
        "/api/v1/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert reg.status_code == 201
    assert reg.content == b""
    token = mail_collector.extract_latest_verify_token(email)
    ver = https_client.post("/api/v1/auth/verify-email", json={"token": token})
    assert ver.status_code == 200
    assert ver.content == b""
    return token


def test_bt01_registration_email_delivery_and_duplicate_neutrality(
    https_client, mail_collector, caplog
):
    password = "Strong!UniquePass2026"
    caplog.set_level(logging.INFO)

    r1 = https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Hanan Tesfaye",
            "email": "Hanan.Student@ASTU.EDU.ET",
            "password": password,
        },
    )
    assert r1.status_code == 201
    assert r1.content == b""

    raw_token = mail_collector.extract_latest_verify_token("hanan.student@astu.edu.et")
    expected_hash = sha256_hex(raw_token.encode("utf-8"))

    with SessionLocal() as db:
        users = db.scalars(
            select(User).where(User.email == "hanan.student@astu.edu.et")
        ).all()
        assert len(users) == 1
        user = users[0]
        assert user.affiliation_status == "unaffiliated"
        assert user.email_verified_at is None
        assert user.password_hash != password
        assert user.password_hash.startswith("$argon2id$")

        profiles = db.scalars(select(Profile).where(Profile.user_id == user.id)).all()
        assert len(profiles) == 1
        assert profiles[0].full_name == "Hanan Tesfaye"

        roles = db.scalars(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.revoked_at.is_(None),
            )
        ).all()
        assert [r.role for r in roles] == ["student"]

        tokens = db.scalars(select(Token).where(Token.user_id == user.id)).all()
        assert len(tokens) == 1
        assert tokens[0].type == "verify_email"
        assert tokens[0].token_hash == expected_hash
        assert tokens[0].token_hash != raw_token

        audits = db.scalars(
            select(AuditLog).where(
                AuditLog.target_id == user.id,
                AuditLog.action == "auth.register",
            )
        ).all()
        assert len(audits) == 1

    # Duplicate registration returns identical 201 with no extra rows or emails
    r2 = https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Attacker Overwrite",
            "email": "hanan.student@astu.edu.et",
            "password": "Another!StrongPassword2026",
        },
    )
    assert r2.status_code == 201
    assert r2.content == b""

    assert len(mail_collector.fetch_messages()) == 1
    with SessionLocal() as db:
        assert (
            len(
                db.scalars(
                    select(User).where(User.email == "hanan.student@astu.edu.et")
                ).all()
            )
            == 1
        )
        assert len(db.scalars(select(Token).where(Token.user_id == user.id)).all()) == 1
        assert (
            len(
                db.scalars(
                    select(RoleAssignment).where(RoleAssignment.user_id == user.id)
                ).all()
            )
            == 1
        )

    assert password not in caplog.text
    assert raw_token not in caplog.text


def test_registration_weak_password_and_smtp_failure_preserves_token(
    https_client, monkeypatch
):
    weak = https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Weak User",
            "email": "weak@astu.edu.et",
            "password": "password123",
        },
    )
    assert weak.status_code == 400
    body = weak.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "password" in body["fields"]
    assert "correlation_id" in body

    monkeypatch.setattr(identity_email.settings, "smtp_host", "broken-smtp.local")
    monkeypatch.setattr(identity_email.settings, "smtp_port", 587)
    monkeypatch.setattr(identity_email.settings, "smtp_starttls", True)
    monkeypatch.setattr(identity_email.logger, "disabled", False)

    def _fail_smtp(*args, **kwargs):
        raise smtplib.SMTPException("SMTP unavailable")

    monkeypatch.setattr(identity_email.smtplib, "SMTP", _fail_smtp)

    ok = https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Resilient User",
            "email": "resilient@astu.edu.et",
            "password": "Strong!UniquePass2026",
        },
    )
    assert ok.status_code == 201

    with SessionLocal() as db:
        user = db.scalars(
            select(User).where(User.email == "resilient@astu.edu.et")
        ).first()
        assert user is not None
        tok = db.scalars(
            select(Token).where(
                Token.user_id == user.id, Token.type == "verify_email"
            )
        ).first()
        assert tok is not None
        assert tok.revoked_at is None


def test_bt02_verify_email_affiliation_single_use_and_resend(
    https_client, mail_collector
):
    # ASTU email -> affiliated
    raw_astu = _register_and_verify(
        https_client, mail_collector, email="abebe@astu.edu.et"
    )
    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.email == "abebe@astu.edu.et")).first()
        assert u is not None
        assert u.email_verified_at is not None
        assert u.affiliation_status == "affiliated"

    # Reusing already-used token is rejected with 400
    reused = https_client.post("/api/v1/auth/verify-email", json={"token": raw_astu})
    assert reused.status_code == 400
    assert "token" in reused.json()["fields"]

    # Non-ASTU email -> remains unaffiliated and cannot register projects (403)
    _register_and_verify(https_client, mail_collector, email="outsider@gmail.com")
    with SessionLocal() as db:
        ext = db.scalars(select(User).where(User.email == "outsider@gmail.com")).first()
        assert ext is not None
        assert ext.email_verified_at is not None
        assert ext.affiliation_status == "unaffiliated"

    ext_login = https_client.post(
        "/api/v1/auth/login",
        json={"email": "outsider@gmail.com", "password": "Strong!UniquePass2026"},
    )
    assert ext_login.status_code == 200
    ext_headers = {"Authorization": f"Bearer {ext_login.json()['access_token']}"}
    proj_attempt = https_client.post(
        "/api/v1/projects",
        json={
            "title": "Blocked Unaffiliated Project",
            "abstract": "Testing affiliation gate.",
            "problem_statement": "Problem",
            "objectives": "Objectives",
            "category": "web_mobile",
            "keywords": ["test"],
            "technologies": ["Python"],
            "academic_year": 2026,
            "visibility": "astu_internal",
        },
        headers=ext_headers,
    )
    assert proj_attempt.status_code == 403

    # Resend verification revokes older unused token, creates new one, and hides existence
    https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Resend User",
            "email": "resend@astu.edu.et",
            "password": "Strong!UniquePass2026",
        },
    )
    first_tok = mail_collector.extract_latest_verify_token("resend@astu.edu.et")

    rs1 = https_client.post(
        "/api/v1/auth/resend-verification", json={"email": "resend@astu.edu.et"}
    )
    rs_unknown = https_client.post(
        "/api/v1/auth/resend-verification", json={"email": "nobody@astu.edu.et"}
    )
    assert rs1.status_code == 202 and rs1.content == b""
    assert rs_unknown.status_code == 202 and rs_unknown.content == b""

    msgs = [
        m
        for m in mail_collector.fetch_messages()
        if "resend@astu.edu.et" in [a.lower() for a in m["to"]]
    ]
    tokens_found = [
        m.group(1)
        for msg in msgs
        if (m := re.search(r"/verify\?token=([A-Za-z0-9_-]+)", msg["text"]))
    ]
    second_tok = next((t for t in tokens_found if t != first_tok), None)
    assert second_tok is not None

    assert second_tok != first_tok
    assert (
        https_client.post("/api/v1/auth/verify-email", json={"token": first_tok}).status_code
        == 400
    )
    assert (
        https_client.post("/api/v1/auth/verify-email", json={"token": second_tok}).status_code
        == 200
    )

    # Expired verification token is rejected
    https_client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Expired User",
            "email": "expired@astu.edu.et",
            "password": "Strong!UniquePass2026",
        },
    )
    exp_tok = mail_collector.extract_latest_verify_token("expired@astu.edu.et")
    with SessionLocal.begin() as db:
        row = db.scalars(
            select(Token).where(Token.token_hash == sha256_hex(exp_tok.encode("utf-8")))
        ).first()
        assert row is not None
        row.expires_at = utc_now() - timedelta(minutes=1)
    assert (
        https_client.post("/api/v1/auth/verify-email", json={"token": exp_tok}).status_code
        == 400
    )


def test_bt03_login_lockout_dummy_verify_and_expiry_reset(
    https_client, mail_collector, monkeypatch, caplog
):
    password = "Strong!UniquePass2026"
    _register_and_verify(
        https_client, mail_collector, email="lockme@astu.edu.et", password=password
    )
    caplog.set_level(logging.INFO)

    # Unknown email executes dummy verify_password and persists audit log
    verify_spy = MagicMock(wraps=verify_password)
    monkeypatch.setattr(identity_service, "verify_password", verify_spy)
    unk = https_client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@astu.edu.et", "password": password},
    )
    assert unk.status_code == 401
    assert verify_spy.call_count == 1
    with SessionLocal() as db:
        unk_audit = db.scalars(
            select(AuditLog).where(
                AuditLog.action == "auth.login_failed",
                AuditLog.actor_id.is_(None),
            )
        ).all()
        assert len(unk_audit) == 1

    # Assert lockout is committed in DB BEFORE send_lockout_email is called
    committed_before_mail = []
    orig_send_lockout = identity_service.send_lockout_email

    def _check_committed_and_send(to_email: str, lock_minutes: int = 15) -> bool:
        with SessionLocal() as check_db:
            u = check_db.scalars(select(User).where(User.email == to_email)).first()
            committed_before_mail.append(u is not None and u.locked_until is not None)
        return orig_send_lockout(to_email, lock_minutes=lock_minutes)

    monkeypatch.setattr(identity_service, "send_lockout_email", _check_committed_and_send)

    # 4 wrong attempts -> failed_logins persists as 4
    for i in range(4):
        resp = https_client.post(
            "/api/v1/auth/login",
            json={"email": "lockme@astu.edu.et", "password": f"WrongPass!{i}"},
        )
        assert resp.status_code == 401

    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.email == "lockme@astu.edu.et")).first()
        assert u is not None
        assert u.failed_logins == 4
        assert u.locked_until is None

    # 5th wrong attempt -> 15-min lockout persisted and lockout email sent post-commit
    r5 = https_client.post(
        "/api/v1/auth/login",
        json={"email": "lockme@astu.edu.et", "password": "WrongPass!5"},
    )
    assert r5.status_code == 401
    assert committed_before_mail == [True]
    lock_emails = [
        m
        for m in mail_collector.fetch_messages()
        if "locked" in m["subject"].lower()
        and "lockme@astu.edu.et" in [a.lower() for a in m["to"]]
    ]
    assert len(lock_emails) == 1

    # 6th attempt with CORRECT password during active lock is still refused (401)
    r6 = https_client.post(
        "/api/v1/auth/login",
        json={"email": "lockme@astu.edu.et", "password": password},
    )
    assert r6.status_code == 401
    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.email == "lockme@astu.edu.et")).first()
        assert u is not None
        failed_audits = db.scalars(
            select(AuditLog).where(
                AuditLog.actor_id == u.id,
                AuditLog.action == "auth.login_failed",
            )
        ).all()
        assert len(failed_audits) == 6

    # Expire lock in DB -> 1 wrong attempt resets to 1/5 (fresh window), then valid login works
    with SessionLocal.begin() as db:
        u = db.scalars(select(User).where(User.email == "lockme@astu.edu.et")).first()
        assert u is not None
        u.locked_until = utc_now() - timedelta(seconds=1)

    r_after = https_client.post(
        "/api/v1/auth/login",
        json={"email": "lockme@astu.edu.et", "password": "WrongAgain!123"},
    )
    assert r_after.status_code == 401
    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.email == "lockme@astu.edu.et")).first()
        assert u is not None
        assert u.failed_logins == 1
        assert u.locked_until is None

    ok = https_client.post(
        "/api/v1/auth/login",
        json={"email": "lockme@astu.edu.et", "password": password},
    )
    assert ok.status_code == 200
    tok_body = ok.json()
    assert "access_token" in tok_body
    assert "refresh_token" not in tok_body
    _assert_set_cookie_attrs(ok.headers.get_list("set-cookie"))
    assert password not in caplog.text


def test_bt05_refresh_rotation_reuse_family_revocation_and_origin(
    https_client, mail_collector, caplog
):
    password = "Strong!UniquePass2026"
    _register_and_verify(
        https_client, mail_collector, email="refresh@astu.edu.et", password=password
    )
    caplog.set_level(logging.INFO)

    login_resp = https_client.post(
        "/api/v1/auth/login",
        json={"email": "refresh@astu.edu.et", "password": password},
    )
    assert login_resp.status_code == 200
    t1_cookie = login_resp.cookies.get("refresh_token")
    assert t1_cookie is not None

    # Missing or mismatched Origin -> 403
    assert https_client.post("/api/v1/auth/refresh").status_code == 403
    assert (
        https_client.post(
            "/api/v1/auth/refresh", headers={"Origin": "https://evil.example"}
        ).status_code
        == 403
    )

    # Valid refresh -> 200, new access token, rotated refresh cookie
    ref1 = https_client.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN})
    assert ref1.status_code == 200
    assert "access_token" in ref1.json()
    assert "refresh_token" not in ref1.json()
    _assert_set_cookie_attrs(ref1.headers.get_list("set-cookie"))
    t2_cookie = ref1.cookies.get("refresh_token")
    assert t2_cookie is not None and t2_cookie != t1_cookie

    # Replaying old T1 returns 401 and revokes ENTIRE family (including newer T2) before 401
    with TestClient(app, base_url="https://testserver") as attacker_client:
        replay = attacker_client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": ORIGIN, "Cookie": f"refresh_token={t1_cookie}"},
        )
        assert replay.status_code == 401

    with SessionLocal() as db:
        u = db.scalars(select(User).where(User.email == "refresh@astu.edu.et")).first()
        assert u is not None
        tokens = db.scalars(
            select(Token).where(Token.user_id == u.id, Token.type == "refresh")
        ).all()
        assert len(tokens) == 2
        assert all(t.revoked_at is not None for t in tokens)
        reuse_audits = db.scalars(
            select(AuditLog).where(
                AuditLog.actor_id == u.id,
                AuditLog.action == "auth.refresh_reuse",
            )
        ).all()
        assert len(reuse_audits) == 1

    # Newer descendant T2 is now also unusable (401)
    after_reuse = https_client.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN})
    assert after_reuse.status_code == 401

    # Missing or expired refresh token returns 401
    with TestClient(app, base_url="https://testserver") as bare_client:
        assert (
            bare_client.post("/api/v1/auth/refresh", headers={"Origin": ORIGIN}).status_code
            == 401
        )

    assert t1_cookie not in caplog.text
    assert t2_cookie not in caplog.text


def test_concurrent_refresh_preserves_single_use(https_client, mail_collector):
    password = "Strong!UniquePass2026"
    _register_and_verify(
        https_client, mail_collector, email="concurrent@astu.edu.et", password=password
    )
    login_resp = https_client.post(
        "/api/v1/auth/login",
        json={"email": "concurrent@astu.edu.et", "password": password},
    )
    assert login_resp.status_code == 200
    t1_cookie = login_resp.cookies.get("refresh_token")
    assert t1_cookie is not None

    barrier = Barrier(2)

    def _call_refresh():
        with TestClient(app, base_url="https://testserver") as c:
            barrier.wait(timeout=5)
            return c.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ORIGIN, "Cookie": f"refresh_token={t1_cookie}"},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_call_refresh)
        f2 = pool.submit(_call_refresh)
        r1, r2 = f1.result(), f2.result()

    assert sorted([r1.status_code, r2.status_code]) == [200, 401]
    winner = r1 if r1.status_code == 200 else r2
    descendant_cookie = winner.cookies.get("refresh_token")
    assert descendant_cookie is not None

    with SessionLocal() as db:
        u = db.scalars(
            select(User).where(User.email == "concurrent@astu.edu.et")
        ).first()
        assert u is not None
        tokens = db.scalars(
            select(Token).where(Token.user_id == u.id, Token.type == "refresh")
        ).all()
        # Original + single replacement (no second descendant survives concurrent reuse)
        assert len(tokens) == 2
        assert all(t.revoked_at is not None for t in tokens)

    # Descendant cannot be used after concurrent reuse was detected
    with TestClient(app, base_url="https://testserver") as check_client:
        assert (
            check_client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ORIGIN, "Cookie": f"refresh_token={descendant_cookie}"},
            ).status_code
            == 401
        )


def test_bt06_logout_and_change_password_invalidation(https_client, mail_collector):
    password = "Strong!UniquePass2026"
    new_password = "New!StrongPassword2026"
    _register_and_verify(
        https_client, mail_collector, email="session@astu.edu.et", password=password
    )

    login1 = https_client.post(
        "/api/v1/auth/login",
        json={"email": "session@astu.edu.et", "password": password},
    )
    assert login1.status_code == 200
    cookie1 = login1.cookies.get("refresh_token")
    assert cookie1 is not None

    # Logout checks Origin (403) without revoking family
    assert https_client.post("/api/v1/auth/logout").status_code == 403
    assert (
        https_client.post(
            "/api/v1/auth/logout", headers={"Origin": "https://wrong.example"}
        ).status_code
        == 403
    )

    # Valid logout -> 204, clears cookie, revokes family
    out = https_client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    assert out.status_code == 204
    assert out.content == b""
    _assert_set_cookie_attrs(out.headers.get_list("set-cookie"), cleared=True)

    with TestClient(app, base_url="https://testserver") as replay_client:
        assert (
            replay_client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ORIGIN, "Cookie": f"refresh_token={cookie1}"},
            ).status_code
            == 401
        )

    # Missing/invalid bearer on change-password -> 401
    assert (
        https_client.post(
            "/api/v1/auth/change-password",
            json={"old_password": password, "new_password": new_password},
        ).status_code
        == 401
    )

    # Fresh login, then wrong old_password -> 400 exact field error
    login2 = https_client.post(
        "/api/v1/auth/login",
        json={"email": "session@astu.edu.et", "password": password},
    )
    access2 = login2.json()["access_token"]
    cookie2 = login2.cookies.get("refresh_token")
    auth_headers = {"Authorization": f"Bearer {access2}"}

    bad_cp = https_client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "wrong-old-password", "new_password": new_password},
        headers=auth_headers,
    )
    assert bad_cp.status_code == 400
    assert bad_cp.json()["fields"] == {"old_password": "Current password is incorrect"}

    # Valid change-password -> 204, clears cookie, bumps token_version, revokes refresh tokens
    ok_cp = https_client.post(
        "/api/v1/auth/change-password",
        json={"old_password": password, "new_password": new_password},
        headers=auth_headers,
    )
    assert ok_cp.status_code == 204
    assert ok_cp.content == b""
    _assert_set_cookie_attrs(ok_cp.headers.get_list("set-cookie"), cleared=True)

    # Old access token and old refresh token are now invalid
    assert https_client.get("/api/v1/me", headers=auth_headers).status_code == 401
    with TestClient(app, base_url="https://testserver") as ref_client:
        assert (
            ref_client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ORIGIN, "Cookie": f"refresh_token={cookie2}"},
            ).status_code
            == 401
        )

    # Old password fails; new password succeeds
    assert (
        https_client.post(
            "/api/v1/auth/login",
            json={"email": "session@astu.edu.et", "password": password},
        ).status_code
        == 401
    )
    assert (
        https_client.post(
            "/api/v1/auth/login",
            json={"email": "session@astu.edu.et", "password": new_password},
        ).status_code
        == 200
    )


def test_bt07_me_get_patch_and_rbac_protection(https_client, mail_collector):
    # Unauthenticated -> 401
    assert https_client.get("/api/v1/me").status_code == 401
    assert https_client.patch("/api/v1/me", json={"department": "CS"}).status_code == 401
    assert (
        https_client.get(
            "/api/v1/me", headers={"Authorization": "Bearer not.a.jwt"}
        ).status_code
        == 401
    )

    password = "Strong!UniquePass2026"
    _register_and_verify(
        https_client,
        mail_collector,
        email="profile@astu.edu.et",
        password=password,
        full_name="Me Student",
    )
    login_resp = https_client.post(
        "/api/v1/auth/login",
        json={"email": "profile@astu.edu.et", "password": password},
    )
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    me = https_client.get("/api/v1/me", headers=headers)
    assert me.status_code == 200
    me_body = me.json()
    assert me_body["email"] == "profile@astu.edu.et"
    assert me_body["full_name"] == "Me Student"
    assert me_body["affiliation_status"] == "affiliated"
    assert me_body["roles"] == ["student"]

    # Permitted updates succeed (also exercises get_user_with_profile(for_update=True) on PG18)
    patched = https_client.patch(
        "/api/v1/me",
        json={
            "full_name": "Updated Student",
            "department": "Software Engineering",
            "academic_year": 4,
            "skills": ["Python", "FastAPI"],
            "interests": ["Security"],
        },
        headers=headers,
    )
    assert patched.status_code == 200
    p_body = patched.json()
    assert p_body["full_name"] == "Updated Student"
    assert p_body["department"] == "Software Engineering"
    assert p_body["academic_year"] == 4
    assert p_body["skills"] == ["Python", "FastAPI"]
    assert p_body["interests"] == ["Security"]
    assert p_body["roles"] == ["student"]

    # Attempted role or affiliation escalation returns 400 and leaves DB unchanged
    for forbidden_payload in (
        {"roles": ["admin"]},
        {"roles": ["supervisor"]},
        {"affiliation_status": "unaffiliated"},
    ):
        esc = https_client.patch("/api/v1/me", json=forbidden_payload, headers=headers)
        assert esc.status_code == 400
        assert esc.json()["code"] == "VALIDATION_ERROR"

    # Explicit null on NOT NULL profile fields returns 400, not 500
    for null_payload in (
        {"full_name": None},
        {"skills": None},
        {"interests": None},
    ):
        bad_null = https_client.patch("/api/v1/me", json=null_payload, headers=headers)
        assert bad_null.status_code == 400
        assert "correlation_id" in bad_null.json()

    # Verify roles unchanged in DB
    me_after = https_client.get("/api/v1/me", headers=headers)
    assert me_after.status_code == 200
    assert me_after.json()["roles"] == ["student"]
    assert me_after.json()["affiliation_status"] == "affiliated"


@pytest.mark.parametrize(
    "endpoint,payload,use_auth",
    [
        (
            "/api/v1/auth/register",
            {
                "full_name": "Rate Test",
                "email": "rate@astu.edu.et",
                "password": "Strong!UniquePass2026",
            },
            False,
        ),
        ("/api/v1/auth/verify-email", {"token": "nonexistent-token"}, False),
        ("/api/v1/auth/resend-verification", {"email": "nobody@astu.edu.et"}, False),
        ("/api/v1/auth/login", {"email": "nobody@astu.edu.et", "password": "wrong"}, False),
        ("/api/v1/auth/refresh", None, False),
        ("/api/v1/auth/logout", None, False),
        (
            "/api/v1/auth/change-password",
            {"old_password": "x", "new_password": "Strong!UniquePass2026"},
            True,
        ),
    ],
)
def test_bt24_auth_endpoints_rate_limited_10_per_minute(
    https_client, tokens, isolated_rate_limiter, endpoint, payload, use_auth
):
    headers = {"Origin": ORIGIN}
    if use_auth:
        headers.update(tokens["owner"])

    for _ in range(10):
        resp = https_client.post(endpoint, json=payload, headers=headers)
        assert resp.status_code != 429

    limited = https_client.post(endpoint, json=payload, headers=headers)
    assert limited.status_code == 429
    body = limited.json()
    assert body["code"] == "RATE_LIMITED"
    assert body["message"] == "Too many requests"
    assert body["fields"] == {}
    assert "correlation_id" in body
