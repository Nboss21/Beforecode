from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import CurrentUser, current_user
from app.core.ratelimit import limiter
from app.modules.similarity import service
from app.modules.similarity.schemas import (
    AssessmentOut,
    AssessmentStartedOut,
    StatementUpdateIn,
)

router = APIRouter(tags=["similarity"])


@router.post(
    "/projects/{project_id}/similarity",
    response_model=AssessmentStartedOut,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit("10/minute")
def start_similarity_assessment(
    project_id: UUID,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> AssessmentStartedOut:
    source_ip = request.client.host if request.client else None
    return service.start_assessment(db, user, project_id, source_ip=source_ip)


@router.get("/projects/{project_id}/similarity", response_model=AssessmentOut)
def get_similarity_assessment(
    project_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> AssessmentOut:
    return service.get_latest_assessment(db, user, project_id)


@router.put(
    "/similarity/matches/{match_id}/statement",
    status_code=status.HTTP_200_OK,
    response_class=Response,
)
def save_differentiation_statement(
    match_id: UUID,
    body: StatementUpdateIn,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip = request.client.host if request.client else None
    service.save_statement(db, user, match_id, body.text, source_ip=source_ip)
    return Response(status_code=status.HTTP_200_OK)
