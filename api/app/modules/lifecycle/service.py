from collections.abc import Callable
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.deps import CurrentUser
from app.core.errors import BadRequest, Conflict, Forbidden, NotFound
from app.core.security import utc_now
from app.modules.documents.service import get_section_status, snapshot_required_documents
from app.modules.lifecycle import repository as repo
from app.modules.lifecycle.models import PhaseHistory, PhaseInstance, TemplatePhase
from app.modules.lifecycle.schemas import (
    ApprovalItemOut,
    PhaseHistoryOut,
    PhaseOut,
    PhaseRuleOut,
)
from app.modules.projects.models import Project
from app.modules.projects.repository import get_active_member
from app.modules.projects.service import (
    get_visible_project,
    is_assigned_supervisor,
    require_member_or_supervisor,
    require_owner,
)
from app.modules.similarity.service import is_assessment_complete

RuleResult = tuple[bool, str]


def _eval_document_exists(db: Session, project: Project, rule: dict) -> RuleResult:
    doc_type = rule["doc"]
    status = get_section_status(db, project.id, doc_type)
    label = f"Document '{doc_type}' exists"
    return bool(status["exists"]), label


def _eval_sections_filled(db: Session, project: Project, rule: dict) -> RuleResult:
    doc_type = rule["doc"]
    required_sections: list[str] = rule.get("sections", [])
    status = get_section_status(db, project.id, doc_type)
    if not status["exists"]:
        return False, f"Fill sections in '{doc_type}': {', '.join(required_sections)}"
    sections = status["sections"]
    missing = [s for s in required_sections if not (sections.get(s) or "").strip()]
    if missing:
        return False, f"Missing section(s) in '{doc_type}': {', '.join(missing)}"
    return True, f"Sections filled in '{doc_type}': {', '.join(required_sections)}"


def _eval_min_words(db: Session, project: Project, rule: dict) -> RuleResult:
    doc_type = rule["doc"]
    section_key = rule["section"]
    min_count = int(rule["value"])
    status = get_section_status(db, project.id, doc_type)
    body = status["sections"].get(section_key, "") if status["exists"] else ""
    words = len(body.split())
    label = f"'{section_key}' has at least {min_count} words ({words}/{min_count})"
    return words >= min_count, label


def _eval_assessment_complete(db: Session, project: Project, rule: dict) -> RuleResult:
    ok, reason = is_assessment_complete(db, project.id)
    if ok:
        return True, "Similarity assessment complete and statements saved"
    return False, reason or "Similarity assessment incomplete"


def _eval_phase_approved(db: Session, project: Project, rule: dict) -> RuleResult:
    target_order = int(rule["phase"])
    phases = repo.list_project_phases(db, project.id)
    for pi, tp in phases:
        if tp.order_no == target_order:
            ok = pi.status in ("approved", "waived")
            return ok, f"Phase {target_order} ({tp.name}) approved or waived"
    return False, f"Phase {target_order} approved or waived"


def _eval_supervisor_assigned(db: Session, project: Project, rule: dict) -> RuleResult:
    ok = project.supervisor_id is not None
    return ok, "Supervisor assigned to project"


EVALUATORS: dict[str, Callable[[Session, Project, dict], RuleResult]] = {
    "document_exists": _eval_document_exists,
    "sections_filled": _eval_sections_filled,
    "min_words": _eval_min_words,
    "assessment_complete": _eval_assessment_complete,
    "phase_approved": _eval_phase_approved,
    "supervisor_assigned": _eval_supervisor_assigned,
}


def evaluate_rules(
    db: Session, project: Project, template_phase: TemplatePhase
) -> list[PhaseRuleOut]:
    results: list[PhaseRuleOut] = []
    for rule in template_phase.rules or []:
        evaluator = EVALUATORS.get(rule.get("type", ""))
        if evaluator is None:
            continue
        passed, label = evaluator(db, project, rule)
        results.append(PhaseRuleOut(label=label, passed=passed))
    return results


