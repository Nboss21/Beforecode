import numpy as np
from fastapi.testclient import TestClient

from nlp.main import app


def _cosine(a: list[float], b: list[float]) -> float:
    va = np.array(a, dtype=np.float64)
    vb = np.array(b, dtype=np.float64)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def test_health_endpoint():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert "MiniLM" in data["model_version"]


def test_embed_identical_and_different_texts():
    text_a = "Smart library seat availability tracker using IoT sensors and React dashboard."
    text_b = "Smart library seat availability tracker using IoT sensors and React dashboard."
    text_c = "Automated maize leaf disease classification using convolutional neural networks."

    with TestClient(app) as client:
        r = client.post("/embed", json={"texts": [text_a, text_b, text_c]})
        assert r.status_code == 200
        data = r.json()
        vecs = data["vectors"]
        assert len(vecs) == 3
        assert len(vecs[0]) == 384

        same_sim = _cosine(vecs[0], vecs[1])
        diff_sim = _cosine(vecs[0], vecs[2])
        assert same_sim >= 0.99
        assert diff_sim < 0.70


def test_embed_long_text_chunking():
    long_text = " ".join(["library seat occupancy sensor dashboard"] * 60)  # > 128 tokens
    with TestClient(app) as client:
        r = client.post("/embed", json={"texts": [long_text]})
        assert r.status_code == 200
        vecs = r.json()["vectors"]
        assert len(vecs) == 1
        assert len(vecs[0]) == 384
        assert abs(float(np.linalg.norm(vecs[0])) - 1.0) < 1e-4


def test_tfidf_identical_different_and_edge_cases():
    query = "Smart library seat availability tracker for university students"
    identical = "Smart library seat availability tracker for university students"
    different = "Solar powered irrigation controller for rural tomato farms"

    with TestClient(app) as client:
        r = client.post("/tfidf", json={"query": query, "corpus": [identical, different]})
        assert r.status_code == 200
        scores = r.json()["scores"]
        assert len(scores) == 2
        assert scores[0] >= 0.99
        assert scores[1] < 0.20

        # Combined score check for identical text (0.7 * emb + 0.3 * tfidf >= 0.99)
        emb = client.post("/embed", json={"texts": [query, identical]}).json()["vectors"]
        combined = 0.7 * _cosine(emb[0], emb[1]) + 0.3 * scores[0]
        assert combined >= 0.99

        # Empty corpus
        empty = client.post("/tfidf", json={"query": query, "corpus": []})
        assert empty.status_code == 200
        assert empty.json()["scores"] == []

        # Stopword-only input should not error or return NaN
        stop = client.post("/tfidf", json={"query": "the and or", "corpus": ["is are was"]})
        assert stop.status_code == 200
        assert stop.json()["scores"] == [0.0]


def test_invalid_inputs_rejected():
    with TestClient(app) as client:
        assert client.post("/embed", json={"texts": []}).status_code == 422
        assert client.post("/embed", json={"texts": "not-a-list"}).status_code == 422
        assert client.post("/tfidf", json={"query": "", "corpus": ["abc"]}).status_code == 422
        assert client.post("/tfidf", json={"query": "ok", "corpus": "bad"}).status_code == 422
