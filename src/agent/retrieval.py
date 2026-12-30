"""Cross-language semantic retrieval over authorized document candidates.

Security boundary (per AGENTS.md):
    This module NEVER connects to PostgreSQL/pgvector directly and NEVER accepts
    caller-supplied roles. Member B's backend service authenticates the session,
    filters records by role, and hands only authorized candidates to this layer.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from src.agent.embeddings import EmbeddingProvider, normalize_vector
from src.agent.reranker import rerank_candidates
from src.agent.schemas import AuthorizedEvidence, DocumentRecord, LanguageCode

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def detect_query_language(text: str) -> LanguageCode:
    """Detect whether a query is primarily Arabic (``ar``) or English (``en``)."""
    return "ar" if _ARABIC_RE.search(text) else "en"


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two dense embedding vectors."""
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    if a.shape != b.shape:
        raise ValueError(f"Vector dimension mismatch: {a.shape} != {b.shape}")
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


@dataclass(frozen=True, slots=True)
class IndexedDocument:
    """An already-authorized document paired with its precomputed embedding."""

    record: DocumentRecord
    embedding: list[float]


@dataclass(frozen=True, slots=True)
class RetrievalOutput:
    """Structured result returned by retrieval with measured latency."""

    query: str
    query_language: LanguageCode
    results: list[AuthorizedEvidence]
    latency_ms: float


class BilingualRetriever:
    """Cross-language retriever operating strictly on authorized candidates."""

    def __init__(self, embedder: EmbeddingProvider) -> None:
        self._embedder = embedder

    def index_authorized_records(
        self,
        records: Sequence[DocumentRecord],
    ) -> list[IndexedDocument]:
        """Embed a batch of authorized records for local evaluation or mocks."""
        if not records:
            return []
        vectors = self._embedder.embed_documents(
            [rec.text for rec in records],
            titles=[rec.title for rec in records],
        )
        return [
            IndexedDocument(record=rec, embedding=vec)
            for rec, vec in zip(records, vectors, strict=True)
        ]

    def retrieve(
        self,
        query: str,
        authorized_corpus: Sequence[IndexedDocument],
        *,
        top_k: int = 5,
        min_similarity: float = 0.0,
    ) -> RetrievalOutput:
        """Retrieve and rerank the top authorized records for an Arabic or English query."""
        started = time.perf_counter()
        query_lang = detect_query_language(query)

        if not authorized_corpus:
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return RetrievalOutput(
                query=query,
                query_language=query_lang,
                results=[],
                latency_ms=elapsed_ms,
            )

        query_vec = normalize_vector(self._embedder.embed_query(query))
        scored: list[AuthorizedEvidence] = []
        for entry in authorized_corpus:
            sim = round(cosine_similarity(query_vec, entry.embedding), 6)
            if sim >= min_similarity:
                scored.append(
                    AuthorizedEvidence.from_record(entry.record, similarity_score=sim),
                )

        ranked = rerank_candidates(query, scored, top_k=top_k)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return RetrievalOutput(
            query=query,
            query_language=query_lang,
            results=ranked,
            latency_ms=elapsed_ms,
        )

    def rerank_prescored(
        self,
        query: str,
        authorized_evidence: Sequence[AuthorizedEvidence],
        *,
        top_k: int = 5,
    ) -> RetrievalOutput:
        """Rerank authorized candidates already scored by Member B's pgvector query."""
        started = time.perf_counter()
        ranked = rerank_candidates(query, authorized_evidence, top_k=top_k)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return RetrievalOutput(
            query=query,
            query_language=detect_query_language(query),
            results=ranked,
            latency_ms=elapsed_ms,
        )
