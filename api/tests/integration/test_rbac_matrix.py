import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.deps import CurrentUser
from app.core.security import utc_now
from app.modules.documents.models import Document, DocumentSection
from app.modules.identity import repository as identity_repo
from app.modules.lifecycle.models import PhaseInstance, TemplatePhase
from app.modules.lifecycle.service import _phase_allowed_actions, evaluate_rules
from app.modules.projects.models import Project, ProjectMember
from app.modules.similarity.models import SimilarityAssessment


def _project_payload(title: str, visibility: str) -> dict:
    return {
        "title": title,
        "abstract": f"Abstract for {title}.",
        "problem_statement": "Problem statement.",
        "objectives": "Clear project objectives.",
        "category": "web_mobile",
        "keywords": ["rbac", "matrix", "campus"],
        "technologies": ["FastAPI", "PostgreSQL"],
        "academic_year": 2026,
        "visibility": visibility,
    }


def _create_project_with_team(
    client,
    tokens,
    seeded_users,
    *,
    title: str = "RBAC Matrix Project",
    visibility: str = "team_supervisor",
    submit_phase_two: bool = False,
) -> dict:
    resp = client.post(
        "/api/v1/projects",
        json=_project_payload(title, visibility),
        headers=tokens["owner"],
    )
    assert resp.status_code == 201
    project_id = resp.json()["id"]

    with SessionLocal.begin() as db:
        project = db.get(Project, project_id)
        assert project is not None
        project.supervisor_id = seeded_users["sup"].id
        db.add(
            ProjectMember(
                project_id=project_id,
                user_id=seeded_users["contrib"].id,
                project_role="contributor",
                joined_at=utc_now(),
            )
        )

    phases = client.get(f"/api/v1/projects/{project_id}/lifecycle", headers=tokens["owner"]).json()
    p1_id = phases[0]["id"]
    p2_id = phases[1]["id"]

    if submit_phase_two:
        with SessionLocal.begin() as db:
            doc = Document(project_id=project_id, type="idea", title="Idea Document")
            db.add(doc)
            db.flush()
            db.add(
                DocumentSection(
                    document_id=doc.id,
                    key="idea_statement",
                    order_no=1,
                    title="Idea statement",
                    body=" ".join(["beforecode"] * 160),
                )
            )
            db.add(
                DocumentSection(
                    document_id=doc.id,
                    key="stakeholders",
                    order_no=2,
                    title="Stakeholders",
                    body="Students and faculty.",
                )
            )
            db.add(SimilarityAssessment(project_id=project_id, status="done", threshold=0.75))

        sub1 = client.post(f"/api/v1/phases/{p1_id}/submit", headers=tokens["owner"])
        assert sub1.status_code == 200
        sub2 = client.post(f"/api/v1/phases/{p2_id}/submit", headers=tokens["owner"])
        assert sub2.status_code == 200
        assert sub2.json()["status"] == "submitted"

    return {"project_id": project_id, "p1_id": p1_id, "p2_id": p2_id}


def _revoke_supervisor_role(user_id) -> None:
    with SessionLocal() as db:
        with db.begin():
            assignment = identity_repo.get_active_role_assignment(
                db, user_id, "supervisor", for_update=True
            )
            assert assignment is not None
            identity_repo.revoke_role_assignment(db, assignment, utc_now())


def _route_exists(client, path: str) -> bool:
    return any(getattr(route, "path", None) == path for route in client.app.routes)


def test_unauthenticated_requests_return_401(client, tokens, seeded_users):
    ctx = _create_project_with_team(client, tokens, seeded_users, visibility="public_abstract")
    pid, p1_id = ctx["project_id"], ctx["p1_id"]
    contrib_id = seeded_users["contrib"].id

    calls = [
        ("GET", "/api/v1/projects", None),
        ("POST", "/api/v1/projects", _project_payload("Unauth Project", "public_abstract")),
        ("GET", f"/api/v1/projects/{pid}", None),
        ("PATCH", f"/api/v1/projects/{pid}", {"title": "Updated"}),
        ("POST", f"/api/v1/projects/{pid}/invitations", {"email": "x@test.example"}),
        ("DELETE", f"/api/v1/projects/{pid}/members/{contrib_id}", None),
        ("GET", f"/api/v1/projects/{pid}/history", None),
        ("GET", f"/api/v1/projects/{pid}/lifecycle", None),
        ("GET", f"/api/v1/phases/{p1_id}/history", None),
        ("POST", f"/api/v1/phases/{p1_id}/submit", None),
        ("POST", f"/api/v1/phases/{p1_id}/decision", {"action": "approve"}),
        ("GET", "/api/v1/approvals", None),
    ]
    for method, url, payload in calls:
        resp = client.request(method, url, json=payload)
        assert resp.status_code == 401, f"{method} {url} returned {resp.status_code}"
        assert resp.json()["code"] == "UNAUTHORIZED"


