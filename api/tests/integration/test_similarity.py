import time
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.db import SessionLocal
from app.modules.projects.models import Project
from app.modules.similarity import service as sim_service
from app.modules.similarity.models import SimilarityAssessment, StatementHistory


def _fake_embed(texts: list[str]) -> tuple[list[list[float]], str]:
    vecs: list[list[float]] = []
    for t in texts:
        low = t.lower()
        if "library" in low or "seat" in low:
            vecs.append([1.0, 0.0, 0.0, 0.0])
        elif "solar" in low or "irrigation" in low:
            vecs.append([0.0, 1.0, 0.0, 0.0])
        else:
            vecs.append([0.0, 0.0, 1.0, 0.0])
    return vecs, "paraphrase-multilingual-MiniLM-L12-v2"


def _fake_tfidf(query: str, corpus: list[str]) -> list[float]:
    q_words = set(query.lower().split())
    scores: list[float] = []
    for doc in corpus:
        d_words = set(doc.lower().split())
        if not q_words or not d_words:
            scores.append(0.0)
            continue
        overlap = len(q_words & d_words) / len(q_words | d_words)
        scores.append(float(overlap))
    return scores


def _create_project(
    client,
    tokens,
    *,
    author: str = "owner",
    title: str = "Smart Library Seating",
    abstract: str = "Find free library seats in real time. Students check occupancy.",
    visibility: str = "astu_internal",
) -> str:
    r = client.post(
        "/api/v1/projects",
        json={
            "title": title,
            "abstract": abstract,
            "problem_statement": "Students waste time looking for free library seats.",
            "objectives": "Display real-time seat availability on web and mobile.",
            "category": "web_mobile",
            "keywords": ["library", "seat"],
            "technologies": ["React", "PostgreSQL"],
            "academic_year": 2026,
            "visibility": visibility,
        },
        headers=tokens[author],
    )
    assert r.status_code == 201
    return r.json()["id"]


def _wait_for_assessment(client, tokens, pid: str) -> dict:
    for _ in range(100):
        res = client.get(f"/api/v1/projects/{pid}/similarity", headers=tokens["owner"])
        assert res.status_code == 200
        body = res.json()
        if body["status"] not in ("queued", "running"):
            return body
        time.sleep(0.05)
    raise AssertionError("Similarity assessment did not finish in time")


