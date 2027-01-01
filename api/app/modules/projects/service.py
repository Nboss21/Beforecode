from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.security import utc_now
from app.modules.identity.models import Profile
from app.modules.lifecycle.models import LifecycleTemplate, PhaseInstance, TemplatePhase
from app.modules.projects import repository as repo
from app.modules.projects.models import Invitation, Project, ProjectMember
from app.modules.projects.schemas import (
    HistoryEntryOut,
    InvitationOut,
    ProjectCreate,
    ProjectMemberOut,
    ProjectOut,
    ProjectPage,
    ProjectSummaryOut,
    ProjectUpdate,
)
from app.modules.provenance.models import ProvenanceRecord
from app.modules.provenance.service import append_record
from app.modules.similarity.service import trigger_project_embedding

ALLOWED_STATE_TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"ongoing", "archived"},
    "ongoing": {"completed", "archived"},
    "completed": {"archived"},
    "archived": set(),
}


def is_assigned_supervisor(user: CurrentUser, project: Project) -> bool:
    """Return True only when user is assigned supervisor and holds active supervisor role."""
    return project.supervisor_id == user.id and user.has_role("supervisor")


def can_view_project(db: Session, user: CurrentUser, project: Project) -> bool:
    """Central visibility check matching SEC-08 and the authorization matrix."""
    if project.visibility == "public_abstract":
        return True
    if project.visibility == "astu_internal" and user.is_affiliated:
        return True
    if is_assigned_supervisor(user, project):
        return True
    return repo.get_active_member(db, project.id, user.id) is not None


def get_visible_project(db: Session, user: CurrentUser, project_id: UUID) -> Project:
    """Load a project or raise NotFound (404) if missing or not visible."""
    project = repo.get_project_by_id(db, project_id)
    if project is None or not can_view_project(db, user, project):
        raise NotFound()
    return project


def require_owner(db: Session, user: CurrentUser, project_id: UUID) -> Project:
    """Ensure the caller can view the project and is its active owner."""
    project = get_visible_project(db, user, project_id)
    member = repo.get_active_member(db, project.id, user.id)
    if member is None or member.project_role != "owner":
        raise Forbidden("Only the project owner can perform this action")
    return project


def require_member_or_supervisor(
    db: Session, user: CurrentUser, project_id: UUID
) -> Project:
    """Ensure the caller is an active member or the assigned supervisor."""
    project = get_visible_project(db, user, project_id)
    if is_assigned_supervisor(user, project):
        return project
    if repo.get_active_member(db, project.id, user.id) is not None:
        return project
    raise Forbidden("Only project members or the assigned supervisor can access this")


def compute_allowed_actions(
    db: Session, user: CurrentUser, project: Project
) -> list[str]:
    """Compute allowed actions for the caller on a project."""
    member = repo.get_active_member(db, project.id, user.id)
    if member is not None and member.project_role == "owner":
        return ["edit", "invite", "check_similarity", "lifecycle", "documents"]
    if member is not None:
        return ["lifecycle", "documents"]
    if is_assigned_supervisor(user, project):
        return ["lifecycle", "documents"]
    return []


def _to_project_out(db: Session, user: CurrentUser, project: Project) -> ProjectOut:
    member_rows = repo.list_active_members(db, project.id)
    members = [
        ProjectMemberOut(
            user_id=m.user_id,
            full_name=full_name,
            project_role=m.project_role,
            joined_at=m.joined_at,
        )
        for m, full_name in member_rows
    ]
    return ProjectOut(
        id=project.id,
        title=project.title,
        abstract=project.abstract,
        problem_statement=project.problem_statement,
        objectives=project.objectives,
        description=project.description,
        category=project.category,
        keywords=project.keywords,
        technologies=project.technologies,
        academic_year=project.academic_year,
        state=project.state,
        visibility=project.visibility,
        supervisor_id=project.supervisor_id,
        created_at=project.created_at,
        updated_at=project.updated_at,
        members=members,
        allowed_actions=compute_allowed_actions(db, user, project),
    )


