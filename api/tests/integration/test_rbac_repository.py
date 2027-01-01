import pytest
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal
from app.core.deps import current_user, require_roles
from app.core.errors import Forbidden
from app.core.security import create_access_token, utc_now
from app.modules.identity import repository as repo
from app.modules.identity.models import RoleAssignment


def test_list_role_assignments_active_and_history(seeded_users):
    user = seeded_users["other"]
    admin = seeded_users["admin"]

    with SessionLocal() as db:
        with db.begin():
            sup = repo.add_role_assignment(
                db, user_id=user.id, role="supervisor", granted_by=admin.id
            )
            repo.revoke_role_assignment(db, sup, utc_now())

    with SessionLocal() as db:
        active = repo.list_role_assignments(db, user.id)
        assert [row.role for row in active] == ["student"]
        assert all(row.revoked_at is None for row in active)

        history = repo.list_role_assignments(db, user.id, include_revoked=True)
        assert [row.role for row in history] == ["student", "supervisor"]
        assert history[0].revoked_at is None
        assert history[1].revoked_at is not None
        assert history[1].granted_by == admin.id


def test_get_active_role_assignment_for_update_and_soft_revoke(seeded_users):
    user = seeded_users["other"]

    with SessionLocal() as db:
        with db.begin():
            sup = repo.add_role_assignment(db, user_id=user.id, role="supervisor")
            sup_id = sup.id

    with SessionLocal() as db:
        assert repo.get_active_role_assignment(db, user.id, "admin") is None
        found = repo.get_active_role_assignment(
            db, user.id, "supervisor", for_update=True
        )
        assert found is not None
        assert found.id == sup_id

        # Revoke without committing — rollback must keep the role active
        repo.revoke_role_assignment(db, found, utc_now())
        db.rollback()

    with SessionLocal() as db:
        with db.begin():
            still_active = repo.get_active_role_assignment(
                db, user.id, "supervisor", for_update=True
            )
            assert still_active is not None
            assert still_active.revoked_at is None
            repo.revoke_role_assignment(db, still_active, utc_now())

    with SessionLocal() as db:
        assert repo.get_active_role_assignment(db, user.id, "supervisor") is None
        row = db.get(RoleAssignment, sup_id)
        assert row is not None
        assert row.revoked_at is not None
        assert repo.get_active_roles(db, user.id) == ["student"]


def test_multi_role_revocation_takes_effect_immediately_on_live_jwt(seeded_users):
    user = seeded_users["owner"]
    token = create_access_token(user.id, user.token_version)
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    with SessionLocal() as db:
        with db.begin():
            repo.add_role_assignment(db, user_id=user.id, role="supervisor")

    before = current_user(creds)
    assert before.roles == frozenset({"student", "supervisor"})
    assert require_roles("supervisor")(before) is before
    assert require_roles("student")(before) is before

    with SessionLocal() as db:
        with db.begin():
            assignment = repo.get_active_role_assignment(
                db, user.id, "supervisor", for_update=True
            )
            assert assignment is not None
            repo.revoke_role_assignment(db, assignment, utc_now())

    after = current_user(creds)
    assert after.roles == frozenset({"student"})
    assert require_roles("student")(after) is after
    with pytest.raises(Forbidden):
        require_roles("supervisor")(after)


def test_duplicate_active_role_rejected_and_regrant_allowed_after_revoke(seeded_users):
    user = seeded_users["other"]

    with SessionLocal() as db:
        with db.begin():
            first = repo.add_role_assignment(db, user_id=user.id, role="supervisor")
            first_id = first.id

    with pytest.raises(IntegrityError):
        with SessionLocal() as db:
            with db.begin():
                repo.add_role_assignment(db, user_id=user.id, role="supervisor")

    with SessionLocal() as db:
        with db.begin():
            active = repo.get_active_role_assignment(
                db, user.id, "supervisor", for_update=True
            )
            assert active is not None
            repo.revoke_role_assignment(db, active, utc_now())
            second = repo.add_role_assignment(db, user_id=user.id, role="supervisor")
            second_id = second.id

    assert second_id != first_id
    with SessionLocal() as db:
        all_sup_rows = db.scalars(
            select(RoleAssignment).where(
                RoleAssignment.user_id == user.id,
                RoleAssignment.role == "supervisor",
            )
        ).all()
        assert len(all_sup_rows) == 2
        assert sum(1 for r in all_sup_rows if r.revoked_at is None) == 1
        assert repo.get_active_roles(db, user.id) == ["student", "supervisor"]
