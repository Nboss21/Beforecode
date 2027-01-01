from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.projects.models import Project
from app.modules.similarity.models import (
    ProjectEmbedding,
    SimilarityAssessment,
    SimilarityMatch,
    StatementHistory,
)


def get_latest_assessment(
    db: Session, project_id: UUID
) -> SimilarityAssessment | None:
    return db.scalars(
        select(SimilarityAssessment)
        .where(SimilarityAssessment.project_id == project_id)
        .order_by(SimilarityAssessment.run_at.desc())
        .limit(1)
    ).first()


def get_assessment_by_id(
    db: Session, assessment_id: UUID
) -> SimilarityAssessment | None:
    return db.get(SimilarityAssessment, assessment_id)


def list_unfinished_running_assessments(db: Session) -> list[SimilarityAssessment]:
    return list(
        db.scalars(
            select(SimilarityAssessment)
            .where(SimilarityAssessment.status == "running")
            .order_by(SimilarityAssessment.run_at.asc())
        ).all()
    )


def list_queued_assessments(db: Session) -> list[SimilarityAssessment]:
    return list(
        db.scalars(
            select(SimilarityAssessment)
            .where(SimilarityAssessment.status == "queued")
            .order_by(SimilarityAssessment.run_at.asc())
        ).all()
    )


def count_running_assessments(db: Session) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(SimilarityAssessment)
            .where(SimilarityAssessment.status == "running")
        )
        or 0
    )


def list_matches_with_projects(
    db: Session, assessment_id: UUID
) -> list[tuple[SimilarityMatch, Project]]:
    rows = db.execute(
        select(SimilarityMatch, Project)
        .join(Project, Project.id == SimilarityMatch.matched_project_id)
        .where(SimilarityMatch.assessment_id == assessment_id)
        .order_by(SimilarityMatch.score_combined.desc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def get_match_with_assessment(
    db: Session, match_id: UUID
) -> tuple[SimilarityMatch, SimilarityAssessment] | None:
    row = db.execute(
        select(SimilarityMatch, SimilarityAssessment)
        .join(
            SimilarityAssessment,
            SimilarityAssessment.id == SimilarityMatch.assessment_id,
        )
        .where(SimilarityMatch.id == match_id)
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def get_latest_statement_time(db: Session, match_id: UUID) -> datetime | None:
    return db.scalar(
        select(StatementHistory.created_at)
        .where(StatementHistory.match_id == match_id)
        .order_by(StatementHistory.created_at.desc())
        .limit(1)
    )


def list_other_projects(db: Session, project_id: UUID) -> list[Project]:
    return list(
        db.scalars(select(Project).where(Project.id != project_id)).all()
    )


def get_project_embeddings(
    db: Session, project_ids: list[UUID]
) -> dict[tuple[UUID, str], ProjectEmbedding]:
    if not project_ids:
        return {}
    rows = db.scalars(
        select(ProjectEmbedding).where(ProjectEmbedding.project_id.in_(project_ids))
    ).all()
    return {(r.project_id, r.field): r for r in rows}


def upsert_project_embedding(
    db: Session,
    project_id: UUID,
    field: str,
    vector: list[float],
    model_version: str,
    updated_at: datetime,
) -> None:
    existing = db.get(ProjectEmbedding, (project_id, field))
    if existing is None:
        db.add(
            ProjectEmbedding(
                project_id=project_id,
                field=field,
                vector=vector,
                model_version=model_version,
                updated_at=updated_at,
            )
        )
    else:
        existing.vector = vector
        existing.model_version = model_version
        existing.updated_at = updated_at
