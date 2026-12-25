from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity.models import Profile
from app.modules.lifecycle.models import PhaseHistory, PhaseInstance, TemplatePhase
from app.modules.projects.models import Project


def list_project_phases(
    db: Session, project_id: UUID
) -> list[tuple[PhaseInstance, TemplatePhase]]:
    rows = db.execute(
        select(PhaseInstance, TemplatePhase)
        .join(TemplatePhase, TemplatePhase.id == PhaseInstance.template_phase_id)
        .where(PhaseInstance.project_id == project_id)
        .order_by(TemplatePhase.order_no.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def get_phase_with_template(
    db: Session, phase_instance_id: UUID
) -> tuple[PhaseInstance, TemplatePhase] | None:
    row = db.execute(
        select(PhaseInstance, TemplatePhase)
        .join(TemplatePhase, TemplatePhase.id == PhaseInstance.template_phase_id)
        .where(PhaseInstance.id == phase_instance_id)
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def list_phase_history(
    db: Session, phase_instance_id: UUID
) -> list[tuple[PhaseHistory, str]]:
    rows = db.execute(
        select(PhaseHistory, Profile.full_name)
        .join(Profile, Profile.user_id == PhaseHistory.actor_id)
        .where(PhaseHistory.phase_instance_id == phase_instance_id)
        .order_by(PhaseHistory.at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def list_supervisor_approvals(
    db: Session, supervisor_id: UUID
) -> list[tuple[PhaseInstance, TemplatePhase, Project]]:
    rows = db.execute(
        select(PhaseInstance, TemplatePhase, Project)
        .join(TemplatePhase, TemplatePhase.id == PhaseInstance.template_phase_id)
        .join(Project, Project.id == PhaseInstance.project_id)
        .where(
            Project.supervisor_id == supervisor_id,
            PhaseInstance.status == "submitted",
        )
        .order_by(PhaseInstance.submitted_at.asc())
    ).all()
    return [(row[0], row[1], row[2]) for row in rows]