def search_projects(
    db: Session,
    user: CurrentUser,
    *,
    q: str | None = None,
    state: str | None = None,
    category: str | None = None,
    technology: str | None = None,
    year: int | None = None,
    department: str | None = None,
    mine: bool | None = None,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 20,
) -> ProjectPage:
    items, total = repo.search_projects(
        db,
        user,
        q=q,
        state=state,
        category=category,
        technology=technology,
        year=year,
        department=department,
        mine=mine,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return ProjectPage(
        items=[
            ProjectSummaryOut(
                id=p.id,
                title=p.title,
                abstract=p.abstract,
                category=p.category,
                keywords=p.keywords,
                technologies=p.technologies,
                academic_year=p.academic_year,
                state=p.state,
                visibility=p.visibility,
                created_at=p.created_at,
            )
            for p in items
        ],
        page=page,
        page_size=page_size,
        total=total,
    )


def create_project(
    db: Session,
    user: CurrentUser,
    data: ProjectCreate,
    source_ip: str | None = None,
) -> ProjectOut:
    """Register a project, owner membership, 10 phase instances, provenance, and audit."""
    if not user.is_affiliated:
        raise Forbidden("Only affiliated users can register projects")

    with db.begin():
        now = utc_now()
        project = Project(
            title=data.title.strip(),
            abstract=data.abstract.strip(),
            problem_statement=data.problem_statement.strip(),
            objectives=data.objectives.strip(),
            description=data.description.strip() if data.description else None,
            category=data.category,
            keywords=[k.strip() for k in data.keywords if k.strip()],
            technologies=[t.strip() for t in data.technologies if t.strip()],
            academic_year=data.academic_year,
            state="proposed",
            visibility=data.visibility,
            search_vector=repo.build_search_vector(
                data.title.strip(),
                data.keywords,
                data.technologies,
                data.abstract.strip(),
            ),
            created_at=now,
            updated_at=now,
        )
        db.add(project)
        db.flush()

        owner_member = ProjectMember(
            project_id=project.id,
            user_id=user.id,
            project_role="owner",
            joined_at=now,
        )
        db.add(owner_member)

        default_template = db.scalars(
            select(LifecycleTemplate)
            .where(LifecycleTemplate.is_default.is_(True))
            .limit(1)
        ).first()
        if default_template is not None:
            template_phases = db.scalars(
                select(TemplatePhase)
                .where(TemplatePhase.template_id == default_template.id)
                .order_by(TemplatePhase.order_no.asc())
            ).all()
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
            payload_data={
                "project_id": str(project.id),
                "title": project.title,
                "owner_id": str(user.id),
                "visibility": project.visibility,
            },
            actor_id=user.id,
        )
        record_audit(
            db,
            actor_id=user.id,
            action="project.create",
            target_type="project",
            target_id=project.id,
            source_ip=source_ip,
        )

    trigger_project_embedding(project.id)
    return _to_project_out(db, user, project)


def get_project_detail(
    db: Session, user: CurrentUser, project_id: UUID
) -> ProjectOut:
    project = get_visible_project(db, user, project_id)
    return _to_project_out(db, user, project)


def validate_state_transition(current_state: str, target_state: str) -> None:
    """Enforce R-09 allowed project state transitions."""
    if current_state == target_state:
        return
    allowed = ALLOWED_STATE_TRANSITIONS.get(current_state, set())
    if target_state not in allowed:
        raise Conflict(
            f"Cannot transition project state from '{current_state}' to '{target_state}'"
        )


def update_project(
    db: Session,
    user: CurrentUser,
    project_id: UUID,
    data: ProjectUpdate,
    source_ip: str | None = None,
) -> ProjectOut:
    text_changed = False
    with db.begin():
        project = require_owner(db, user, project_id)

        if data.state is not None and data.state != project.state:
            validate_state_transition(project.state, data.state)
            project.state = data.state

        if data.title is not None:
            project.title = data.title.strip()
            text_changed = True
        if data.abstract is not None:
            project.abstract = data.abstract.strip()
            text_changed = True
        if data.problem_statement is not None:
            project.problem_statement = data.problem_statement.strip()
            text_changed = True
        if data.objectives is not None:
            project.objectives = data.objectives.strip()
            text_changed = True
        if data.description is not None:
            project.description = data.description.strip()
            text_changed = True
        if data.category is not None:
            project.category = data.category
        if data.keywords is not None:
            project.keywords = [k.strip() for k in data.keywords if k.strip()]
            text_changed = True
        if data.technologies is not None:
            project.technologies = [t.strip() for t in data.technologies if t.strip()]
            text_changed = True
        if data.academic_year is not None:
            project.academic_year = data.academic_year
        if data.visibility is not None:
            project.visibility = data.visibility

        project.updated_at = utc_now()
        if text_changed:
            project.search_vector = repo.build_search_vector(
                project.title,
                project.keywords,
                project.technologies,
                project.abstract,
            )

        record_audit(
            db,
            actor_id=user.id,
            action="project.update",
            target_type="project",
            target_id=project.id,
            source_ip=source_ip,
        )

    if text_changed:
        trigger_project_embedding(project.id)
    return _to_project_out(db, user, project)


def invite_contributor(
    db: Session,
    user: CurrentUser,
    project_id: UUID,
    email: str,
    source_ip: str | None = None,
) -> None:
    normalized_email = email.strip().lower()
    with db.begin():
        project = require_owner(db, user, project_id)

        existing_user = repo.find_user_by_email(db, normalized_email)
        if existing_user is not None:
            if repo.get_active_member(db, project.id, existing_user.id) is not None:
                raise Conflict("User is already a member of this project")

        pending = repo.find_pending_invitation(db, project.id, normalized_email)
        now = utc_now()
        if pending is not None:
            if pending.expires_at > now:
                raise Conflict("An active invitation already exists for this email")
            pending.status = "expired"

        inv = Invitation(
            project_id=project.id,
            email=normalized_email,
            status="pending",
            invited_by=user.id,
            expires_at=now + timedelta(days=7),
        )
        db.add(inv)
        record_audit(
            db,
            actor_id=user.id,
            action="project.invite",
            target_type="project",
            target_id=project.id,
            source_ip=source_ip,
        )


