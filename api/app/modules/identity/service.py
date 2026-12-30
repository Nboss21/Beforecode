from datetime import timedelta
from functools import lru_cache
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.errors import BadRequest, Forbidden, Unauthorized
from app.core.security import (
    create_access_token,
    generate_token,
    hash_password,
    sha256_hex,
    utc_now,
    verify_password,
)
from app.modules.identity import repository as repo
from app.modules.identity.email import send_lockout_email, send_verification_email
from app.modules.identity.models import Profile, User
from app.modules.identity.schemas import (
    ChangePasswordIn,
    LoginIn,
    ProfileUpdateIn,
    RegisterIn,
    ResendVerificationIn,
    TokenOut,
    UserOut,
    VerifyEmailIn,
)

VERIFY_TOKEN_TTL = timedelta(hours=24)
REFRESH_TOKEN_TTL = timedelta(days=7)
ACCESS_TOKEN_MINUTES = 15
LOCKOUT_THRESHOLD = 5
LOCKOUT_MINUTES = 15
LOCKOUT_DURATION = timedelta(minutes=LOCKOUT_MINUTES)


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return hash_password("beforecode-dummy-timing-password")


def allowed_email_domains() -> set[str]:
    """Return configured allowed ASTU email domains in lowercase."""
    return {
        part.strip().lower()
        for part in settings.allowed_email_domains.split(",")
        if part.strip()
    }


def is_allowed_email_domain(email: str) -> bool:
    """Return True when the email's domain matches ALLOWED_EMAIL_DOMAINS."""
    _, _, domain = email.strip().lower().partition("@")
    return bool(domain) and domain in allowed_email_domains()


def build_verification_url(raw_token: str) -> str:
    """Build the frontend verification URL matching web/src/app/router.tsx (/verify)."""
    return f"{settings.app_origin.rstrip('/')}/verify?token={raw_token}"


def validate_origin(origin: str | None) -> None:
    """Require Origin header equal to APP_ORIGIN on cookie-authenticated routes."""
    expected = settings.app_origin.rstrip("/")
    if not origin or origin.strip() != expected:
        raise Forbidden("Invalid origin")


def _to_user_out(user: User, profile: Profile, roles: list[str]) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=profile.full_name,
        department=profile.department,
        academic_year=profile.academic_year,
        skills=list(profile.skills),
        interests=list(profile.interests),
        affiliation_status=user.affiliation_status,
        email_verified_at=user.email_verified_at,
        roles=roles,
        created_at=user.created_at,
    )