def _phase_progress(status: str, rules: list[PhaseRuleOut]) -> int:
    if status in ("approved", "waived"):
        return 100
    if not rules:
        return 100 if status == "submitted" else 0
    passed_count = sum(1 for r in rules if r.passed)
    return int((passed_count / len(rules)) * 100)


def _phase_allowed_actions(
    db: Session,
    user: CurrentUser,
    project: Project,
    pi: PhaseInstance,
    rules: list[PhaseRuleOut],
) -> list[str]:
    actions: list[str] = []
    member = get_active_member(db, project.id, user.id)
    is_owner = member is not None and member.project_role == "owner"
    is_assigned_sup = is_assigned_supervisor(user, project)

    if is_owner and pi.status == "open" and all(r.passed for r in rules):
        actions.append("submit")
    if is_assigned_sup:
        if pi.status == "submitted":
            actions.extend(["approve", "return", "waive"])
        elif pi.status == "open":
            actions.append("waive")
    return actions


def _to_phase_out(
    db: Session,
    user: CurrentUser,
    project: Project,
    pi: PhaseInstance,
    tp: TemplatePhase,
) -> PhaseOut:
    rules = evaluate_rules(db, project, tp)
    return PhaseOut(
        id=pi.id,
        order_no=tp.order_no,
        name=tp.name,
        objectives=tp.objectives,
        activities=tp.activities,
        responsible_roles=tp.responsible_roles,
        approval=tp.approval,
        depends_on=tp.depends_on,
        status=pi.status,
        progress=_phase_progress(pi.status, rules),
        rules=rules,
        allowed_actions=_phase_allowed_actions(db, user, project, pi, rules),
        submitted_at=pi.submitted_at,
        decision=pi.decision,
        reason=pi.reason,
    )


def get_project_lifecycle(
    db: Session, user: CurrentUser, project_id: UUID
) -> list[PhaseOut]:
    project = require_member_or_supervisor(db, user, project_id)
    rows = repo.list_project_phases(db, project.id)
    return [_to_phase_out(db, user, project, pi, tp) for pi, tp in rows]


def get_phase_history(
    db: Session, user: CurrentUser, phase_id: UUID
) -> list[PhaseHistoryOut]:
    found = repo.get_phase_with_template(db, phase_id)
    if found is None:
        raise NotFound()
    pi, _ = found
    require_member_or_supervisor(db, user, pi.project_id)

    rows = repo.list_phase_history(db, pi.id)
    return [
        PhaseHistoryOut(
            id=h.id,
            from_status=h.from_status,
            to_status=h.to_status,
            actor_id=h.actor_id,
            actor_name=full_name,
            comment=h.comment,
            at=h.at,
        )
        for h, full_name in rows
    ]


def _open_dependants(
    db: Session, project_id: UUID, actor_id: UUID
) -> None:
    """Open any locked phases whose dependencies are all approved or waived."""
    phases = repo.list_project_phases(db, project_id)
    status_by_order = {tp.order_no: pi.status for pi, tp in phases}
    now = utc_now()
    for pi, tp in phases:
        if pi.status != "locked":
            continue
        if all(status_by_order.get(dep) in ("approved", "waived") for dep in tp.depends_on):
            pi.status = "open"
            db.add(
                PhaseHistory(
                    phase_instance_id=pi.id,
                    from_status="locked",
                    to_status="open",
                    actor_id=actor_id,
                    comment="Dependencies satisfied",
                    at=now,
                )
            )


