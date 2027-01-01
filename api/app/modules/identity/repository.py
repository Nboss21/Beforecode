from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.modules.identity.models import Profile, RoleAssignment, Token, User


def get_user_by_id(
    db: Session, user_id: UUID, *, for_update: bool = False
) -> User | None:
    """Return a user by primary key, optionally locking the row."""
    if not for_update:
        return db.get(User, user_id)
    return db.scalars(select(User).where(User.id == user_id).with_for_update()).first()


def get_user_by_email(
    db: Session, email: str, *, for_update: bool = False
) -> User | None:
    """Find a user by case-insensitive email address, optionally locking the row."""
    normalized = email.strip().lower()
    stmt = select(User).where(func.lower(User.email) == normalized).limit(1)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def get_user_with_profile(
    db: Session, user_id: UUID, *, for_update: bool = False
) -> tuple[User, Profile] | None:
    """Load a user together with their profile, optionally locking the rows."""
    stmt = (
        select(User, Profile)
        .join(Profile, Profile.user_id == User.id)
        .where(User.id == user_id)
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = db.execute(stmt).first()
    if row is None:
        return None
    return row[0], row[1]


def create_user(
    db: Session,
    *,
    email: str,
    password_hash: str,
    affiliation_status: str = "unaffiliated",
) -> User:
    """Add a new User row and flush without committing."""
    user = User(
        email=email.strip().lower(),
        password_hash=password_hash,
        affiliation_status=affiliation_status,
    )
    db.add(user)
    db.flush()
    return user


def create_profile(db: Session, *, user_id: UUID, full_name: str) -> Profile:
    """Add a new Profile row and flush without committing."""
    profile = Profile(user_id=user_id, full_name=full_name)
    db.add(profile)
    db.flush()
    return profile


def get_active_roles(db: Session, user_id: UUID) -> list[str]:
    """Return active (non-revoked) role names for a user."""
    return list(
        db.scalars(
            select(RoleAssignment.role)
            .where(
                RoleAssignment.user_id == user_id,
                RoleAssignment.revoked_at.is_(None),
            )
            .order_by(RoleAssignment.granted_at.asc())
        ).all()
    )


def add_role_assignment(
    db: Session,
    *,
    user_id: UUID,
    role: str,
    granted_by: UUID | None = None,
) -> RoleAssignment:
    """Add a RoleAssignment row and flush without committing."""
    assignment = RoleAssignment(
        user_id=user_id,
        role=role,
        granted_by=granted_by,
    )
    db.add(assignment)
    db.flush()
    return assignment


def list_role_assignments(
    db: Session,
    user_id: UUID,
    *,
    include_revoked: bool = False,
) -> list[RoleAssignment]:
    """Return role assignment rows for a user, optionally including revoked history."""
    stmt = select(RoleAssignment).where(RoleAssignment.user_id == user_id)
    if not include_revoked:
        stmt = stmt.where(RoleAssignment.revoked_at.is_(None))
    stmt = stmt.order_by(RoleAssignment.granted_at.asc(), RoleAssignment.id.asc())
    return list(db.scalars(stmt).all())


def get_active_role_assignment(
    db: Session,
    user_id: UUID,
    role: str,
    *,
    for_update: bool = False,
) -> RoleAssignment | None:
    """Return the active (non-revoked) assignment for a user and role, if present."""
    stmt = select(RoleAssignment).where(
        RoleAssignment.user_id == user_id,
        RoleAssignment.role == role,
        RoleAssignment.revoked_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def revoke_role_assignment(
    db: Session,
    assignment: RoleAssignment,
    revoked_at: datetime,
) -> RoleAssignment:
    """Soft-revoke a role assignment by setting revoked_at and flushing without committing."""
    assignment.revoked_at = revoked_at
    db.flush()
    return assignment


def create_token(
    db: Session,
    *,
    user_id: UUID,
    token_type: str,
    token_hash: str,
    expires_at: datetime,
    family_id: UUID | None = None,
) -> Token:
    """Add a hashed Token row and flush without committing."""
    token = Token(
        user_id=user_id,
        type=token_type,
        token_hash=token_hash,
        family_id=family_id,
        expires_at=expires_at,
    )
    db.add(token)
    db.flush()
    return token


def get_token_by_hash(
    db: Session,
    token_hash: str,
    token_type: str,
    *,
    for_update: bool = False,
) -> Token | None:
    """Look up a token by SHA-256 hash and type, optionally locking the row."""
    stmt = select(Token).where(
        Token.token_hash == token_hash,
        Token.type == token_type,
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def revoke_unused_tokens(
    db: Session, user_id: UUID, token_type: str, revoked_at: datetime
) -> int:
    """Revoke all unused, unrevoked tokens of a type for a user."""
    result = db.execute(
        update(Token)
        .where(
            Token.user_id == user_id,
            Token.type == token_type,
            Token.used_at.is_(None),
            Token.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return int(result.rowcount or 0)


def revoke_token_family(db: Session, family_id: UUID, revoked_at: datetime) -> int:
    """Revoke all unrevoked refresh tokens belonging to a token family."""
    result = db.execute(
        update(Token)
        .where(
            Token.family_id == family_id,
            Token.type == "refresh",
            Token.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return int(result.rowcount or 0)


def revoke_all_refresh_tokens(
    db: Session, user_id: UUID, revoked_at: datetime
) -> int:
    """Revoke all unrevoked refresh tokens for a user."""
    result = db.execute(
        update(Token)
        .where(
            Token.user_id == user_id,
            Token.type == "refresh",
            Token.revoked_at.is_(None),
        )
        .values(revoked_at=revoked_at)
    )
    return int(result.rowcount or 0)