def list_my_invitations(db: Session, user: CurrentUser) -> list[InvitationOut]:
    if user.email_verified_at is None:
        return []
    rows = repo.list_pending_invitations_for_email(db, user.email)
    return [
        InvitationOut(
            id=inv.id,
            project_id=inv.project_id,
            project_title=title,
            email=inv.email,
            status=inv.status,
            invited_by=inv.invited_by,
            expires_at=inv.expires_at,
        )
        for inv, title in rows
    ]


def _get_invitee_invitation(
    db: Session, user: CurrentUser, invitation_id: UUID
) -> Invitation:
    inv = db.get(Invitation, invitation_id)
    if (
        inv is None
        or user.email_verified_at is None
        or inv.email.lower() != user.email.lower()
    ):
        raise NotFound()

    now = utc_now()
    if inv.status != "pending":
        raise Conflict(f"Invitation is already {inv.status}")
    if inv.expires_at <= now:
        inv.status = "expired"
        raise Conflict("Invitation has expired")
    return inv


def accept_invitation(
    db: Session,
    user: CurrentUser,
    invitation_id: UUID,
    source_ip: str | None = None,
) -> None:
    with db.begin():
        inv = _get_invitee_invitation(db, user, invitation_id)
        if repo.get_active_member(db, inv.project_id, user.id) is not None:
            raise Conflict("Already a member of this project")

        now = utc_now()
        inv.status = "accepted"
        db.add(
            ProjectMember(
                project_id=inv.project_id,
                user_id=user.id,
                project_role="contributor",
                joined_at=now,
            )
        )
        append_record(
            db,
            project_id=inv.project_id,
            event="member.joined",
            payload_data={
                "project_id": str(inv.project_id),
                "user_id": str(user.id),
                "role": "contributor",
            },
            actor_id=user.id,
        )
        record_audit(
            db,
            actor_id=user.id,
            action="membership.accept",
            target_type="project",
            target_id=inv.project_id,
            source_ip=source_ip,
        )


def decline_invitation(
    db: Session,
    user: CurrentUser,
    invitation_id: UUID,
    source_ip: str | None = None,
) -> None:
    with db.begin():
        inv = _get_invitee_invitation(db, user, invitation_id)
        inv.status = "declined"
        record_audit(
            db,
            actor_id=user.id,
            action="membership.decline",
            target_type="project",
            target_id=inv.project_id,
            source_ip=source_ip,
        )


def remove_member(
    db: Session,
    user: CurrentUser,
    project_id: UUID,
    target_user_id: UUID,
    source_ip: str | None = None,
) -> None:
    with db.begin():
        project = require_owner(db, user, project_id)
        if target_user_id == user.id:
            raise Conflict("Project owner cannot remove themselves")

        member = repo.get_active_member(db, project.id, target_user_id)
        if member is None:
            raise NotFound("Member not found")

        member.left_at = utc_now()
        append_record(
            db,
            project_id=project.id,
            event="member.removed",
            payload_data={
                "project_id": str(project.id),
                "user_id": str(target_user_id),
            },
            actor_id=user.id,
        )
        record_audit(
            db,
            actor_id=user.id,
            action="membership.remove",
            target_type="project",
            target_id=project.id,
            source_ip=source_ip,
        )


def get_project_history(
    db: Session, user: CurrentUser, project_id: UUID
) -> list[HistoryEntryOut]:
    """Return ordered ownership and contribution events for members and supervisor."""
    project = require_member_or_supervisor(db, user, project_id)

    events: list[HistoryEntryOut] = []
    for member, full_name in repo.list_membership_history(db, project.id):
        events.append(
            HistoryEntryOut(
                id=member.id,
                event=f"member.joined ({member.project_role})",
                actor_id=member.user_id,
                actor_name=full_name,
                at=member.joined_at,
                details={"project_role": member.project_role},
            )
        )
        if member.left_at is not None:
            events.append(
                HistoryEntryOut(
                    id=member.id,
                    event="member.left",
                    actor_id=member.user_id,
                    actor_name=full_name,
                    at=member.left_at,
                    details={"project_role": member.project_role},
                )
            )

    prov_rows = db.execute(
        select(ProvenanceRecord, Profile.full_name)
        .join(Profile, Profile.user_id == ProvenanceRecord.actor_id)
        .where(
            ProvenanceRecord.project_id == project.id,
            ProvenanceRecord.event.in_(["project.created", "version.save"]),
        )
        .order_by(ProvenanceRecord.created_at.asc())
    ).all()
    for rec, full_name in prov_rows:
        events.append(
            HistoryEntryOut(
                id=rec.id,
                event=rec.event,
                actor_id=rec.actor_id,
                actor_name=full_name,
                at=rec.created_at,
                details=None,
            )
        )

    events.sort(key=lambda e: e.at)
    return events
