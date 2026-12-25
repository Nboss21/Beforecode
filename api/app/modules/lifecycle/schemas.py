from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class PhaseRuleOut(BaseModel):
    label: str
    passed: bool


class PhaseOut(BaseModel):
    id: UUID
    order_no: int
    name: str
    objectives: str
    activities: str
    responsible_roles: list[str]
    approval: str
    depends_on: list[int]
    status: str
    progress: int
    rules: list[PhaseRuleOut]
    allowed_actions: list[str]
    submitted_at: datetime | None = None
    decision: str | None = None
    reason: str | None = None


class PhaseHistoryOut(BaseModel):
    id: UUID
    from_status: str
    to_status: str
    actor_id: UUID
    actor_name: str
    comment: str | None
    at: datetime


class PhaseDecisionIn(BaseModel):
    action: Literal["approve", "return", "waive"]
    reason: str | None = None


class ApprovalItemOut(BaseModel):
    phase_id: UUID
    project_id: UUID
    project_title: str
    order_no: int
    phase_name: str
    submitted_at: datetime | None
