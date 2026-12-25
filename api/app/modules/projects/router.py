from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import CurrentUser, current_user, require_affiliated
from app.modules.projects import service
from app.modules.projects.schemas import (
    HistoryEntryOut,
    InvitationCreate,
    InvitationOut,
    ProjectCategory,
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectSort,
    ProjectState,
    ProjectUpdate,
)

router = APIRouter(tags=["projects"])


@router.get("/projects", response_model=ProjectPage)
def search_projects(
    q: str | None = Query(default=None),
    state: ProjectState | None = Query(default=None),
    category: ProjectCategory | None = Query(default=None),
    technology: str | None = Query(default=None),
    year: int | None = Query(default=None, ge=2000, le=2100),
    department: str | None = Query(default=None),
    mine: bool | None = Query(default=None),
    sort: ProjectSort = Query(default="newest"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProjectPage:
    return service.search_projects(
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


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate,
    request: Request,
    user: CurrentUser = Depends(require_affiliated),
    db: Session = Depends(get_db),
) -> ProjectOut:
    source_ip = request.client.host if request.client else None
    return service.create_project(db, user, body, source_ip=source_ip)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    return service.get_project_detail(db, user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: UUID,
    body: ProjectUpdate,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProjectOut:
    source_ip = request.client.host if request.client else None
    return service.update_project(db, user, project_id, body, source_ip=source_ip)


@router.post(
    "/projects/{project_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    response_class=Response,
)
def invite_contributor(
    project_id: UUID,
    body: InvitationCreate,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip = request.client.host if request.client else None
    service.invite_contributor(db, user, project_id, body.email, source_ip=source_ip)
    return Response(status_code=status.HTTP_201_CREATED)


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[InvitationOut]:
    return service.list_my_invitations(db, user)


@router.post("/invitations/{invitation_id}/accept", response_class=Response)
def accept_invitation(
    invitation_id: UUID,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip = request.client.host if request.client else None
    service.accept_invitation(db, user, invitation_id, source_ip=source_ip)
    return Response(status_code=status.HTTP_200_OK)


@router.post("/invitations/{invitation_id}/decline", response_class=Response)
def decline_invitation(
    invitation_id: UUID,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip = request.client.host if request.client else None
    service.decline_invitation(db, user, invitation_id, source_ip=source_ip)
    return Response(status_code=status.HTTP_200_OK)


@router.delete(
    "/projects/{project_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def remove_member(
    project_id: UUID,
    user_id: UUID,
    request: Request,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    source_ip = request.client.host if request.client else None
    service.remove_member(db, user, project_id, user_id, source_ip=source_ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/history", response_model=list[HistoryEntryOut])
def get_project_history(
    project_id: UUID,
    user: CurrentUser = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[HistoryEntryOut]:
    return service.get_project_history(db, user, project_id)
