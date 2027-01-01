from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AssessmentStartedOut(BaseModel):
    id: UUID
    status: str


class MatchedProjectOut(BaseModel):
    id: UUID
    title: str


class SentencePairOut(BaseModel):
    yours: str
    theirs: str
    score: float


class SimilarityMatchOut(BaseModel):
    id: UUID
    project: MatchedProjectOut
    score: float
    embedding: float
    tfidf: float
    high_overlap: bool
    fields: dict[str, float]
    pairs: list[SentencePairOut]
    statement: str | None = None
    statement_updated_at: datetime | None = None


class HiddenMatchesOut(BaseModel):
    count: int
    band: str | None = None


class AssessmentOut(BaseModel):
    id: UUID | None = None
    status: str
    threshold: float
    label: str = "Advisory similarity indication"
    matches: list[SimilarityMatchOut] = []
    hidden: HiddenMatchesOut = HiddenMatchesOut(count=0, band=None)
    error: str | None = None
    run_at: datetime | None = None


class StatementUpdateIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
