from sqlalchemy import select

from app.core.db import SessionLocal
from app.modules.documents.models import Document, DocumentSection, DocumentVersion
from app.modules.projects.models import Project
from app.modules.similarity.models import SimilarityAssessment, SimilarityMatch


def _create_project(client, tokens, visibility="astu_internal"):
    r = client.post(
        "/api/v1/projects",
        json={
            "title": "Smart Library Seating",
            "abstract": "Real-time library seat availability tracker.",
            "problem_statement": "Students cannot find seats.",
            "objectives": "Show seat occupancy.",
            "category": "web_mobile",
            "keywords": ["library", "seat"],
            "technologies": ["React", "PostgreSQL"],
            "academic_year": 2026,
            "visibility": visibility,
        },
        headers=tokens["owner"],
    )
    assert r.status_code == 201
    return r.json()["id"]


def test_bt15_bt16_bt34_bt36_bt37_lifecycle_and_approvals(client, tokens, seeded_users):
    pid = _create_project(client, tokens)

    # Assign sup@test as supervisor in DB (simulating admin script)
    with SessionLocal.begin() as db:
        proj = db.get(Project, pid)
        proj.supervisor_id = seeded_users["sup"].id

    # BT-36: Read lifecycle before writing 150 words
    lc1 = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["owner"])
    assert lc1.status_code == 200
    phases1 = lc1.json()
    assert len(phases1) == 10
    p1 = phases1[0]
    p2 = phases1[1]
    p5 = phases1[4]
    assert p1["status"] == "open"
    assert p1["progress"] == 0

    # BT-15: Cannot submit phase 5 while earlier phases are not done
    sub_p5 = client.post(f"/api/v1/phases/{p5['id']}/submit", headers=tokens["owner"])
    assert sub_p5.status_code == 409
    assert "4" in sub_p5.json()["message"]

    # Create idea document with 150+ words and stakeholders
    with SessionLocal.begin() as db:
        doc = Document(project_id=pid, type="idea", title="Idea Document")
        db.add(doc)
        db.flush()
        db.add(
            DocumentSection(
                document_id=doc.id,
                key="idea_statement",
                order_no=1,
                title="Idea statement",
                body=" ".join(["library"] * 160),
            )
        )
        db.add(
            DocumentSection(
                document_id=doc.id,
                key="stakeholders",
                order_no=2,
                title="Stakeholders",
                body="ASTU students and library staff.",
            )
        )

    # BT-36: Progress updated to 100%, submit allowed
    lc2 = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["owner"]).json()
    assert lc2[0]["progress"] == 100
    assert "submit" in lc2[0]["allowed_actions"]

    # Submit phase 1 (approval='none' -> auto-approves and opens phase 2, snapshots idea doc)
    sub_p1 = client.post(f"/api/v1/phases/{p1['id']}/submit", headers=tokens["owner"])
    assert sub_p1.status_code == 200
    assert sub_p1.json()["status"] == "approved"

    with SessionLocal() as db:
        versions = db.scalars(select(DocumentVersion)).all()
        assert len(versions) == 1

    # BT-34: Phase 2 is now open; create done assessment with high match and NO statement
    with SessionLocal.begin() as db:
        other_proj = Project(
            title="Existing Library Finder",
            abstract="Finds seats.",
            problem_statement="Seats",
            objectives="Find",
            category="web_mobile",
            keywords=["library"],
            technologies=["React"],
            academic_year=2024,
            visibility="astu_internal",
        )
        db.add(other_proj)
        db.flush()
        assess = SimilarityAssessment(project_id=pid, status="done", threshold=0.75)
        db.add(assess)
        db.flush()
        match = SimilarityMatch(
            assessment_id=assess.id,
            matched_project_id=other_proj.id,
            score_embedding=0.85,
            score_tfidf=0.75,
            score_combined=0.82,
            statement=None,
        )
        db.add(match)
        db.flush()
        match_id = match.id

    # Submitting phase 2 is blocked until statement is added
    blocked_p2 = client.post(f"/api/v1/phases/{p2['id']}/submit", headers=tokens["owner"])
    assert blocked_p2.status_code == 409

    # Add differentiation statement -> phase 2 submit succeeds
    with SessionLocal.begin() as db:
        m = db.get(SimilarityMatch, match_id)
        m.statement = "Our project adds real-time IoT seat sensors."

    ok_p2 = client.post(f"/api/v1/phases/{p2['id']}/submit", headers=tokens["owner"])
    assert ok_p2.status_code == 200
    assert ok_p2.json()["status"] == "submitted"

    # Supervisor queue shows phase 2 for sup@test, empty for sup2@test
    assert len(client.get("/api/v1/approvals", headers=tokens["sup"]).json()) == 1
    assert len(client.get("/api/v1/approvals", headers=tokens["sup2"]).json()) == 0
    assert client.get("/api/v1/approvals", headers=tokens["owner"]).status_code == 403

    # BT-16: sup2 (unassigned) cannot decide; sup returning without reason gets 400
    assert (
        client.post(
            f"/api/v1/phases/{p2['id']}/decision",
            json={"action": "approve"},
            headers=tokens["sup2"],
        ).status_code
        in (403, 404)
    )
    assert (
        client.post(
            f"/api/v1/phases/{p2['id']}/decision",
            json={"action": "return", "reason": ""},
            headers=tokens["sup"],
        ).status_code
        == 400
    )

    # sup approves phase 2 -> phase 3 opens, history recorded (BT-37)
    dec = client.post(
        f"/api/v1/phases/{p2['id']}/decision",
        json={"action": "approve", "reason": "Good differentiation."},
        headers=tokens["sup"],
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"

    lc3 = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["owner"]).json()
    assert lc3[2]["status"] == "open"

    hist = client.get(f"/api/v1/phases/{p2['id']}/history", headers=tokens["owner"])
    assert hist.status_code == 200
    assert len(hist.json()) >= 3


def test_bt20_permission_matrix_on_rebo_endpoints(client, tokens):
    pid = _create_project(client, tokens, visibility="astu_internal")
    phases = client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["owner"]).json()
    p1_id = phases[0]["id"]

    # other@test cannot edit, invite, view history, view lifecycle, or submit phase
    assert (
        client.patch(
            f"/api/v1/projects/{pid}",
            json={"title": "Hacked Title"},
            headers=tokens["other"],
        ).status_code
        in (403, 404)
    )
    assert (
        client.post(
            f"/api/v1/projects/{pid}/invitations",
            json={"email": "x@test.example"},
            headers=tokens["other"],
        ).status_code
        in (403, 404)
    )
    assert (
        client.get(f"/api/v1/projects/{pid}/history", headers=tokens["other"]).status_code
        in (403, 404)
    )
    assert (
        client.get(f"/api/v1/projects/{pid}/lifecycle", headers=tokens["other"]).status_code
        in (403, 404)
    )
    assert (
        client.post(f"/api/v1/phases/{p1_id}/submit", headers=tokens["other"]).status_code
        in (403, 404)
    )
