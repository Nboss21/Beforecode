from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser
from app.modules.identity.models import Profile, User
from app.modules.projects.models import Invitation, Project, ProjectMember


def build_search_vector(
    title: str,
    keywords: list[str],
    technologies: list[str],
    abstract: str,
):
    """Build weighted PostgreSQL tsvector expression for a project."""
    kw_tech = " ".join([*keywords, *technologies])
    return (
        func.setweight(
            func.to_tsvector("english", func.coalesce(title, "")), text("'A'")
        )
        .op("||")(
            func.setweight(
                func.to_tsvector("english", func.coalesce(kw_tech, "")),
                text("'B'"),
            )
        )
        .op("||")(
            func.setweight(
                func.to_tsvector("english", func.coalesce(abstract, "")),
                text("'C'"),
            )
        )
    )


def visibility_clause(user: CurrentUser):
    """SQLAlchemy WHERE clause enforcing project visibility for the caller."""
    is_active_member = exists(
        select(1).where(
            ProjectMember.project_id == Project.id,
            ProjectMember.user_id == user.id,
            ProjectMember.left_at.is_(None),
        )
    )
    clauses = [
        Project.visibility == "public_abstract",
        is_active_member,
    ]
    if user.has_role("supervisor"):
        clauses.append(Project.supervisor_id == user.id)
    if user.is_affiliated:
        clauses.append(Project.visibility == "astu_internal")
    return or_(*clauses)


def get_project_by_id(db: Session, project_id: UUID) -> Project | None:
    return db.get(Project, project_id)


def get_active_member(
    db: Session, project_id: UUID, user_id: UUID
) -> ProjectMember | None:
    return db.scalars(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
            ProjectMember.left_at.is_(None),
        )
    ).first()


def list_active_members(db: Session, project_id: UUID) -> list[tuple[ProjectMember, str]]:
    rows = db.execute(
        select(ProjectMember, Profile.full_name)
        .join(Profile, Profile.user_id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.left_at.is_(None),
        )
        .order_by(ProjectMember.joined_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def search_projects(
    db: Session,
    user: CurrentUser,
    *,
    q: str | None,
    state: str | None,
    category: str | None,
    technology: str | None,
    year: int | None,
    department: str | None,
    mine: bool | None,
    sort: str,
    page: int,
    page_size: int,
) -> tuple[list[Project], int]:
    """Search and filter visible projects with pagination."""
    conditions = [visibility_clause(user)]

    ts_query = None
    if q and q.strip():
        ts_query = func.websearch_to_tsquery("english", q.strip())
        conditions.append(Project.search_vector.op("@@")(ts_query))

    if state:
        conditions.append(Project.state == state)
    if category:
        conditions.append(Project.category == category)
    if technology:
        tech_col = func.unnest(Project.technologies).column_valued("val")
        conditions.append(
            exists(select(1).where(func.lower(tech_col) == technology.strip().lower()))
        )
    if year is not None:
        conditions.append(Project.academic_year == year)
    if department:
        conditions.append(
            exists(
                select(1)
                .select_from(ProjectMember)
                .join(Profile, Profile.user_id == ProjectMember.user_id)
                .where(
                    ProjectMember.project_id == Project.id,
                    ProjectMember.project_role == "owner",
                    ProjectMember.left_at.is_(None),
                    func.lower(Profile.department) == department.strip().lower(),
                )
            )
        )
    if mine:
        mine_clauses = [
            exists(
                select(1).where(
                    ProjectMember.project_id == Project.id,
                    ProjectMember.user_id == user.id,
                    ProjectMember.left_at.is_(None),
                )
            )
        ]
        if user.has_role("supervisor"):
            mine_clauses.append(Project.supervisor_id == user.id)
        conditions.append(or_(*mine_clauses))

    where_expr = and_(*conditions)
    total = db.scalar(select(func.count()).select_from(Project).where(where_expr)) or 0

    stmt = select(Project).where(where_expr)
    if ts_query is not None and sort != "title":
        stmt = stmt.order_by(
            func.ts_rank(Project.search_vector, ts_query).desc(),
            Project.created_at.desc(),
        )
    elif sort == "title":
        stmt = stmt.order_by(Project.title.asc(), Project.created_at.desc())
    else:
        stmt = stmt.order_by(Project.created_at.desc())

    offset = (page - 1) * page_size
    items = list(db.scalars(stmt.limit(page_size).offset(offset)).all())
    return items, total


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalars(
        select(User).where(func.lower(User.email) == email.strip().lower())
    ).first()


def find_pending_invitation(
    db: Session, project_id: UUID, email: str
) -> Invitation | None:
    return db.scalars(
        select(Invitation).where(
            Invitation.project_id == project_id,
            func.lower(Invitation.email) == email.strip().lower(),
            Invitation.status == "pending",
        )
    ).first()


def list_pending_invitations_for_email(
    db: Session, email: str
) -> list[tuple[Invitation, str]]:
    rows = db.execute(
        select(Invitation, Project.title)
        .join(Project, Project.id == Invitation.project_id)
        .where(
            func.lower(Invitation.email) == email.strip().lower(),
            Invitation.status == "pending",
            Invitation.expires_at > func.now(),
        )
        .order_by(Invitation.expires_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def list_membership_history(
    db: Session, project_id: UUID
) -> list[tuple[ProjectMember, str]]:
    rows = db.execute(
        select(ProjectMember, Profile.full_name)
        .join(Profile, Profile.user_id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(ProjectMember.joined_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]
