from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.modules.identity.models import RoleAssignment, User

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated user context loaded from the database."""

    id: UUID
    email: str
    email_verified_at: object | None
    affiliation_status: str
    roles: frozenset[str]

    @property
    def is_affiliated(self) -> bool:
        return self.affiliation_status == "affiliated"

    def has_role(self, role: str) -> bool:
        return role in self.roles


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> CurrentUser:
    """Authenticate bearer JWT and load active user and roles in a separate session."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthorized()

    claims = decode_access_token(credentials.credentials)
    try:
        user_id = UUID(claims["sub"])
    except (ValueError, KeyError) as exc:
        raise Unauthorized() from exc

    with SessionLocal() as auth_db:
        user = auth_db.get(User, user_id)
        if user is None or user.token_version != claims["tv"]:
            raise Unauthorized()

        role_rows = auth_db.scalars(
            select(RoleAssignment.role).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.revoked_at.is_(None),
            )
        ).all()

        return CurrentUser(
            id=user.id,
            email=user.email,
            email_verified_at=user.email_verified_at,
            affiliation_status=user.affiliation_status,
            roles=frozenset(role_rows),
        )


def require_affiliated(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    """Require that the authenticated user is affiliated."""
    if not user.is_affiliated:
        raise Forbidden("Only affiliated users can perform this action")
    return user


def require_roles(*allowed_roles: str) -> Callable[[CurrentUser], CurrentUser]:
    """Return a dependency requiring at least one exact matching active role."""
    if not allowed_roles:
        raise ValueError("At least one role must be specified")
    allowed = frozenset(allowed_roles)

    def _require_roles(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if not any(user.has_role(role) for role in allowed):
            raise Forbidden("Insufficient role")
        return user

    return _require_roles
