"""Idempotent seed script for default lifecycle template, test users, and 100 projects."""

import csv
import os
import secrets
import sys
from pathlib import Path

from argon2 import PasswordHasher
from sqlalchemy import func, select

API_DIR = Path(__file__).resolve().parents[1] / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.core.db import SessionLocal  # noqa: E402
from app.core.security import utc_now  # noqa: E402
from app.modules.identity.models import Profile, RoleAssignment, User  # noqa: E402
from app.modules.lifecycle.models import (  # noqa: E402
    LifecycleTemplate,
    PhaseInstance,
    TemplatePhase,
)
from app.modules.projects.models import Project, ProjectMember  # noqa: E402
from app.modules.projects.repository import build_search_vector  # noqa: E402
from app.modules.provenance.service import append_record  # noqa: E402

DEFAULT_CSV_PATH = Path(__file__).resolve().parent / "data" / "projects_seed.csv"

REQUIRED_COLUMNS = (
    "title",
    "abstract",
    "problem_statement",
    "objectives",
    "category",
    "keywords",
    "technologies",
    "academic_year",
    "visibility",
)

VALID_CATEGORIES = {"web_mobile", "ai_ml", "embedded_iot", "research"}
VALID_VISIBILITIES = {"private", "team_supervisor", "astu_internal", "public_abstract"}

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

_ph = PasswordHasher()


def _parse_list(raw: str) -> list[str]:
    sep = ";" if ";" in raw else ","
    return [item.strip() for item in raw.split(sep) if item.strip()]


def load_and_validate_csv(csv_path: Path) -> list[dict]:
    """Validate CSV headers and all rows before any database writes occur."""
    if not csv_path.exists():
        raise ValueError(f"Seed CSV not found: {csv_path}")

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("Seed CSV is empty")
        missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"Missing required CSV columns: {', '.join(missing_cols)}")

        rows: list[dict] = []
        seen_titles: set[str] = set()
        for idx, raw in enumerate(reader, start=2):
            title = (raw.get("title") or "").strip()
            abstract = (raw.get("abstract") or "").strip()
            problem = (raw.get("problem_statement") or "").strip()
            objectives = (raw.get("objectives") or "").strip()
            category = (raw.get("category") or "").strip()
            keywords = _parse_list(raw.get("keywords") or "")
            technologies = _parse_list(raw.get("technologies") or "")
            year_raw = (raw.get("academic_year") or "").strip()
            visibility = (raw.get("visibility") or "").strip()

            if not (5 <= len(title) <= 150):
                raise ValueError(f"Row {idx}: title length must be 5..150")
            if title.lower() in seen_titles:
                raise ValueError(f"Row {idx}: duplicate title '{title}'")
            seen_titles.add(title.lower())

            if not (1 <= len(abstract) <= 5000):
                raise ValueError(f"Row {idx}: abstract length must be 1..5000")
            if not problem:
                raise ValueError(f"Row {idx}: problem_statement cannot be empty")
            if not objectives:
                raise ValueError(f"Row {idx}: objectives cannot be empty")
            if category not in VALID_CATEGORIES:
                raise ValueError(f"Row {idx}: invalid category '{category}'")
            if not keywords:
                raise ValueError(f"Row {idx}: keywords cannot be empty")
            if not technologies:
                raise ValueError(f"Row {idx}: technologies cannot be empty")
            try:
                academic_year = int(year_raw)
            except ValueError as exc:
                raise ValueError(f"Row {idx}: invalid academic_year '{year_raw}'") from exc
            if not (2000 <= academic_year <= 2100):
                raise ValueError(f"Row {idx}: academic_year out of range")
            if visibility not in VALID_VISIBILITIES:
                raise ValueError(f"Row {idx}: invalid visibility '{visibility}'")

            rows.append(
                {
                    "title": title,
                    "abstract": abstract,
                    "problem_statement": problem,
                    "objectives": objectives,
                    "category": category,
                    "keywords": keywords,
                    "technologies": technologies,
                    "academic_year": academic_year,
                    "visibility": visibility,
                }
            )

    if not rows:
        raise ValueError("Seed CSV contains no project rows")
    return rows


