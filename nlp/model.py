import os
import re

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

MODEL_NAME = os.getenv("NLP_MODEL_NAME", "paraphrase-multilingual-MiniLM-L12-v2")
MAX_CHUNK_TOKENS = 120
_SPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """Trim and collapse consecutive whitespace."""
    return _SPACE_RE.sub(" ", text).strip()


class NlpEngine:
    """Local embedding and TF-IDF scoring engine (never calls external APIs)."""

    def __init__(self, model_name: str = MODEL_NAME) -> None:
        self.model_name = model_name
        cache_dir = os.getenv("SENTENCE_TRANSFORMERS_HOME") or None
        self._model = SentenceTransformer(
            model_name,
            device="cpu",
            cache_folder=cache_dir,
        )

    def _chunk_text(self, text: str) -> list[str]:
        """Split normalized text into chunks under 128 tokens."""
        clean = normalize_text(text)
        if not clean:
            return [""]

        tokenizer = getattr(self._model, "tokenizer", None)
        if tokenizer is not None:
            token_ids = tokenizer.encode(clean, add_special_tokens=False)
            if len(token_ids) <= MAX_CHUNK_TOKENS:
                return [clean]
            chunks: list[str] = []
            for start in range(0, len(token_ids), MAX_CHUNK_TOKENS):
                chunk_ids = token_ids[start : start + MAX_CHUNK_TOKENS]
                chunks.append(tokenizer.decode(chunk_ids, skip_special_tokens=True))
            return chunks

        words = clean.split(" ")
        if len(words) <= 90:
            return [clean]
        return [" ".join(words[i : i + 90]) for i in range(0, len(words), 90)]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts, averaging chunk vectors for inputs over 128 tokens."""
        all_chunks: list[str] = []
        slices: list[tuple[int, int]] = []
        for text in texts:
            chunks = self._chunk_text(text)
            start = len(all_chunks)
            all_chunks.extend(chunks)
            slices.append((start, len(all_chunks)))

        raw_vectors = self._model.encode(
            all_chunks,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        results: list[list[float]] = []
        for start, end in slices:
            vec = np.mean(raw_vectors[start:end], axis=0)
            norm = float(np.linalg.norm(vec))
            if norm > 0.0:
                vec = vec / norm
            results.append([float(x) for x in vec])
        return results

    def tfidf_scores(self, query: str, corpus: list[str]) -> list[float]:
        """Compute cosine similarity between query and each corpus document using TF-IDF."""
        if not corpus:
            return []

        norm_query = normalize_text(query)
        norm_corpus = [normalize_text(doc) for doc in corpus]

        try:
            vectorizer = TfidfVectorizer(stop_words="english")
            matrix = vectorizer.fit_transform([norm_query, *norm_corpus])
        except ValueError:
            # Occurs when all documents contain only stop words or empty tokens.
            return [0.0 for _ in corpus]

        query_vec = matrix[0:1]
        corpus_vecs = matrix[1:]
        sims = cosine_similarity(query_vec, corpus_vecs)[0]
        return [float(max(0.0, min(1.0, s))) for s in sims]
