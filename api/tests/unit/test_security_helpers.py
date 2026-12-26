from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.config import Settings
from app.core.errors import Unauthorized
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_token,
    hash_password,
    sha256_hex,
    verify_password,
)


def test_argon2id_hash_and_verify():
    pw = "correct-horse-battery-staple"
    hashed1 = hash_password(pw)
    hashed2 = hash_password(pw)

    assert hashed1.startswith("$argon2id$")
    assert hashed1 != hashed2
    assert pw not in hashed1
    assert verify_password(pw, hashed1) is True
    assert verify_password("wrong-password", hashed1) is False
    assert verify_password(pw, "not-a-valid-hash") is False


def test_generate_token_randomness_and_hashing():
    t1 = generate_token()
    t2 = generate_token()

    assert isinstance(t1, str)
    assert len(t1) >= 40
    assert t1 != t2
    digest = sha256_hex(t1.encode("utf-8"))
    assert len(digest) == 64


def test_jwt_access_token_compatibility(monkeypatch):
    monkeypatch.setattr(
        "app.core.security.settings.jwt_secret",
        "test-jwt-secret-with-at-least-32-bytes",
    )
    user_id = uuid4()
    token = create_access_token(user_id=user_id, token_version=3)
    claims = decode_access_token(token)

    assert claims["sub"] == str(user_id)
    assert claims["tv"] == 3
    assert "exp" in claims
    assert "iat" in claims


def test_jwt_rejects_expired_tampered_and_missing_tv(monkeypatch):
    secret = "test-jwt-secret-with-at-least-32-bytes"
    monkeypatch.setattr("app.core.security.settings.jwt_secret", secret)
    user_id = uuid4()

    expired = create_access_token(user_id=user_id, token_version=0, expires_minutes=-1)
    with pytest.raises(Unauthorized):
        decode_access_token(expired)

    valid = create_access_token(user_id=user_id, token_version=0)
    with pytest.raises(Unauthorized):
        decode_access_token(valid + "x")

    now = datetime.now(UTC)
    no_tv = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=5)},
        secret,
        algorithm="HS256",
    )
    with pytest.raises(Unauthorized):
        decode_access_token(no_tv)


def test_settings_phase_a_defaults():
    s = Settings(_env_file=None)
    assert s.cookie_secure is True
    assert s.smtp_port == 587
    assert s.smtp_starttls is True
    assert s.smtp_from
    assert s.allowed_email_domains == "astu.edu.et"
