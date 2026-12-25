from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import CurrentUser, current_user
from app.modules.lifecycle import service
from app.modules.lifecycle.schemas import (
    ApprovalItemOut,
    PhaseDecisionIn,
    PhaseHistoryOut,
    PhaseOut,
)

router = APIRouter(tags=["lifecycle"])


@router.get("/projects/{project_id}/lifecycle", response_model=list[PhaseOut])
def get_project_lifecycle(
    project_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[PhaseOut]:
    return service.get_project_lifecycle(db, user, project_id)


@router.get("/phases/{phase_id}/history", response_model=list[PhaseHistoryOut])
def get_phase_history(
    phase_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[PhaseHistoryOut]:
    return service.get_phase_history(db, user, phase_id)


@router.post("/phases/{phase_id}/submit", response_model=PhaseOut)
def submit_phase(
    phase_id: UUID,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> PhaseOut:
    source_ip = request.client.host if request.client else None
    return service.submit_phase(db, user, phase_id, source_ip=source_ip)


@router.post("/phases/{phase_id}/decision", response_model=PhaseOut)
def decide_phase(
    phase_id: UUID,
    body: PhaseDecisionIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> PhaseOut:
    source_ip = request.client.host if request.client else None
    return service.decide_phase(
        db, user, phase_id, body.action, body.reason, source_ip=source_ip
    )


@router.get("/approvals", response_model=list[ApprovalItemOut])
def list_approvals(
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[ApprovalItemOut]:
    return service.list_approvals(db, user)