def submit_phase(
    db: Session,
    user: CurrentUser,
    phase_id: UUID,
    source_ip: str | None = None,
) -> PhaseOut:
    with db.begin():
        found = repo.get_phase_with_template(db, phase_id)
        if found is None:
            raise NotFound()
        pi, tp = found
        project = require_owner(db, user, pi.project_id)

        if pi.status == "locked":
            phases = repo.list_project_phases(db, project.id)
            status_by_order = {t.order_no: p.status for p, t in phases}
            blocking = [
                str(dep)
                for dep in tp.depends_on
                if status_by_order.get(dep) not in ("approved", "waived")
            ]
            if blocking:
                raise Conflict(f"Finish phase {', '.join(blocking)} first.")
            raise Conflict("Phase is locked")

        if pi.status != "open":
            raise Conflict(f"Phase is currently '{pi.status}' and cannot be submitted")

        rules = evaluate_rules(db, project, tp)
        failed = [r.label for r in rules if not r.passed]
        if failed:
            raise Conflict(f"Cannot submit phase: {'; '.join(failed)}")

        required_docs = [
            r["doc"] for r in (tp.rules or []) if isinstance(r, dict) and "doc" in r
        ]
        snapshot_required_documents(db, project.id, required_docs, user.id)

        now = utc_now()
        pi.status = "submitted"
        pi.submitted_at = now
        db.add(
            PhaseHistory(
                phase_instance_id=pi.id,
                from_status="open",
                to_status="submitted",
                actor_id=user.id,
                at=now,
            )
        )

        if tp.approval == "none":
            pi.status = "approved"
            pi.decision = "auto_approved"
            db.add(
                PhaseHistory(
                    phase_instance_id=pi.id,
                    from_status="submitted",
                    to_status="approved",
                    actor_id=user.id,
                    comment="No supervisor approval required",
                    at=now,
                )
            )
            _open_dependants(db, project.id, user.id)

        record_audit(
            db,
            actor_id=user.id,
            action="phase.submit",
            target_type="phase_instance",
            target_id=pi.id,
            source_ip=source_ip,
        )

    return _to_phase_out(db, user, project, pi, tp)


def decide_phase(
    db: Session,
    user: CurrentUser,
    phase_id: UUID,
    action: str,
    reason: str | None,
    source_ip: str | None = None,
) -> PhaseOut:
    clean_reason = reason.strip() if reason else None
    if action in ("return", "waive") and not clean_reason:
        raise BadRequest(
            "Reason is required for return and waive",
            fields={"reason": "Reason is required"},
        )

    with db.begin():
        found = repo.get_phase_with_template(db, phase_id)
        if found is None:
            raise NotFound()
        pi, tp = found
        project = get_visible_project(db, user, pi.project_id)

        if not is_assigned_supervisor(user, project):
            raise Forbidden("Only the assigned supervisor can decide this phase")

        now = utc_now()
        from_status = pi.status

        if action == "approve":
            if pi.status != "submitted":
                raise Conflict("Only a submitted phase can be approved")
            pi.status = "approved"
        elif action == "return":
            if pi.status != "submitted":
                raise Conflict("Only a submitted phase can be returned")
            pi.status = "open"
        elif action == "waive":
            if pi.status not in ("open", "submitted"):
                raise Conflict("Only an open or submitted phase can be waived")
            pi.status = "waived"
        else:
            raise BadRequest("Invalid decision action", fields={"action": "Invalid action"})

        pi.decided_by = user.id
        pi.decision = action
        pi.reason = clean_reason

        db.add(
            PhaseHistory(
                phase_instance_id=pi.id,
                from_status=from_status,
                to_status=pi.status,
                actor_id=user.id,
                comment=clean_reason,
                at=now,
            )
        )

        if pi.status in ("approved", "waived"):
            _open_dependants(db, project.id, user.id)

        record_audit(
            db,
            actor_id=user.id,
            action=f"phase.{action}",
            target_type="phase_instance",
            target_id=pi.id,
            source_ip=source_ip,
        )

    return _to_phase_out(db, user, project, pi, tp)


def list_approvals(db: Session, user: CurrentUser) -> list[ApprovalItemOut]:
    if not user.has_role("supervisor"):
        raise Forbidden("Supervisor role required")
    rows = repo.list_supervisor_approvals(db, user.id)
    return [
        ApprovalItemOut(
            phase_id=pi.id,
            project_id=project.id,
            project_title=project.title,
            order_no=tp.order_no,
            phase_name=tp.name,
            submitted_at=pi.submitted_at,
        )
        for pi, tp, project in rows
    ]