def register(
    db: Session,
    data: RegisterIn,
    *,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Register a user, profile, student role, verification token, and audit log.

    Returns identically when the email already exists to avoid account enumeration.
    """
    normalized_email = data.email.strip().lower()
    pw_hash = hash_password(data.password)
    raw_token: str | None = None

    try:
        with db.begin():
            existing = repo.get_user_by_email(db, normalized_email)
            if existing is not None:
                return

            now = utc_now()
            user = repo.create_user(
                db,
                email=normalized_email,
                password_hash=pw_hash,
                affiliation_status="unaffiliated",
            )
            repo.create_profile(db, user_id=user.id, full_name=data.full_name)
            repo.add_role_assignment(db, user_id=user.id, role="student")

            raw_token = generate_token(32)
            repo.create_token(
                db,
                user_id=user.id,
                token_type="verify_email",
                token_hash=sha256_hex(raw_token.encode("utf-8")),
                expires_at=now + VERIFY_TOKEN_TTL,
            )
            record_audit(
                db,
                actor_id=user.id,
                action="auth.register",
                target_type="user",
                target_id=user.id,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )
    except IntegrityError:
        # Handle concurrent registration race on lower(email) identically.
        if repo.get_user_by_email(db, normalized_email) is not None:
            db.rollback()
            return
        raise

    if raw_token is not None:
        send_verification_email(normalized_email, build_verification_url(raw_token))


def verify_email(
    db: Session,
    data: VerifyEmailIn,
    *,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Verify a single-use email token and update affiliation from email domain."""
    token_hash = sha256_hex(data.token.encode("utf-8"))
    now = utc_now()

    with db.begin():
        tok = repo.get_token_by_hash(
            db, token_hash, "verify_email", for_update=True
        )
        if (
            tok is None
            or tok.used_at is not None
            or tok.revoked_at is not None
            or tok.expires_at <= now
        ):
            raise BadRequest(
                "Invalid or expired verification token",
                fields={"token": "Invalid or expired verification token"},
            )

        user = repo.get_user_by_id(db, tok.user_id, for_update=True)
        if user is None:
            raise BadRequest(
                "Invalid or expired verification token",
                fields={"token": "Invalid or expired verification token"},
            )

        tok.used_at = now
        if user.email_verified_at is None:
            user.email_verified_at = now
        if is_allowed_email_domain(user.email):
            user.affiliation_status = "affiliated"

        record_audit(
            db,
            actor_id=user.id,
            action="auth.verify_email",
            target_type="user",
            target_id=user.id,
            source_ip=source_ip,
            correlation_id=correlation_id,
        )


def resend_verification(
    db: Session,
    data: ResendVerificationIn,
    *,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Revoke prior unused verification tokens and send a fresh link if unverified."""
    normalized_email = data.email.strip().lower()
    raw_token: str | None = None

    with db.begin():
        user = repo.get_user_by_email(db, normalized_email, for_update=True)
        if user is not None and user.email_verified_at is None:
            now = utc_now()
            repo.revoke_unused_tokens(db, user.id, "verify_email", now)
            raw_token = generate_token(32)
            repo.create_token(
                db,
                user_id=user.id,
                token_type="verify_email",
                token_hash=sha256_hex(raw_token.encode("utf-8")),
                expires_at=now + VERIFY_TOKEN_TTL,
            )
            record_audit(
                db,
                actor_id=user.id,
                action="auth.resend_verification",
                target_type="user",
                target_id=user.id,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )

    if raw_token is not None:
        send_verification_email(normalized_email, build_verification_url(raw_token))


def login(
    db: Session,
    data: LoginIn,
    *,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> tuple[TokenOut, str]:
    """Authenticate email/password, enforce 5-failure lockout, and issue tokens."""
    normalized_email = data.email.strip().lower()
    now = utc_now()
    auth_error: str | None = None
    lockout_recipient: str | None = None
    token_out: TokenOut | None = None
    raw_refresh: str | None = None

    with db.begin():
        user = repo.get_user_by_email(db, normalized_email, for_update=True)
        if user is None:
            verify_password(data.password, _dummy_password_hash())
            record_audit(
                db,
                actor_id=None,
                action="auth.login_failed",
                target_type="user",
                target_id=None,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )
            auth_error = "Invalid email or password"
        elif user.locked_until is not None and user.locked_until > now:
            record_audit(
                db,
                actor_id=user.id,
                action="auth.login_failed",
                target_type="user",
                target_id=user.id,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )
            auth_error = "Account is temporarily locked"
        else:
            if user.locked_until is not None and user.locked_until <= now:
                user.locked_until = None
                user.failed_logins = 0

            if not verify_password(data.password, user.password_hash):
                user.failed_logins += 1
                if user.failed_logins >= LOCKOUT_THRESHOLD:
                    user.locked_until = now + LOCKOUT_DURATION
                    user.failed_logins = 0
                    lockout_recipient = user.email
                record_audit(
                    db,
                    actor_id=user.id,
                    action="auth.login_failed",
                    target_type="user",
                    target_id=user.id,
                    source_ip=source_ip,
                    correlation_id=correlation_id,
                )
                auth_error = "Invalid email or password"
            else:
                user.failed_logins = 0
                user.locked_until = None
                raw_refresh = generate_token(32)
                repo.create_token(
                    db,
                    user_id=user.id,
                    token_type="refresh",
                    token_hash=sha256_hex(raw_refresh.encode("utf-8")),
                    family_id=uuid4(),
                    expires_at=now + REFRESH_TOKEN_TTL,
                )
                access_token = create_access_token(
                    user.id, user.token_version, expires_minutes=ACCESS_TOKEN_MINUTES
                )
                token_out = TokenOut(
                    access_token=access_token,
                    token_type="bearer",
                    expires_in=ACCESS_TOKEN_MINUTES * 60,
                )
                record_audit(
                    db,
                    actor_id=user.id,
                    action="auth.login",
                    target_type="user",
                    target_id=user.id,
                    source_ip=source_ip,
                    correlation_id=correlation_id,
                )

    if lockout_recipient is not None:
        send_lockout_email(lockout_recipient, lock_minutes=LOCKOUT_MINUTES)
    if auth_error is not None:
        raise Unauthorized(auth_error)
    assert token_out is not None and raw_refresh is not None
    return token_out, raw_refresh


def refresh(
    db: Session,
    *,
    raw_refresh_token: str | None,
    origin: str | None,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> tuple[TokenOut, str]:
    """Validate Origin, rotate refresh token, and revoke token family on reuse."""
    validate_origin(origin)
    if not raw_refresh_token:
        raise Unauthorized()

    token_hash = sha256_hex(raw_refresh_token.encode("utf-8"))
    now = utc_now()
    token_out: TokenOut | None = None
    new_raw_refresh: str | None = None

    with db.begin():
        tok = repo.get_token_by_hash(db, token_hash, "refresh", for_update=True)
        if tok is None:
            pass
        elif tok.used_at is not None:
            if tok.family_id is not None:
                repo.revoke_token_family(db, tok.family_id, now)
            elif tok.revoked_at is None:
                tok.revoked_at = now
            record_audit(
                db,
                actor_id=tok.user_id,
                action="auth.refresh_reuse",
                target_type="user",
                target_id=tok.user_id,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )
        elif tok.revoked_at is not None or tok.expires_at <= now:
            pass
        else:
            user = repo.get_user_by_id(db, tok.user_id)
            if user is not None:
                tok.used_at = now
                family_id = tok.family_id or uuid4()
                new_raw_refresh = generate_token(32)
                repo.create_token(
                    db,
                    user_id=user.id,
                    token_type="refresh",
                    token_hash=sha256_hex(new_raw_refresh.encode("utf-8")),
                    family_id=family_id,
                    expires_at=now + REFRESH_TOKEN_TTL,
                )
                access_token = create_access_token(
                    user.id, user.token_version, expires_minutes=ACCESS_TOKEN_MINUTES
                )
                token_out = TokenOut(
                    access_token=access_token,
                    token_type="bearer",
                    expires_in=ACCESS_TOKEN_MINUTES * 60,
                )

    if token_out is None or new_raw_refresh is None:
        raise Unauthorized()
    return token_out, new_raw_refresh


def logout(
    db: Session,
    *,
    raw_refresh_token: str | None,
    origin: str | None,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Validate Origin and revoke the refresh token family if present."""
    validate_origin(origin)
    if not raw_refresh_token:
        return

    token_hash = sha256_hex(raw_refresh_token.encode("utf-8"))
    now = utc_now()

    with db.begin():
        tok = repo.get_token_by_hash(db, token_hash, "refresh", for_update=True)
        if tok is not None:
            if tok.family_id is not None:
                repo.revoke_token_family(db, tok.family_id, now)
            elif tok.revoked_at is None:
                tok.revoked_at = now
            record_audit(
                db,
                actor_id=tok.user_id,
                action="auth.logout",
                target_type="user",
                target_id=tok.user_id,
                source_ip=source_ip,
                correlation_id=correlation_id,
            )


def change_password(
    db: Session,
    current: CurrentUser,
    data: ChangePasswordIn,
    *,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Verify current password, rotate password hash, bump token_version, revoke tokens."""
    new_hash = hash_password(data.new_password)
    now = utc_now()

    with db.begin():
        user = repo.get_user_by_id(db, current.id, for_update=True)
        if user is None:
            raise Unauthorized()
        if not verify_password(data.old_password, user.password_hash):
            raise BadRequest(
                "Current password is incorrect",
                fields={"old_password": "Current password is incorrect"},
            )

        user.password_hash = new_hash
        user.token_version += 1
        repo.revoke_all_refresh_tokens(db, user.id, now)
        record_audit(
            db,
            actor_id=user.id,
            action="auth.change_password",
            target_type="user",
            target_id=user.id,
            source_ip=source_ip,
            correlation_id=correlation_id,
        )


def get_me(db: Session, current: CurrentUser) -> UserOut:
    """Return the authenticated caller's profile and active roles."""
    pair = repo.get_user_with_profile(db, current.id)
    if pair is None:
        raise Unauthorized()
    user, profile = pair
    roles = repo.get_active_roles(db, user.id)
    return _to_user_out(user, profile, roles)


def update_me(
    db: Session, current: CurrentUser, data: ProfileUpdateIn
) -> UserOut:
    """Update only permitted profile fields for the authenticated caller."""
    fields_set = data.model_fields_set
    field_errors: dict[str, str] = {}
    if "full_name" in fields_set and data.full_name is None:
        field_errors["full_name"] = "Full name cannot be null"
    if "skills" in fields_set and data.skills is None:
        field_errors["skills"] = "Skills cannot be null"
    if "interests" in fields_set and data.interests is None:
        field_errors["interests"] = "Interests cannot be null"
    if field_errors:
        raise BadRequest("Validation failed", fields=field_errors)

    with db.begin():
        pair = repo.get_user_with_profile(db, current.id, for_update=True)
        if pair is None:
            raise Unauthorized()
        user, profile = pair

        if "full_name" in fields_set and data.full_name is not None:
            profile.full_name = data.full_name
        if "department" in fields_set:
            profile.department = (
                data.department.strip() if data.department is not None else None
            )
        if "academic_year" in fields_set:
            profile.academic_year = data.academic_year
        if "skills" in fields_set and data.skills is not None:
            profile.skills = [s.strip() for s in data.skills if s.strip()]
        if "interests" in fields_set and data.interests is not None:
            profile.interests = [i.strip() for i in data.interests if i.strip()]

        roles = repo.get_active_roles(db, user.id)
        return _to_user_out(user, profile, roles)
