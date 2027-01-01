import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.modules.identity.models import RoleAssignment, User
from app.modules.lifecycle.models import LifecycleTemplate, TemplatePhase
from app.modules.projects.models import Project
from app.modules.provenance.models import AuditLog

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.admin import assign_supervisor, grant_role  # noqa: E402
from scripts.create_admin import create_admin  # noqa: E402
from scripts.seed import run_seed  # noqa: E402

from tests.conftest import _truncate_all  # noqa: E402


def test_create_admin_and_admin_cli(client, seeded_users):
    # create_admin creates once, idempotent second time
    assert create_admin("chief@astu.edu.et", "river-stone-42x", "Chief Admin") is True
    assert create_admin("chief@astu.edu.et", "river-stone-42x", "Chief Admin") is False

    with pytest.raises(ValueError):
        create_admin("bad-email", "river-stone-42x")
    with pytest.raises(ValueError):
        create_admin("valid@astu.edu.et", "short")

    # Create a project owned by owner@test.example
    with SessionLocal() as db:
        owner = db.scalars(select(User).where(User.email == "owner@test.example")).first()
        proj = Project(
            title="Admin CLI Test Project",
            abstract="Testing supervisor assignment.",
            problem_statement="Need supervisor.",
            objectives="Assign supervisor via CLI.",
            category="web_mobile",
            keywords=["admin"],
            technologies=["Python"],
            academic_year=2026,
            visibility="astu_internal",
        )
        db.add(proj)
        db.commit()
        proj_id = proj.id
        owner_id = owner.id

    # other@test does not have supervisor role -> assign_supervisor refuses
    with pytest.raises(ValueError):
        assign_supervisor(proj_id, "other@test.example")

    # Grant supervisor role to other@test -> idempotent
    assert grant_role("other@test.example", "supervisor") is True
    assert grant_role("other@test.example", "supervisor") is False

    # Now assign_supervisor succeeds and writes audit_log
    assign_supervisor(proj_id, "other@test.example")
    with SessionLocal() as db:
        updated = db.get(Project, proj_id)
        other = db.scalars(select(User).where(User.email == "other@test.example")).first()
        assert updated.supervisor_id == other.id
        audits = db.scalars(
            select(AuditLog).where(
                AuditLog.action.in_(["admin.create", "role.grant", "supervisor.assign"])
            )
        ).all()
        assert len(audits) == 3
        assert owner_id != other.id


def test_bt35_seed_idempotent_100_projects_and_malformed_csv_rollback(
    migration_engine, tmp_path
):
    _truncate_all(migration_engine)

    # First run
    first = run_seed()
    assert first["users_created"] == 7
    assert first["projects_created"] == 100

    # Second run must be idempotent
    second = run_seed()
    assert second["users_created"] == 0
    assert second["projects_created"] == 0

    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LifecycleTemplate)) == 1
        assert db.scalar(select(func.count()).select_from(TemplatePhase)) == 10
        assert db.scalar(select(func.count()).select_from(User)) == 7
        assert db.scalar(select(func.count()).select_from(Project)) == 100
        assert (
            db.scalar(
                select(func.count())
                .select_from(RoleAssignment)
                .where(RoleAssignment.revoked_at.is_(None))
            )
            == 7
        )

    # Malformed CSV: missing column -> raises ValueError and writes nothing
    _truncate_all(migration_engine)
    bad_cols = tmp_path / "bad_cols.csv"
    bad_cols.write_text("title,abstract\nOnly Two,Cols\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing required CSV columns"):
        run_seed(bad_cols)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Project)) == 0

    # Malformed CSV: invalid category -> raises ValueError and rolls back
    bad_cat = tmp_path / "bad_cat.csv"
    bad_cat.write_text(
        "title,abstract,problem_statement,objectives,category,"
        "keywords,technologies,academic_year,visibility\n"
        "Valid Title Here,Some abstract,Problem,Objectives,blockchain,"
        "kw,Python,2026,astu_internal\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid category"):
        run_seed(bad_cat)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Project)) == 0
