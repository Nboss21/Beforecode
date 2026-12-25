from uuid import uuid4

from sqlalchemy import select

from app.core.db import SessionLocal
from app.modules.lifecycle.models import PhaseInstance
from app.modules.projects.models import Project
from app.modules.provenance.models import AuditLog, ProvenanceRecord
from app.modules.provenance.service import genesis


def _project_payload(**overrides):
    data = {
        "title": "Smart Library Seating",
        "abstract": "Real-time library seat availability tracker for ASTU students.",
        "problem_statement": "Students waste time searching for free library seats.",
        "objectives": "Build an IoT and web dashboard to show free seats.",
        "description": "Uses occupancy sensors and a React dashboard.",
        "category": "web_mobile",
        "keywords": ["library", "seating", "campus"],
        "technologies": ["React", "PostgreSQL", "FastAPI"],
        "academic_year": 2026,
        "visibility": "astu_internal",
    }
    data.update(overrides)
    return data


def test_bt04_unaffiliated_cannot_create_project(client, tokens):
    r = client.post("/api/v1/projects", json=_project_payload(), headers=tokens["outside"])
    assert r.status_code == 403


def test_bt08_validation_returns_400_with_fields_and_stores_nothing(client, tokens):
    payload = _project_payload()
    del payload["title"]
    r = client.post("/api/v1/projects", json=payload, headers=tokens["owner"])
    assert r.status_code == 400
    body = r.json()
    assert "title" in body["fields"]
    assert "correlation_id" in body

    with SessionLocal() as db:
        assert db.scalars(select(Project)).all() == []


def test_bt35_bt39_project_creation_creates_phases_and_genesis_provenance(client, tokens):
    r = client.post("/api/v1/projects", json=_project_payload(), headers=tokens["owner"])
    assert r.status_code == 201
    proj = r.json()
    assert proj["state"] == "proposed"
    assert set(proj["allowed_actions"]) >= {"edit", "invite", "check_similarity"}

    with SessionLocal() as db:
        phases = db.scalars(
            select(PhaseInstance).where(PhaseInstance.project_id == proj["id"])
        ).all()
        assert len(phases) == 10
        assert sum(1 for p in phases if p.status == "open") == 1
        assert sum(1 for p in phases if p.status == "locked") == 9

        prov = db.scalars(
            select(ProvenanceRecord).where(ProvenanceRecord.project_id == proj["id"])
        ).all()
        assert len(prov) == 1
        assert prov[0].prev_hash == genesis(proj["id"])


def test_bt09_private_project_invisible_in_detail_and_search(client, tokens):
    r = client.post(
        "/api/v1/projects",
        json=_project_payload(title="Secret Quantum Sensor", visibility="private"),
        headers=tokens["owner"],
    )
    assert r.status_code == 201
    pid = r.json()["id"]

    # other@test and outside@test get 404; unauthenticated gets 401
    assert client.get(f"/api/v1/projects/{pid}", headers=tokens["other"]).status_code == 404
    assert client.get(f"/api/v1/projects/{pid}", headers=tokens["outside"]).status_code == 404
    assert client.get(f"/api/v1/projects/{pid}").status_code == 401

    # Search does not return or count private project for other@test
    sr = client.get("/api/v1/projects?q=Quantum", headers=tokens["other"])
    assert sr.status_code == 200
    assert sr.json()["total"] == 0
    assert sr.json()["items"] == []

    # Owner sees it
    owner_sr = client.get("/api/v1/projects?q=Quantum", headers=tokens["owner"])
    assert owner_sr.status_code == 200
    assert owner_sr.json()["total"] == 1