def run_seed(csv_path: Path = DEFAULT_CSV_PATH) -> dict[str, int]:
    """Idempotently seed default template, test users, and projects in one transaction."""
    project_rows = load_and_validate_csv(csv_path)
    test_password = os.getenv("SEED_TEST_PASSWORD") or secrets.token_urlsafe(16)
    password_hash = _ph.hash(test_password)
    now = utc_now()

    users_created = 0
    projects_created = 0

    with SessionLocal.begin() as db:
        # 1. Default lifecycle template + 10 phases
        tmpl = db.scalars(
            select(LifecycleTemplate).where(LifecycleTemplate.is_default.is_(True)).limit(1)
        ).first()
        if tmpl is None:
            tmpl = LifecycleTemplate(name="ASTU Capstone Default", version=1, is_default=True)
            db.add(tmpl)
            db.flush()

        existing_orders = set(
            db.scalars(
                select(TemplatePhase.order_no).where(TemplatePhase.template_id == tmpl.id)
            ).all()
        )
        template_phases: list[TemplatePhase] = []
        for order_no, name, obj, act, rules, deps, approval, roles in DEFAULT_PHASES:
            if order_no not in existing_orders:
                tp = TemplatePhase(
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
                db.add(tp)
                template_phases.append(tp)
        db.flush()
        if len(template_phases) < len(DEFAULT_PHASES):
            template_phases = list(
                db.scalars(
                    select(TemplatePhase)
                    .where(TemplatePhase.template_id == tmpl.id)
                    .order_by(TemplatePhase.order_no.asc())
                ).all()
            )

        # 2. Test users
        user_by_key: dict[str, User] = {}
        for email, full_name, affiliation, dept, role in TEST_ACCOUNTS:
            u = db.scalars(
                select(User).where(func.lower(User.email) == email.lower())
            ).first()
            if u is None:
                u = User(
                    email=email,
                    password_hash=password_hash,
                    email_verified_at=now,
                    affiliation_status=affiliation,
                )
                db.add(u)
                db.flush()
                db.add(
                    Profile(
                        user_id=u.id,
                        full_name=full_name,
                        department=dept,
                        academic_year=2026,
                    )
                )
                users_created += 1

            has_role = db.scalars(
                select(RoleAssignment).where(
                    RoleAssignment.user_id == u.id,
                    RoleAssignment.role == role,
                    RoleAssignment.revoked_at.is_(None),
                )
            ).first()
            if has_role is None:
                db.add(RoleAssignment(user_id=u.id, role=role, granted_at=now))

            user_by_key[email.split("@")[0]] = u

        owner_user = user_by_key["owner"]
        other_user = user_by_key["other"]
        sup_user = user_by_key["sup"]

        # 3. Projects from validated CSV
        existing_titles = {
            t.lower() for t in db.scalars(select(Project.title)).all()
        }
        for idx, row in enumerate(project_rows):
            if row["title"].lower() in existing_titles:
                continue

            project_owner = owner_user if idx % 2 == 0 else other_user
            project = Project(
                title=row["title"],
                abstract=row["abstract"],
                problem_statement=row["problem_statement"],
                objectives=row["objectives"],
                category=row["category"],
                keywords=row["keywords"],
                technologies=row["technologies"],
                academic_year=row["academic_year"],
                state="proposed",
                visibility=row["visibility"],
                supervisor_id=sup_user.id if idx < 10 else None,
                search_vector=build_search_vector(
                    row["title"],
                    row["keywords"],
                    row["technologies"],
                    row["abstract"],
                ),
                created_at=now,
                updated_at=now,
            )
            db.add(project)
            db.flush()

            db.add(
                ProjectMember(
                    project_id=project.id,
                    user_id=project_owner.id,
                    project_role="owner",
                    joined_at=now,
                )
            )
            for tp in template_phases:
                status = "open" if tp.order_no == 1 and not tp.depends_on else "locked"
                db.add(
                    PhaseInstance(
                        project_id=project.id,
                        template_phase_id=tp.id,
                        status=status,
                    )
                )
            append_record(
                db,
                project_id=project.id,
                event="project.created",
                payload_data={"project_id": str(project.id), "title": project.title},
                actor_id=project_owner.id,
            )
            existing_titles.add(row["title"].lower())
            projects_created += 1

    return {"users_created": users_created, "projects_created": projects_created}


def main() -> int:
    csv_arg = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV_PATH
    try:
        summary = run_seed(csv_arg)
        print(
            f"Seed complete: {summary['users_created']} users created, "
            f"{summary['projects_created']} projects created."
        )
        return 0
    except ValueError as exc:
        print(f"Seed validation error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
