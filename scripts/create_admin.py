"""Create the initial BeforeCode administrator account from environment variables."""

import os
import sys
from pathlib import Path

from argon2 import PasswordHasher
from sqlalchemy import func, select

API_DIR = Path(__file__).resolve().parents[1] / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.audit import record_audit  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.security import utc_now  # noqa: E402
from app.modules.identity.models import Profile, RoleAssignment, User  # noqa: E402

_ph = PasswordHasher()


def create_admin(
    email: str | None = None,
    password: str | None = None,
    full_name: str | None = None,
) -> bool:
    """Create or ensure the initial admin user exists. Returns True if created, False if existed."""
    admin_email = (email or os.getenv("ADMIN_EMAIL", "")).strip().lower()
    admin_password = password or os.getenv("ADMIN_PASSWORD", "")
    admin_name = (full_name or os.getenv("ADMIN_NAME", "BeforeCode Admin")).strip()

    if not admin_email or "@" not in admin_email:
        raise ValueError("ADMIN_EMAIL must be a valid email address")
    if len(admin_password) < 10:
        raise ValueError("ADMIN_PASSWORD must be at least 10 characters")

    now = utc_now()
    with SessionLocal.begin() as db:
        user = db.scalars(
            select(User).where(func.lower(User.email) == admin_email)
        ).first()
        created = False
        if user is None:
            user = User(
                email=admin_email,
                password_hash=_ph.hash(admin_password),
                email_verified_at=now,
                affiliation_status="affiliated",
            )
            db.add(user)
            db.flush()
            db.add(Profile(user_id=user.id, full_name=admin_name))
            created = True

        existing_role = db.scalars(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.role == "admin",
                RoleAssignment.revoked_at.is_(None),
            )
        ).first()
        if existing_role is None:
            db.add(
                RoleAssignment(
                    user_id=user.id,
                    role="admin",
                    granted_at=now,
                )
            )
            record_audit(
                db,
                actor_id=user.id,
                action="admin.create",
                target_type="user",
                target_id=user.id,
            )
        return created


def main() -> int:
    try:
        created = create_admin()
        status = "created" if created else "already exists"
        print(f"Administrator account {status}.")
        return 0
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
