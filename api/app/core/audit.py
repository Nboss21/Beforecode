import ipaddress
import json
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.modules.provenance.models import AuditLog

logger = logging.getLogger("beforecode.audit")


def _valid_ip(ip_str: str | None) -> str | None:
    if not ip_str:
        return None
    try:
        return str(ipaddress.ip_address(ip_str))
    except ValueError:
        return None


def record_audit(
    db: Session,
    actor_id: UUID | None,
    action: str,
    target_type: str | None = None,
    target_id: UUID | None = None,
    source_ip: str | None = None,
    correlation_id: str | None = None,
) -> None:
    """Write an append-only audit_log row and emit a structured JSON log."""
    now = utc_now()
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        source_ip=_valid_ip(source_ip),
        created_at=now,
    )
    db.add(entry)
    logger.info(
        json.dumps(
            {
                "event": "audit",
                "action": action,
                "actor_id": str(actor_id) if actor_id else None,
                "target_type": target_type,
                "target_id": str(target_id) if target_id else None,
                "correlation_id": correlation_id,
                "at": now.isoformat(),
            }
        )
    )
