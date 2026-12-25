import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, REAL, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

job_status_enum = Enum("queued", "running", "done", "failed", name="job_status", create_type=False)


class ProjectEmbedding(Base):
    __tablename__ = "project_embeddings"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    field: Mapped[str] = mapped_column(Text, primary_key=True)
    vector: Mapped[list[float]] = mapped_column(ARRAY(REAL), nullable=False)
    model_version: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SimilarityAssessment(Base):
    __tablename__ = "similarity_assessments"
    __table_args__ = (
        Index("assessments_project_idx", "project_id", text("run_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(job_status_enum, nullable=False, server_default="queued")
    model_version: Mapped[str | None] = mapped_column(Text)
    threshold: Mapped[float] = mapped_column(Float(precision=24), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SimilarityMatch(Base):
    __tablename__ = "similarity_matches"
    __table_args__ = (
        CheckConstraint("score_embedding BETWEEN 0 AND 1", name="ck_score_embedding_range"),
        CheckConstraint("score_tfidf BETWEEN 0 AND 1", name="ck_score_tfidf_range"),
        CheckConstraint("score_combined BETWEEN 0 AND 1", name="ck_score_combined_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("similarity_assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    matched_project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False
    )
    score_embedding: Mapped[float] = mapped_column(Float(precision=24), nullable=False)
    score_tfidf: Mapped[float] = mapped_column(Float(precision=24), nullable=False)
    score_combined: Mapped[float] = mapped_column(Float(precision=24), nullable=False)
    explanation: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    statement: Mapped[str | None] = mapped_column(Text)


class StatementHistory(Base):
    __tablename__ = "statement_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("similarity_matches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
