import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.deps import CurrentUser
from app.core.errors import BadRequest, NotFound
from app.core.security import utc_now
from app.modules.projects.models import Project
from app.modules.similarity import repository as repo
from app.modules.similarity.models import (
    SimilarityAssessment,
    SimilarityMatch,
    StatementHistory,
)
from app.modules.similarity.schemas import (
    AssessmentOut,
    AssessmentStartedOut,
    HiddenMatchesOut,
    MatchedProjectOut,
    SentencePairOut,
    SimilarityMatchOut,
)

logger = logging.getLogger("beforecode.similarity")

MAX_CONCURRENT_JOBS = 3
_executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS, thread_name_prefix="sim")
_SPACE_RE = re.compile(r"\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_BAND_RANK = {"low": 1, "medium": 2, "high": 3}


def _normalize(text: str | None) -> str:
    if not text:
        return ""
    return _SPACE_RE.sub(" ", text).strip()


def _project_fields(project: Project) -> dict[str, str]:
    title = _normalize(project.title)
    abstract = _normalize(project.abstract)
    problem = _normalize(project.problem_statement)
    objectives = _normalize(project.objectives)
    description = _normalize(project.description)
    combined = " ".join(p for p in (title, abstract, problem, objectives, description) if p)
    return {
        "title": title,
        "abstract": abstract,
        "problem": problem,
        "objectives": objectives,
        "combined": combined,
    }


def _split_sentences(text: str) -> list[str]:
    parts = [_normalize(p) for p in _SENTENCE_SPLIT_RE.split(text)]
    return [p for p in parts if len(p) >= 8][:30]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _call_nlp_embed(texts: list[str]) -> tuple[list[list[float]], str]:
    with httpx.Client(base_url=settings.nlp_url, timeout=60.0) as client:
        resp = client.post("/embed", json={"texts": texts})
        resp.raise_for_status()
        data = resp.json()
        return data["vectors"], data["model_version"]


def _call_nlp_tfidf(query: str, corpus: list[str]) -> list[float]:
    if not corpus:
        return []
    with httpx.Client(base_url=settings.nlp_url, timeout=60.0) as client:
        resp = client.post("/tfidf", json={"query": query, "corpus": corpus})
        resp.raise_for_status()
        return resp.json()["scores"]


def _ensure_project_embeddings(
    db: Session, projects: list[Project]
) -> dict[tuple[UUID, str], list[float]]:
    """Load cached embeddings and compute missing ones via the NLP service."""
    field_names = ("title", "abstract", "problem", "objectives", "combined")
    existing = repo.get_project_embeddings(db, [p.id for p in projects])

    missing_items: list[tuple[UUID, str, str]] = []
    vectors: dict[tuple[UUID, str], list[float]] = {}
    for p in projects:
        p_fields = _project_fields(p)
        for fname in field_names:
            rec = existing.get((p.id, fname))
            if rec is not None:
                vectors[(p.id, fname)] = [float(x) for x in rec.vector]
            else:
                missing_items.append((p.id, fname, p_fields[fname] or p_fields["title"]))

    if missing_items:
        now = utc_now()
        batch_size = 128
        for idx in range(0, len(missing_items), batch_size):
            batch = missing_items[idx : idx + batch_size]
            vecs, model_version = _call_nlp_embed([item[2] for item in batch])
            for (pid, fname, _), vec in zip(batch, vecs, strict=True):
                vectors[(pid, fname)] = vec
                repo.upsert_project_embedding(db, pid, fname, vec, model_version, now)
        db.flush()

    return vectors


def _best_sentence_pairs(
    target_text: str, other_text: str
) -> list[dict]:
    s_target = _split_sentences(target_text)
    s_other = _split_sentences(other_text)
    if not s_target or not s_other:
        return []

    vecs, _ = _call_nlp_embed([*s_target, *s_other])
    v_target = vecs[: len(s_target)]
    v_other = vecs[len(s_target) :]

    candidates: list[tuple[float, str, str]] = []
    for i, vt in enumerate(v_target):
        for j, vo in enumerate(v_other):
            score = _cosine(vt, vo)
            if score >= 0.6:
                candidates.append((score, s_target[i], s_other[j]))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [
        {"yours": yours, "theirs": theirs, "score": round(score, 4)}
        for score, yours, theirs in candidates[:3]
    ]


def _run_assessment_job(assessment_id: UUID) -> None:
    """Background worker executing one similarity assessment."""
    try:
        with SessionLocal.begin() as db:
            assessment = repo.get_assessment_by_id(db, assessment_id)
            if assessment is None or assessment.status != "queued":
                return
            assessment.status = "running"
            project_id = assessment.project_id
            threshold = float(assessment.threshold)

        with SessionLocal.begin() as db:
            target = db.get(Project, project_id)
            if target is None:
                assessment = repo.get_assessment_by_id(db, assessment_id)
                if assessment:
                    assessment.status = "failed"
                    assessment.error = "Project not found"
                return

            others = repo.list_other_projects(db, project_id)
            if not others:
                assessment = repo.get_assessment_by_id(db, assessment_id)
                if assessment:
                    assessment.status = "done"
                return

            vectors = _ensure_project_embeddings(db, [target, *others])
            target_combined = _project_fields(target)["combined"]
            other_combined = [_project_fields(o)["combined"] for o in others]
            tfidf_scores = _call_nlp_tfidf(target_combined, other_combined)

            scored: list[tuple[float, float, float, Project, dict[str, float]]] = []
            for other, tfidf in zip(others, tfidf_scores, strict=True):
                emb = _cosine(
                    vectors.get((target.id, "combined"), []),
                    vectors.get((other.id, "combined"), []),
                )
                tfidf_clipped = max(0.0, min(1.0, float(tfidf)))
                combined = max(0.0, min(1.0, 0.7 * emb + 0.3 * tfidf_clipped))
                field_scores = {
                    "title": round(
                        _cosine(
                            vectors.get((target.id, "title"), []),
                            vectors.get((other.id, "title"), []),
                        ),
                        4,
                    ),
                    "problem": round(
                        _cosine(
                            vectors.get((target.id, "problem"), []),
                            vectors.get((other.id, "problem"), []),
                        ),
                        4,
                    ),
                    "objectives": round(
                        _cosine(
                            vectors.get((target.id, "objectives"), []),
                            vectors.get((other.id, "objectives"), []),
                        ),
                        4,
                    ),
                }
                scored.append((combined, emb, tfidf_clipped, other, field_scores))

            scored.sort(key=lambda item: item[0], reverse=True)
            flagged = [item for item in scored if item[0] >= threshold]
            kept = flagged[:10] if flagged else scored[:3]

            assessment = repo.get_assessment_by_id(db, assessment_id)
            if assessment is None:
                return

            for combined, emb, tfidf_val, other, field_scores in kept:
                pairs = _best_sentence_pairs(
                    target_combined, _project_fields(other)["combined"]
                )
                explanation = {
                    "fields": field_scores,
                    "pairs": pairs,
                }
                if not pairs:
                    explanation["note"] = "No sentence pairs exceeded 0.60 similarity."
                db.add(
                    SimilarityMatch(
                        assessment_id=assessment.id,
                        matched_project_id=other.id,
                        score_embedding=round(emb, 4),
                        score_tfidf=round(tfidf_val, 4),
                        score_combined=round(combined, 4),
                        explanation=explanation,
                    )
                )

            assessment.status = "done"
            assessment.model_version = "paraphrase-multilingual-MiniLM-L12-v2"
            assessment.error = None
    except Exception:
        logger.exception("Similarity assessment %s failed", assessment_id)
        try:
            with SessionLocal.begin() as db:
                assessment = repo.get_assessment_by_id(db, assessment_id)
                if assessment is not None and assessment.status != "done":
                    assessment.status = "failed"
                    assessment.error = (
                        "Similarity service is currently unavailable. Please retry."
                    )
        except Exception:
            logger.exception("Failed to mark assessment %s as failed", assessment_id)


def start_assessment(
    db: Session,
    user: CurrentUser,
    project_id: UUID,
    source_ip: str | None = None,
    *,
    dispatch_background: bool = True,
) -> AssessmentStartedOut:
    """Queue a similarity assessment for a project (owner only)."""
    from app.modules.projects.service import require_owner

    with db.begin():
        project = require_owner(db, user, project_id)
        assessment = SimilarityAssessment(
            project_id=project.id,
            status="queued",
            threshold=settings.similarity_threshold,
            run_at=utc_now(),
        )
        db.add(assessment)
        db.flush()
        assessment_id = assessment.id
        record_audit(
            db,
            actor_id=user.id,
            action="similarity.start",
            target_type="similarity_assessment",
            target_id=assessment_id,
            source_ip=source_ip,
        )

    if dispatch_background:
        _executor.submit(_run_assessment_job, assessment_id)

    return AssessmentStartedOut(id=assessment_id, status="queued")


def _band_for_score(score: float, threshold: float) -> str:
    if score >= threshold:
        return "high"
    if score >= 0.5:
        return "medium"
    return "low"


def get_latest_assessment(
    db: Session, user: CurrentUser, project_id: UUID
) -> AssessmentOut:
    """Return latest similarity assessment with private-match redaction."""
    from app.modules.projects.service import (
        can_view_project,
        require_member_or_supervisor,
    )

    project = require_member_or_supervisor(db, user, project_id)
    assessment = repo.get_latest_assessment(db, project.id)
    if assessment is None:
        return AssessmentOut(
            status="never_run",
            threshold=settings.similarity_threshold,
        )

    matches_out: list[SimilarityMatchOut] = []
    hidden_count = 0
    highest_band: str | None = None

    for match, matched_project in repo.list_matches_with_projects(db, assessment.id):
        if not can_view_project(db, user, matched_project):
            hidden_count += 1
            band = _band_for_score(float(match.score_combined), float(assessment.threshold))
            if highest_band is None or _BAND_RANK[band] > _BAND_RANK[highest_band]:
                highest_band = band
            continue

        explanation = match.explanation or {}
        pairs = [
            SentencePairOut(**p)
            for p in explanation.get("pairs", [])
            if isinstance(p, dict)
        ]
        matches_out.append(
            SimilarityMatchOut(
                id=match.id,
                project=MatchedProjectOut(
                    id=matched_project.id,
                    title=matched_project.title,
                ),
                score=round(float(match.score_combined), 4),
                embedding=round(float(match.score_embedding), 4),
                tfidf=round(float(match.score_tfidf), 4),
                high_overlap=float(match.score_combined) >= float(assessment.threshold),
                fields=explanation.get("fields", {}),
                pairs=pairs,
                statement=match.statement,
                statement_updated_at=repo.get_latest_statement_time(db, match.id),
            )
        )

    return AssessmentOut(
        id=assessment.id,
        status=assessment.status,
        threshold=float(assessment.threshold),
        matches=matches_out,
        hidden=HiddenMatchesOut(count=hidden_count, band=highest_band),
        error=assessment.error,
        run_at=assessment.run_at,
    )


def save_statement(
    db: Session,
    user: CurrentUser,
    match_id: UUID,
    text: str,
    source_ip: str | None = None,
) -> None:
    """Save a differentiation statement and append to statement_history (owner only)."""
    clean_text = text.strip()
    if not clean_text:
        raise BadRequest("Statement cannot be empty", fields={"text": "Statement is required"})

    from app.modules.projects.service import require_owner

    with db.begin():
        found = repo.get_match_with_assessment(db, match_id)
        if found is None:
            raise NotFound()
        match, assessment = found
        require_owner(db, user, assessment.project_id)

        match.statement = clean_text
        db.add(
            StatementHistory(
                match_id=match.id,
                text=clean_text,
                author_id=user.id,
                created_at=utc_now(),
            )
        )
        record_audit(
            db,
            actor_id=user.id,
            action="similarity.statement.save",
            target_type="similarity_match",
            target_id=match.id,
            source_ip=source_ip,
        )


def requeue_unfinished_assessments(*, dispatch_background: bool = True) -> int:
    """Reset assessments left in 'running' on startup back to 'queued' and re-queue them."""
    queued_ids: list[UUID] = []
    with SessionLocal.begin() as db:
        for running in repo.list_unfinished_running_assessments(db):
            running.status = "queued"
        db.flush()
        queued_ids = [a.id for a in repo.list_queued_assessments(db)]

    if dispatch_background:
        for aid in queued_ids:
            _executor.submit(_run_assessment_job, aid)
    return len(queued_ids)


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
    try:
        with SessionLocal.begin() as db:
            project = db.get(Project, project_id)
            if project is not None:
                _ensure_project_embeddings(db, [project])
    except Exception:
        logger.debug("Best-effort embedding update skipped for project %s", project_id)