def test_bt12_identical_and_different_similarity_and_advisory_only(
    client, tokens, monkeypatch
):
    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fake_embed)
    monkeypatch.setattr(sim_service, "_call_nlp_tfidf", _fake_tfidf)

    p1 = _create_project(client, tokens, author="owner", title="Smart Library Seating")
    _create_project(client, tokens, author="other", title="Smart Library Seating")
    _create_project(
        client,
        tokens,
        author="other",
        title="Solar Irrigation Controller",
        abstract="Automated solar water pump for tomato farms.",
    )

    # Never run state
    never = client.get(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    assert never.status_code == 200
    assert never.json()["status"] == "never_run"

    start = client.post(
        f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"]
    )
    assert start.status_code == 202
    aid = UUID(start.json()["id"])

    body = _wait_for_assessment(client, tokens, p1)
    assert body["id"] == str(aid)
    assert body["status"] == "done"
    assert body["label"] == "Advisory similarity indication"
    assert len(body["matches"]) >= 1
    top = body["matches"][0]
    assert top["score"] >= 0.99
    assert top["high_overlap"] is True
    assert "title" in top["fields"]

    # Advisory only: project state must remain 'proposed'
    with SessionLocal() as db:
        proj = db.get(Project, UUID(p1))
        assert proj.state == "proposed"


def test_bt13_private_match_redaction(client, tokens, monkeypatch):
    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fake_embed)
    monkeypatch.setattr(sim_service, "_call_nlp_tfidf", _fake_tfidf)

    p1 = _create_project(client, tokens, author="owner", title="Smart Library Seating")
    _create_project(
        client,
        tokens,
        author="other",
        title="Secret Private Library Finder",
        visibility="private",
    )

    start = client.post(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    assert start.status_code == 202
    body = _wait_for_assessment(client, tokens, p1)
    assert body["hidden"]["count"] == 1
    assert body["hidden"]["band"] == "high"
    # Ensure private project title/id never appears in matches
    assert "Secret Private Library Finder" not in str(body)


def test_bt14_nlp_failure_marks_failed_and_retry_works(client, tokens, monkeypatch):
    p1 = _create_project(client, tokens, author="owner")
    _create_project(client, tokens, author="other", title="Another Library Project")

    def _fail_embed(_texts):
        raise httpx.ConnectError("NLP down")

    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fail_embed)

    r1 = client.post(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    assert r1.status_code == 202
    failed = _wait_for_assessment(client, tokens, p1)
    assert failed["status"] == "failed"
    assert failed["error"] is not None

    # Recover NLP and retry
    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fake_embed)
    monkeypatch.setattr(sim_service, "_call_nlp_tfidf", _fake_tfidf)

    r2 = client.post(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    assert r2.status_code == 202
    ok = _wait_for_assessment(client, tokens, p1)
    assert ok["status"] == "done"


def test_bt32_statement_create_update_history_and_permissions(
    client, tokens, monkeypatch
):
    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fake_embed)
    monkeypatch.setattr(sim_service, "_call_nlp_tfidf", _fake_tfidf)

    p1 = _create_project(client, tokens, author="owner", title="Smart Library Seating")
    _create_project(client, tokens, author="other", title="Smart Library Seating")

    client.post(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    res = _wait_for_assessment(client, tokens, p1)
    match_id = res["matches"][0]["id"]

    # Unauthorized user cannot save statement or read similarity
    assert (
        client.get(f"/api/v1/projects/{p1}/similarity", headers=tokens["other"]).status_code
        in (403, 404)
    )
    assert (
        client.post(f"/api/v1/projects/{p1}/similarity", headers=tokens["other"]).status_code
        in (403, 404)
    )
    assert (
        client.put(
            f"/api/v1/similarity/matches/{match_id}/statement",
            json={"text": "Stealing"},
            headers=tokens["other"],
        ).status_code
        in (403, 404)
    )

    # Validation: empty or >2000 chars rejected with 400
    assert (
        client.put(
            f"/api/v1/similarity/matches/{match_id}/statement",
            json={"text": ""},
            headers=tokens["owner"],
        ).status_code
        == 400
    )
    assert (
        client.put(
            f"/api/v1/similarity/matches/{match_id}/statement",
            json={"text": "x" * 2001},
            headers=tokens["owner"],
        ).status_code
        == 400
    )

    # Save twice -> latest shown and both in statement_history
    assert (
        client.put(
            f"/api/v1/similarity/matches/{match_id}/statement",
            json={"text": "First explanation."},
            headers=tokens["owner"],
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/v1/similarity/matches/{match_id}/statement",
            json={"text": "Updated explanation with IoT sensors."},
            headers=tokens["owner"],
        ).status_code
        == 200
    )

    updated = client.get(f"/api/v1/projects/{p1}/similarity", headers=tokens["owner"])
    assert updated.json()["matches"][0]["statement"] == "Updated explanation with IoT sensors."
    assert updated.json()["matches"][0]["statement_updated_at"] is not None

    with SessionLocal() as db:
        hist = db.scalars(
            select(StatementHistory).where(StatementHistory.match_id == UUID(match_id))
        ).all()
        assert len(hist) == 2


def test_concurrency_limit_and_startup_requeue(client, tokens, monkeypatch):
    assert sim_service.MAX_CONCURRENT_JOBS == 3
    assert sim_service._executor._max_workers == 3

    p1 = _create_project(client, tokens, author="owner")
    with SessionLocal.begin() as db:
        stuck = SimilarityAssessment(
            project_id=UUID(p1),
            status="running",
            threshold=0.75,
        )
        db.add(stuck)
        db.flush()
        stuck_id = stuck.id

    monkeypatch.setattr(sim_service, "_call_nlp_embed", _fake_embed)
    monkeypatch.setattr(sim_service, "_call_nlp_tfidf", _fake_tfidf)

    requeued = sim_service.requeue_unfinished_assessments(dispatch_background=False)
    assert requeued == 1

    with SessionLocal() as db:
        refreshed = db.get(SimilarityAssessment, stuck_id)
        assert refreshed.status == "queued"
