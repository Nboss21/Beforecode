import hashlib
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import iso, sha256_hex, utc_now
from app.modules.provenance.models import ProvenanceRecord


def genesis(project_id: UUID) -> str:
    """Compute the genesis hash for a project's provenance/document chain."""
    return sha256_hex(f"beforecode:{project_id}".encode("utf-8"))


def canonical_bytes(data: object) -> bytes:
    """Serialize data to deterministic canonical UTF-8 JSON bytes."""
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def record_hash(content: bytes, prev: bytes, at: str, author: str) -> str:
    """Compute length-prefixed SHA-256 hash for a chain record."""
    h = hashlib.sha256()
    for part in (content, prev, at.encode("utf-8"), author.encode("utf-8")):
        h.update(len(part).to_bytes(8, "big"))
        h.update(part)
    return h.hexdigest()


def append_record(
    db: Session,
    project_id: UUID,
    event: str,
    payload_data: dict,
    actor_id: UUID,
) -> ProvenanceRecord:
    """Append a hash-chained provenance record for a project inside the active transaction."""
    last = db.scalars(
        select(ProvenanceRecord)
        .where(ProvenanceRecord.project_id == project_id)
        .order_by(ProvenanceRecord.created_at.desc())
        .limit(1)
    ).first()

    payload = canonical_bytes(payload_data)
    prev = last.record_hash if last else genesis(project_id)
    now = utc_now()
    rec = ProvenanceRecord(
        project_id=project_id,
        event=event,
        payload=payload,
        content_hash=sha256_hex(payload),
        prev_hash=prev,
        record_hash=record_hash(payload, prev.encode("utf-8"), iso(now), str(actor_id)),
        actor_id=actor_id,
        created_at=now,
    )
    db.add(rec)
    return rec
