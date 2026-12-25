from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

ProjectCategory = Literal["web_mobile", "ai_ml", "embedded_iot", "research"]
ProjectVisibility = Literal["private", "team_supervisor", "astu_internal", "public_abstract"]
ProjectState = Literal["proposed", "ongoing", "completed", "archived"]
ProjectSort = Literal["newest", "title"]


class ProjectCreate(BaseModel):
    title: str = Field(min_length=5, max_length=150)
    abstract: str = Field(min_length=1, max_length=5000)
    problem_statement: str = Field(min_length=1)
    objectives: str = Field(min_length=1)
    description: str | None = None
    category: ProjectCategory
    keywords: list[str] = Field(min_length=1)
    technologies: list[str] = Field(min_length=1)
    academic_year: int = Field(ge=2000, le=2100)
    visibility: ProjectVisibility


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=150)
    abstract: str | None = Field(default=None, min_length=1, max_length=5000)
    problem_statement: str | None = Field(default=None, min_length=1)
    objectives: str | None = Field(default=None, min_length=1)
    description: str | None = None
    category: ProjectCategory | None = None
    keywords: list[str] | None = Field(default=None, min_length=1)
    technologies: list[str] | None = Field(default=None, min_length=1)
    academic_year: int | None = Field(default=None, ge=2000, le=2100)
    visibility: ProjectVisibility | None = None
    state: ProjectState | None = None


class ProjectMemberOut(BaseModel):
    user_id: UUID
    full_name: str
    project_role: str
    joined_at: datetime


class ProjectOut(BaseModel):
    id: UUID
    title: str
    abstract: str
    problem_statement: str
    objectives: str
    description: str | None
    category: str
    keywords: list[str]
    technologies: list[str]
    academic_year: int
    state: str
    visibility: str
    supervisor_id: UUID | None
    created_at: datetime
    updated_at: datetime
    members: list[ProjectMemberOut] = []
    allowed_actions: list[str] = []


class ProjectSummaryOut(BaseModel):
    id: UUID
    title: str
    abstract: str
    category: str
    keywords: list[str]
    technologies: list[str]
    academic_year: int
    state: str
    visibility: str
    created_at: datetime


class ProjectPage(BaseModel):
    items: list[ProjectSummaryOut]
    page: int
    page_size: int
    total: int


class InvitationCreate(BaseModel):
    email: EmailStr


class InvitationOut(BaseModel):
    id: UUID
    project_id: UUID
    project_title: str
    email: str
    status: str
    invited_by: UUID
    expires_at: datetime


class HistoryEntryOut(BaseModel):
    id: UUID
    event: str
    actor_id: UUID
    actor_name: str
    at: datetime
    details: dict | None = None
