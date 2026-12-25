from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import iso, sha256_hex, utc_now
from app.modules.documents.models import Document, DocumentSection, DocumentVersion
from app.modules.provenance.service import canonical_bytes, genesis, record_hash


def get_section_status(db: Session, project_id: UUID, doc_type: str) -> dict:
    """Return existence and current section bodies for the latest document of a given type."""
    doc = db.scalars(
        select(Document)
        .where(Document.project_id == project_id, Document.type == doc_type)
        .order_by(Document.created_at.desc())
        .limit(1)
    ).first()
    if doc is None:
        return {"exists": False, "sections": {}}

    rows = db.scalars(
        select(DocumentSection)
        .where(DocumentSection.document_id == doc.id)
        .order_by(DocumentSection.order_no.asc())
    ).all()
    return {
        "exists": True,
        "document_id": doc.id,
        "sections": {row.key: row.body for row in rows},
    }


def snapshot_required_documents(
    db: Session, project_id: UUID, doc_types: list[str], actor_id: UUID
) -> None:
    """Save a fixed version snapshot for each required document type on phase submission."""
    if not doc_types:
        return

    for doc_type in set(doc_types):
        doc = db.scalars(
            select(Document)
            .where(Document.project_id == project_id, Document.type == doc_type)
            .order_by(Document.created_at.desc())
            .limit(1)
            .with_for_update()
        ).first()
        if doc is None:
            continue

        sections = db.scalars(
            select(DocumentSection)
            .where(DocumentSection.document_id == doc.id)
            .order_by(DocumentSection.order_no.asc())
        ).all()
        section_map = [
            {"key": s.key, "title": s.title, "body": s.body} for s in sections
        ]
        content = canonical_bytes(section_map)
        content_hash = sha256_hex(content)

        last = db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == doc.id)
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        ).first()
        if last is not None and last.content_hash == content_hash:
            continue

        prev = last.record_hash if last else genesis(doc.project_id)
        now = utc_now()
        version_no = (last.version_no + 1) if last else 1
        version = DocumentVersion(
            document_id=doc.id,
            version_no=version_no,
            content=content,
            content_hash=content_hash,
            prev_hash=prev,
            record_hash=record_hash(
                content, prev.encode("utf-8"), iso(now), str(actor_id)
            ),
            author_id=actor_id,
            created_at=now,
        )
        db.add(version)