@pytest.mark.parametrize(
    "visibility,expected_visible",
    [
        ("private", {"owner", "contrib", "sup"}),
        ("team_supervisor", {"owner", "contrib", "sup"}),
        ("astu_internal", {"owner", "contrib", "sup", "sup2", "other", "admin"}),
        ("public_abstract", {"owner", "contrib", "sup", "sup2", "other", "admin", "outside"}),
    ],
)
def test_project_visibility_matrix_all_four_levels(
    client, tokens, seeded_users, visibility, expected_visible
):
    marker = f"MatrixVis{visibility.replace('_', '')}"
    ctx = _create_project_with_team(
        client,
        tokens,
        seeded_users,
        title=f"{marker} Project",
        visibility=visibility,
    )
    pid = ctx["project_id"]

    for actor in ("owner", "contrib", "sup", "sup2", "other", "outside", "admin"):
        detail = client.get(f"/api/v1/projects/{pid}", headers=tokens[actor])
        search = client.get(f"/api/v1/projects?q={marker}", headers=tokens[actor])
        assert search.status_code == 200

        if actor in expected_visible:
            assert detail.status_code == 200, f"{actor} should view {visibility}"
            assert search.json()["total"] == 1, f"{actor} should find {visibility}"
        else:
            assert detail.status_code == 404, f"{actor} should get 404 on {visibility}"
            assert search.json()["total"] == 0, f"{actor} must not find {visibility}"


def test_owner_only_project_and_member_management_boundaries(client, tokens, seeded_users):
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=False
    )
    pid, p1_id = ctx["project_id"], ctx["p1_id"]
    contrib_id = seeded_users["contrib"].id

    # Visible non-owners receive 403
    for actor in ("contrib", "sup"):
        assert (
            client.patch(
                f"/api/v1/projects/{pid}", json={"title": "Blocked"}, headers=tokens[actor]
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/projects/{pid}/invitations",
                json={"email": "new@test.example"},
                headers=tokens[actor],
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/projects/{pid}/members/{contrib_id}", headers=tokens[actor]
            ).status_code
            == 403
        )
        assert (
            client.post(f"/api/v1/phases/{p1_id}/submit", headers=tokens[actor]).status_code == 403
        )

    # Non-visible non-members receive 404 (anti-enumeration)
    for actor in ("sup2", "other", "outside", "admin"):
        assert (
            client.patch(
                f"/api/v1/projects/{pid}", json={"title": "Blocked"}, headers=tokens[actor]
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/projects/{pid}/invitations",
                json={"email": "new@test.example"},
                headers=tokens[actor],
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/projects/{pid}/members/{contrib_id}", headers=tokens[actor]
            ).status_code
            == 404
        )
        assert (
            client.post(f"/api/v1/phases/{p1_id}/submit", headers=tokens[actor]).status_code == 404
        )

    # Owner can edit and remove contributor (but cannot remove self)
    assert (
        client.patch(
            f"/api/v1/projects/{pid}", json={"title": "Owner Renamed"}, headers=tokens["owner"]
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/v1/projects/{pid}/members/{seeded_users['owner'].id}", headers=tokens["owner"]
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/projects/{pid}/members/{contrib_id}", headers=tokens["owner"]
        ).status_code
        == 204
    )


def test_contributor_read_and_write_boundaries(client, tokens, seeded_users):
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=True
    )
    pid, p2_id = ctx["project_id"], ctx["p2_id"]

    detail = client.get(f"/api/v1/projects/{pid}", headers=tokens["contrib"])
    assert detail.status_code == 200
    assert detail.json()["allowed_actions"] == ["lifecycle", "documents"]

    assert client.get(f"/api/v1/projects/{pid}/history", headers=tokens["contrib"]).status_code == (
        200
    )
    lc = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["contrib"])
    assert lc.status_code == 200
    assert lc.json()[1]["allowed_actions"] == []
    assert client.get(f"/api/v1/phases/{p2_id}/history", headers=tokens["contrib"]).status_code == (
        200
    )

    # Cannot decide phases or view approvals queue
    assert (
        client.post(
            f"/api/v1/phases/{p2_id}/decision",
            json={"action": "approve"},
            headers=tokens["contrib"],
        ).status_code
        == 403
    )
    assert client.get("/api/v1/approvals", headers=tokens["contrib"]).status_code == 403


