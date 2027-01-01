"""Server administration CLI for granting roles and assigning supervisors."""

import argparse
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select

API_DIR = Path(__file__).resolve().parents[1] / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.audit import record_audit  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.security import utc_now  # noqa: E402
from app.modules.identity.models import RoleAssignment, User  # noqa: E402
from app.modules.projects.models import Project  # noqa: E402

VALID_ROLES = ("student", "supervisor", "admin")


def grant_role(email: str, role: str) -> bool:
    """Grant a role to a user by email. Returns True if newly granted, False if already held."""
    clean_email = email.strip().lower()
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of: {', '.join(VALID_ROLES)}")

    with SessionLocal.begin() as db:
        user = db.scalars(
            select(User).where(func.lower(User.email) == clean_email)
        ).first()
        if user is None:
            raise ValueError(f"User not found: {clean_email}")

        existing = db.scalars(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.role == role,
                RoleAssignment.revoked_at.is_(None),
            )
        ).first()
        if existing is not None:
            return False

        db.add(
            RoleAssignment(
                user_id=user.id,
                role=role,
                granted_at=utc_now(),
            )
        )
        record_audit(
            db,
            actor_id=None,
            action="role.grant",
            target_type="user",
            target_id=user.id,
        )
        return True


def assign_supervisor(project_id: UUID, email: str) -> None:
    """Assign a user with the supervisor role to a project."""
    clean_email = email.strip().lower()
    with SessionLocal.begin() as db:
        user = db.scalars(
            select(User).where(func.lower(User.email) == clean_email)
        ).first()
        if user is None:
            raise ValueError(f"User not found: {clean_email}")

        has_sup = db.scalars(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.role == "supervisor",
                RoleAssignment.revoked_at.is_(None),
            )
        ).first()
        if has_sup is None:
            raise ValueError(f"User {clean_email} does not hold the supervisor role")

        project = db.get(Project, project_id)
        if project is None:
            raise ValueError(f"Project not found: {project_id}")

        project.supervisor_id = user.id
        project.updated_at = utc_now()
        record_audit(
            db,
            actor_id=None,
            action="supervisor.assign",
            target_type="project",
            target_id=project.id,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BeforeCode server administration")
    sub = parser.add_subparsers(dest="command", required=True)

    p_grant = sub.add_parser("grant-role", help="Grant a role to a user")
    p_grant.add_argument("email")
    p_grant.add_argument("role", choices=VALID_ROLES)

    p_sup = sub.add_parser("assign-supervisor", help="Assign a supervisor to a project")
    p_sup.add_argument("project_id")
    p_sup.add_argument("email")

    args = parser.parse_args(argv)
    try:
        if args.command == "grant-role":
            granted = grant_role(args.email, args.role)
            print("Role granted." if granted else "User already holds that role.")
        elif args.command == "assign-supervisor":
            assign_supervisor(UUID(args.project_id), args.email)
            print("Supervisor assigned.")
        return 0
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
