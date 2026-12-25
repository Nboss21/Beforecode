from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import create_access_token, utc_now
from app.main import app
from app.modules.identity.models import Profile, RoleAssignment, User
from app.modules.lifecycle.models import LifecycleTemplate, TemplatePhase

TEST_ACCOUNTS = [
    ("owner@test.example", "Owner Student", "affiliated", "Software Engineering", "student"),
    ("contrib@test.example", "Contrib Student", "affiliated", "Software Engineering", "student"),
    ("other@test.example", "Other Student", "affiliated", "Computer Science", "student"),
    ("outside@test.example", "Outside User", "unaffiliated", None, "student"),
    ("sup@test.example", "Assigned Supervisor", "affiliated", "Software Engineering", "supervisor"),
    ("sup2@test.example", "Other Supervisor", "affiliated", "Computer Science", "supervisor"),
    ("admin@test.example", "Admin User", "affiliated", "IT", "admin"),
]

DEFAULT_PHASES = [
    (
        1,
        "Idea",
        "Define the problem and stakeholders.",
        "Write an idea statement (150+ words) and identify stakeholders.",
        [
            {"type": "document_exists", "doc": "idea"},
            {"type": "min_words", "doc": "idea", "section": "idea_statement", "value": 150},
            {"type": "sections_filled", "doc": "idea", "sections": ["stakeholders"]},
        ],
        [],
        "none",
        ["owner"],
    ),
    (
        2,
        "Originality",
        "Check existing projects and explain differentiation.",
        "Run similarity check and write differentiation statements for high matches.",
        [{"type": "assessment_complete"}],
        [1],
        "supervisor",
        ["owner"],
    ),
    (
        3,
        "Literature",
        "Review related work and record sources.",
        "Fill Sources and Review summary.",
        [
            {"type": "document_exists", "doc": "research"},
            {
                "type": "sections_filled",
                "doc": "research",
                "sections": ["sources", "review_summary"],
            },
        ],
        [2],
        "supervisor",
        ["owner", "contributor"],
    ),
    (
        4,
        "Problem",
        "Define problem, justification, objectives, and feasibility.",
        "Complete the PAD document.",
        [
            {"type": "document_exists", "doc": "pad"},
            {
                "type": "sections_filled",
                "doc": "pad",
                "sections": ["problem", "justification", "objectives", "feasibility"],
            },
        ],
        [3],
        "supervisor",
        ["owner", "contributor"],
    ),
    (
        5,
        "Requirements",
        "Write testable functional and non-functional requirements.",
        "Complete the SRS document.",
        [
            {"type": "document_exists", "doc": "srs"},
            {
                "type": "sections_filled",
                "doc": "srs",
                "sections": ["introduction", "functional", "non_functional"],
            },
        ],
        [4],
        "supervisor",
        ["owner", "contributor"],
    ),
    (
        6,
        "Architecture",
        "Model system architecture and diagrams.",
        "Complete use case, class, sequence, and component diagrams.",
        [
            {"type": "document_exists", "doc": "diagram"},
            {
                "type": "sections_filled",
                "doc": "diagram",
                "sections": ["use_case", "class", "sequence", "component"],
            },
        ],
        [5],
        "supervisor",
        ["owner", "contributor"],
    ),
    (
        7,
        "Security",
        "Identify assets, threats, risks, and test cases.",
        "Complete security documentation.",
        [
            {"type": "document_exists", "doc": "other"},
            {
                "type": "sections_filled",
                "doc": "other",
                "sections": ["assets", "threats", "risks", "test_cases"],
            },
        ],
        [6],
        "supervisor",
        ["owner", "contributor"],
    ),
    (
        8,
        "Peer review",
        "Get peer feedback (may be waived in this release).",
        "Peer review or supervisor waiver.",
        [],
        [5, 6, 7],
        "none",
        ["owner"],
    ),
    (
        9,
        "Approval",
        "Supervisor reviews the full package.",
        "Ensure a supervisor is assigned.",
        [{"type": "supervisor_assigned"}],
        [8],
        "supervisor",
        ["owner"],
    ),
    (
        10,
        "Readiness",
        "Confirm development plan and timeline.",
        "Complete development plan and timeline.",
        [
            {"type": "document_exists", "doc": "other"},
            {
                "type": "sections_filled",
                "doc": "other",
                "sections": ["development_plan", "timeline"],
            },
        ],
        [9],
        "supervisor",
        ["owner", "contributor"],
    ),
]


def _alembic_config() -> Config:
    ini_path = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(ini_path.parent / "migrations"))
    return cfg


@pytest.fixture(scope="session")
def migration_engine():
    command.upgrade(_alembic_config(), "head")
    return create_engine(settings.migration_database_url, future=True)


def _truncate_all(engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE audit_log, access_log, provenance_records, "
                "document_versions, section_locks, document_sections, documents, "
                "phase_history, phase_instances, template_phases, lifecycle_templates, "
                "statement_history, similarity_matches, similarity_assessments, "
                "project_embeddings, invitations, project_members, projects, "
                "tokens, role_assignments, profiles, users CASCADE"
            )
        )


def _seed_minimum() -> dict[str, User]:
    now = utc_now()
    users: dict[str, User] = {}
    with SessionLocal.begin() as db:
        for email, full_name, affiliation, dept, role in TEST_ACCOUNTS:
            u = User(
                email=email,
                password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
                email_verified_at=now,
                affiliation_status=affiliation,
            )
            db.add(u)
            db.flush()
            db.add(Profile(user_id=u.id, full_name=full_name, department=dept, academic_year=2026))
            db.add(RoleAssignment(user_id=u.id, role=role, granted_at=now))
            users[email.split("@")[0]] = u

        tmpl = LifecycleTemplate(name="ASTU Capstone Default", version=1, is_default=True)
        db.add(tmpl)
        db.flush()

        for order_no, name, obj, act, rules, deps, approval, roles in DEFAULT_PHASES:
            db.add(
                TemplatePhase(
                    template_id=tmpl.id,
                    order_no=order_no,
                    name=name,
                    objectives=obj,
                    activities=act,
                    rules=rules,
                    depends_on=deps,
                    approval=approval,
                    responsible_roles=roles,
                )
            )
    return users


@pytest.fixture
def seeded_users(migration_engine):
    _truncate_all(migration_engine)
    return _seed_minimum()


@pytest.fixture
def client(seeded_users):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def tokens(seeded_users):
    return {
        name: {"Authorization": f"Bearer {create_access_token(user.id, user.token_version)}"}
        for name, user in seeded_users.items()
    }
