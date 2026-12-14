"""Semantic similarity with BGE-M3 embeddings (SIE "Search").

BGE-M3 is multilingual, so Hindi and Hinglish spellings of party names and
item descriptions land near their English forms. Catalogue embeddings are
cached in process; only new texts are sent to SIE.
"""

import threading

import numpy as np

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)

_cache: dict[tuple[str, bool, str], np.ndarray] = {}
_lock = threading.Lock()


def _embed(texts: list[str], is_query: bool) -> list[np.ndarray] | None:
    embedding_model = model("embedding")
    missing = [text for text in dict.fromkeys(texts) if (embedding_model, is_query, text) not in _cache]
    if missing:
        def request(sie):
            results = sie.encode(
                embedding_model,
                [{"text": text} for text in missing],
                output_types=["dense"],
                is_query=is_query,
                provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
            )
            results = results if isinstance(results, list) else [results]
            return [np.asarray(item["dense"], dtype=np.float32) for item in results]

        vectors = optional_sie("embedding", request, None)
        if vectors is None or len(vectors) != len(missing):
            return None
        with _lock:
            for text, vector in zip(missing, vectors):
                norm = float(np.linalg.norm(vector)) or 1.0
                _cache[(embedding_model, is_query, text)] = vector / norm
    return [_cache[(embedding_model, is_query, text)] for text in texts]


def embed_texts(texts: list[str], is_query: bool = False) -> list[np.ndarray] | None:
    """Return dense normalized embeddings, or None when SIE is unavailable."""
    if not texts:
        return []
    return _embed(texts, is_query)


def similarity_scores(query: str, candidates: list[str]) -> dict[str, float] | None:
    """Cosine similarity of ``query`` to each candidate, or None when SIE is unavailable."""
    if not query.strip() or not candidates:
        return None
    query_vectors = _embed([query], is_query=True)
    candidate_vectors = _embed(candidates, is_query=False)
    if query_vectors is None or candidate_vectors is None:
        return None
    query_vector = query_vectors[0]
    return {candidate: round(float(query_vector @ vector), 3) for candidate, vector in zip(candidates, candidate_vectors)}
