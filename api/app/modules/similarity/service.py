import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.similarity.models import SimilarityAssessment, SimilarityMatch

logger = logging.getLogger("beforecode.similarity")


def is_assessment_complete(db: Session, project_id: UUID) -> tuple[bool, str | None]:
    """Check whether the project has a completed assessment and statements for all high matches."""
    assessment = db.scalars(
        select(SimilarityAssessment)
        .where(SimilarityAssessment.project_id == project_id)
        .order_by(SimilarityAssessment.run_at.desc())
        .limit(1)
    ).first()
    if assessment is None or assessment.status != "done":
        return False, "Similarity assessment must be completed"

    high_matches = db.scalars(
        select(SimilarityMatch).where(
            SimilarityMatch.assessment_id == assessment.id,
            SimilarityMatch.score_combined >= assessment.threshold,
        )
    ).all()
    missing = sum(1 for m in high_matches if not (m.statement and m.statement.strip()))
    if missing > 0:
        return False, f"Statement required for {missing} high-overlap match(es)"
    return True, None


def trigger_project_embedding(project_id: UUID) -> None:
    """Best-effort post-commit hook; NLP outages must never block project registration or edits."""
    logger.debug("Embedding trigger queued for project %s", project_id)