def test_assigned_and_unassigned_supervisor_lifecycle_boundaries(client, tokens, seeded_users):
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=True
    )
    pid, p2_id = ctx["project_id"], ctx["p2_id"]

    # Assigned active supervisor can view, see queue, and decide submitted phase
    sup_detail = client.get(f"/api/v1/projects/{pid}", headers=tokens["sup"])
    assert sup_detail.status_code == 200
    assert sup_detail.json()["allowed_actions"] == ["lifecycle", "documents"]

    sup_lc = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["sup"])
    assert sup_lc.status_code == 200
    assert set(sup_lc.json()[1]["allowed_actions"]) == {"approve", "return", "waive"}

    sup_queue = client.get("/api/v1/approvals", headers=tokens["sup"])
    assert sup_queue.status_code == 200
    assert len(sup_queue.json()) == 1
    assert sup_queue.json()[0]["project_id"] == pid

    # Unassigned active supervisor has empty queue and cannot read or decide team_supervisor project
    sup2_queue = client.get("/api/v1/approvals", headers=tokens["sup2"])
    assert sup2_queue.status_code == 200
    assert sup2_queue.json() == []
    assert client.get(f"/api/v1/projects/{pid}/history", headers=tokens["sup2"]).status_code == 404
    assert (
        client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["sup2"]).status_code == 404
    )
    assert client.get(f"/api/v1/phases/{p2_id}/history", headers=tokens["sup2"]).status_code == 404
    assert (
        client.post(
            f"/api/v1/phases/{p2_id}/decision",
            json={"action": "approve"},
            headers=tokens["sup2"],
        ).status_code
        == 404
    )

    # Assigned supervisor approves phase 2
    dec = client.post(
        f"/api/v1/phases/{p2_id}/decision",
        json={"action": "approve", "reason": "Approved."},
        headers=tokens["sup"],
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"


def test_admin_has_no_undocumented_project_or_lifecycle_permissions(client, tokens, seeded_users):
    team_ctx = _create_project_with_team(
        client,
        tokens,
        seeded_users,
        title="Team Admin Check",
        visibility="team_supervisor",
        submit_phase_two=True,
    )
    astu_ctx = _create_project_with_team(
        client,
        tokens,
        seeded_users,
        title="Internal Admin Check",
        visibility="astu_internal",
        submit_phase_two=True,
    )

    # Admin does not implicitly hold supervisor role
    assert client.get("/api/v1/approvals", headers=tokens["admin"]).status_code == 403

    # team_supervisor project is hidden (404)
    t_pid, t_p2 = team_ctx["project_id"], team_ctx["p2_id"]
    assert client.get(f"/api/v1/projects/{t_pid}", headers=tokens["admin"]).status_code == 404
    assert (
        client.get(f"/api/v1/projects/{t_pid}/history", headers=tokens["admin"]).status_code == 404
    )
    assert (
        client.get(f"/api/v1/projects/{t_pid}/lifecycle", headers=tokens["admin"]).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/phases/{t_p2}/decision",
            json={"action": "approve"},
            headers=tokens["admin"],
        ).status_code
        == 404
    )

    # astu_internal is readable because admin is affiliated, but carries zero privileged actions
    a_pid, a_p2 = astu_ctx["project_id"], astu_ctx["p2_id"]
    detail = client.get(f"/api/v1/projects/{a_pid}", headers=tokens["admin"])
    assert detail.status_code == 200
    assert detail.json()["allowed_actions"] == []
    assert (
        client.get(f"/api/v1/projects/{a_pid}/history", headers=tokens["admin"]).status_code == 403
    )
    assert (
        client.get(f"/api/v1/projects/{a_pid}/lifecycle", headers=tokens["admin"]).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/phases/{a_p2}/history", headers=tokens["admin"]).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/projects/{a_pid}", json={"title": "Admin Edit"}, headers=tokens["admin"]
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/phases/{a_p2}/decision",
            json={"action": "approve"},
            headers=tokens["admin"],
        ).status_code
        == 403
    )


def test_unaffiliated_user_restrictions(client, tokens, seeded_users):
    assert (
        client.post(
            "/api/v1/projects",
            json=_project_payload("Blocked External Project", "public_abstract"),
            headers=tokens["outside"],
        ).status_code
        == 403
    )
    assert client.get("/api/v1/approvals", headers=tokens["outside"]).status_code == 403

    internal = _create_project_with_team(
        client,
        tokens,
        seeded_users,
        title="InternalOnlyUnf",
        visibility="astu_internal",
    )
    public = _create_project_with_team(
        client,
        tokens,
        seeded_users,
        title="PublicOpenUnf",
        visibility="public_abstract",
    )

    assert (
        client.get(f"/api/v1/projects/{internal['project_id']}", headers=tokens["outside"])
        .status_code
        == 404
    )
    assert (
        client.get("/api/v1/projects?q=InternalOnlyUnf", headers=tokens["outside"]).json()["total"]
        == 0
    )

    pub_detail = client.get(f"/api/v1/projects/{public['project_id']}", headers=tokens["outside"])
    assert pub_detail.status_code == 200
    assert pub_detail.json()["allowed_actions"] == []
    assert (
        client.get("/api/v1/projects?q=PublicOpenUnf", headers=tokens["outside"]).json()["total"]
        == 1
    )