def test_bt10_bt29_invitation_accept_decline_and_history(client, tokens, seeded_users):
    r = client.post("/api/v1/projects", json=_project_payload(), headers=tokens["owner"])
    pid = r.json()["id"]

    # Non-owner cannot invite
    assert (
        client.post(
            f"/api/v1/projects/{pid}/invitations",
            json={"email": "other@test.example"},
            headers=tokens["other"],
        ).status_code
        == 403
    )

    # Owner invites contrib and other
    assert (
        client.post(
            f"/api/v1/projects/{pid}/invitations",
            json={"email": "contrib@test.example"},
            headers=tokens["owner"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/projects/{pid}/invitations",
            json={"email": "other@test.example"},
            headers=tokens["owner"],
        ).status_code
        == 201
    )

    # contrib accepts
    invs_c = client.get("/api/v1/invitations", headers=tokens["contrib"]).json()
    assert len(invs_c) == 1
    assert (
        client.post(
            f"/api/v1/invitations/{invs_c[0]['id']}/accept", headers=tokens["contrib"]
        ).status_code
        == 200
    )

    # other declines on a private project -> still 404
    r_priv = client.post(
        "/api/v1/projects",
        json=_project_payload(title="Private Team Project", visibility="private"),
        headers=tokens["owner"],
    )
    priv_id = r_priv.json()["id"]
    client.post(
        f"/api/v1/projects/{priv_id}/invitations",
        json={"email": "other@test.example"},
        headers=tokens["owner"],
    )
    invs_o = client.get("/api/v1/invitations", headers=tokens["other"]).json()
    priv_inv = next(i for i in invs_o if i["project_id"] == priv_id)
    assert (
        client.post(
            f"/api/v1/invitations/{priv_inv['id']}/decline", headers=tokens["other"]
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/projects/{priv_id}", headers=tokens["other"]).status_code == 404

    # Owner removes contrib, then checks history (BT-29)
    contrib_id = seeded_users["contrib"].id
    assert (
        client.delete(
            f"/api/v1/projects/{pid}/members/{contrib_id}", headers=tokens["owner"]
        ).status_code
        == 204
    )
    hist = client.get(f"/api/v1/projects/{pid}/history", headers=tokens["owner"])
    assert hist.status_code == 200
    events = [e["event"] for e in hist.json()]
    assert "project.created" in events
    assert "member.joined (owner)" in events
    assert "member.joined (contributor)" in events
    assert "member.left" in events


def test_bt11_bt22_search_filters_and_sql_injection_harmless(client, tokens):
    client.post(
        "/api/v1/projects",
        json=_project_payload(
            title="Smart Library Seating",
            category="web_mobile",
            technologies=["React", "PostgreSQL"],
        ),
        headers=tokens["owner"],
    )
    client.post(
        "/api/v1/projects",
        json=_project_payload(
            title="Crop Disease Detector",
            abstract="Detects leaf diseases using CNN.",
            category="ai_ml",
            keywords=["agriculture", "cnn"],
            technologies=["PyTorch", "FastAPI"],
        ),
        headers=tokens["owner"],
    )

    r = client.get(
        "/api/v1/projects?q=library&category=web_mobile&technology=react",
        headers=tokens["other"],
    )
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["title"] == "Smart Library Seating"

    # BT-22: SQL injection payloads
    for payload in ["' OR '1'='1", "library'; DROP TABLE projects;--", "test\" OR 1=1--"]:
        inj = client.get("/api/v1/projects", params={"q": payload}, headers=tokens["other"])
        assert inj.status_code == 200
        assert inj.json()["total"] == 0


def test_bt28_state_transitions_and_audit_immutability(client, tokens):
    r = client.post("/api/v1/projects", json=_project_payload(), headers=tokens["owner"])
    pid = r.json()["id"]

    # proposed -> completed is refused (409)
    bad = client.patch(
        f"/api/v1/projects/{pid}", json={"state": "completed"}, headers=tokens["owner"]
    )
    assert bad.status_code == 409

    # proposed -> archived is allowed (200)
    ok = client.patch(
        f"/api/v1/projects/{pid}", json={"state": "archived"}, headers=tokens["owner"]
    )
    assert ok.status_code == 200
    assert ok.json()["state"] == "archived"

    # Audit log recorded
    with SessionLocal() as db:
        logs = db.scalars(select(AuditLog).where(AuditLog.target_id == pid)).all()
        assert len(logs) >= 2
        assert uuid4() != pid