def test_revoked_supervisor_denied_approvals_queue(client, tokens, seeded_users):
    _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=True
    )
    _revoke_supervisor_role(seeded_users["sup"].id)

    assert client.get("/api/v1/approvals", headers=tokens["sup"]).status_code == 403


@pytest.mark.parametrize("visibility", ["private", "team_supervisor"])
def test_revoked_supervisor_cannot_view_assigned_private_or_team_project(
    client, tokens, seeded_users, visibility
):
    marker = f"RevokedVis{visibility.replace('_', '')}"
    ctx = _create_project_with_team(
        client, tokens, seeded_users, title=f"{marker} Project", visibility=visibility
    )
    _revoke_supervisor_role(seeded_users["sup"].id)

    detail = client.get(f"/api/v1/projects/{ctx['project_id']}", headers=tokens["sup"])
    search = client.get(f"/api/v1/projects?q={marker}", headers=tokens["sup"])
    assert detail.status_code == 404
    assert search.status_code == 200
    assert search.json()["total"] == 0


def test_revoked_supervisor_cannot_access_lifecycle_or_phase_history(client, tokens, seeded_users):
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=True
    )
    pid, p2_id = ctx["project_id"], ctx["p2_id"]
    _revoke_supervisor_role(seeded_users["sup"].id)

    assert client.get(f"/api/v1/projects/{pid}/history", headers=tokens["sup"]).status_code in (
        403,
        404,
    )
    assert client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["sup"]).status_code in (
        403,
        404,
    )
    assert client.get(f"/api/v1/phases/{p2_id}/history", headers=tokens["sup"]).status_code in (
        403,
        404,
    )


def test_revoked_supervisor_cannot_decide_phase(client, tokens, seeded_users):
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=True
    )
    _revoke_supervisor_role(seeded_users["sup"].id)

    dec = client.post(
        f"/api/v1/phases/{ctx['p2_id']}/decision",
        json={"action": "approve", "reason": "Should be denied after revocation."},
        headers=tokens["sup"],
    )
    assert dec.status_code in (403, 404)


def test_revoked_supervisor_retains_no_supervisor_allowed_actions(client, tokens, seeded_users):
    # astu_internal stays readable to the affiliated user, so we verify allowed_actions directly
    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="astu_internal", submit_phase_two=True
    )
    sup_user = seeded_users["sup"]
    _revoke_supervisor_role(sup_user.id)

    detail = client.get(f"/api/v1/projects/{ctx['project_id']}", headers=tokens["sup"])
    assert detail.status_code == 200
    assert detail.json()["allowed_actions"] == []

    # Direct check on lifecycle phase allowed_actions for the revoked supervisor
    revoked_ctx = CurrentUser(
        id=sup_user.id,
        email=sup_user.email,
        email_verified_at=sup_user.email_verified_at,
        affiliation_status=sup_user.affiliation_status,
        roles=frozenset(),
    )
    with SessionLocal() as db:
        project = db.get(Project, ctx["project_id"])
        assert project is not None
        pi = db.get(PhaseInstance, ctx["p2_id"])
        assert pi is not None
        tp = db.scalars(select(TemplatePhase).where(TemplatePhase.id == pi.template_phase_id)).one()
        rules = evaluate_rules(db, project, tp)
        actions = _phase_allowed_actions(db, revoked_ctx, project, pi, rules)
    assert actions == []


def test_revoked_supervisor_cannot_access_similarity_results(client, tokens, seeded_users):
    if not _route_exists(client, "/api/v1/projects/{project_id}/similarity"):
        pytest.skip(
            "Similarity router from GitHub main (PR #3) is not present on local feat/backend-1"
        )

    ctx = _create_project_with_team(
        client, tokens, seeded_users, visibility="team_supervisor", submit_phase_two=False
    )
    _revoke_supervisor_role(seeded_users["sup"].id)

    resp = client.get(f"/api/v1/projects/{ctx['project_id']}/similarity", headers=tokens["sup"])
    assert resp.status_code in (403, 404)
