"""Rebuildable, fail-closed pgvector index builder aligned with Member A's embeddings.

Coordinates directly with Member A's embedding configuration:
- Default model: ``gemini-embedding-001``
- Default dimensionality: ``768`` (L2-normalized unit vectors)

Provides an offline deterministic ``HashEmbeddingProvider`` for CI and local
smoke builds without external API keys or network calls on import.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
from pgvector.psycopg import register_vector
from pydantic import BaseModel, ConfigDict

from src.ingestion.chunking import (
    DEFAULT_MAX_CHUNK_CHARS,
    DEFAULT_OVERLAP_CHARS,
    DocumentChunk,
    chunk_documents,
)
from src.ingestion.schemas import DocumentRecord

DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIMENSIONS = 768

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def normalize_vector(values: Sequence[float]) -> list[float]:
    """Return an L2-normalized unit vector matching pgvector cosine/inner-product search."""
    arr = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return arr.tolist()
    return (arr / norm).tolist()


class EmbeddingProvider(Protocol):
    """Duck-typed protocol matching Member A's ``GeminiEmbeddingClient``."""

    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_documents(
        self,
        texts: Sequence[str],
        *,
        titles: Sequence[str | None] | None = None,
    ) -> list[list[float]]:
        """Generate normalized vectors for indexed document chunks."""
        ...


class HashEmbeddingProvider:
    """Deterministic offline embedding provider for CI and local index rebuild tests.

    Not a semantic production model; ensures reproducible L2-normalized vectors
    of the agreed dimensionality without requiring external credentials.
    """

    def __init__(
        self,
        *,
        dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS,
        model_name: str = "offline-hash-768",
    ) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be positive")
        self._dimensions = dimensions
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _embed_single(self, text: str) -> list[float]:
        vec = np.zeros(self._dimensions, dtype=np.float32)
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec.tolist()
        for token in tokens:
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign
        return normalize_vector(vec)

    def embed_documents(
        self,
        texts: Sequence[str],
        *,
        titles: Sequence[str | None] | None = None,
    ) -> list[list[float]]:
        combined: list[str] = []
        for idx, text in enumerate(texts):
            title = titles[idx] if titles and idx < len(titles) and titles[idx] else ""
            combined.append(f"{title} {text}".strip())
        return [self._embed_single(item) for item in combined]


class IndexedChunk(BaseModel):
    """Chunk paired with its normalized embedding vector and model provenance."""

    model_config = ConfigDict(extra="forbid")

    chunk: DocumentChunk
    embedding_model: str
    embedding: list[float]


@dataclass(frozen=True, slots=True)
class IndexBuildStats:
    """Summary telemetry returned after an index build or rebuild."""

    documents_processed: int
    chunks_indexed: int
    embedding_model: str
    embedding_dimensions: int
    sources_count: dict[str, int]
    languages_count: dict[str, int]


def index_schema_ddl(dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS) -> str:
    """Return PostgreSQL + pgvector DDL enforcing database-level fail-closed RBAC."""
    if not isinstance(dimensions, int) or dimensions <= 0 or dimensions > 4096:
        raise ValueError(f"Unsupported embedding dimensions: {dimensions}")
    return f"""
CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    title TEXT NOT NULL,
    source TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    language TEXT NOT NULL,
    department TEXT NOT NULL,
    status TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    family_id TEXT NOT NULL,
    doc_date DATE NOT NULL,
    access_roles TEXT[] NOT NULL CHECK (cardinality(access_roles) > 0),
    page INTEGER CHECK (page IS NULL OR page >= 1),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    display_text TEXT NOT NULL,
    normalized_text TEXT NOT NULL,
    ocr_quality DOUBLE PRECISION CHECK (
        ocr_quality IS NULL OR (ocr_quality >= 0.0 AND ocr_quality <= 1.0)
    ),
    content_hash TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding vector({dimensions}) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_access_roles
    ON document_chunks USING GIN (access_roles);
CREATE INDEX IF NOT EXISTS idx_document_chunks_family_status
    ON document_chunks (family_id, status, version DESC);
CREATE INDEX IF NOT EXISTS idx_document_chunks_source_lang
    ON document_chunks (source, language);
""".strip()


def build_index_records(
    records: Sequence[DocumentRecord],
    *,
    provider: EmbeddingProvider | None = None,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> tuple[list[IndexedChunk], IndexBuildStats]:
    """Chunk, normalize, and embed validated documents into index-ready records."""
    active_provider: EmbeddingProvider = provider or HashEmbeddingProvider()
    chunks = chunk_documents(records, max_chars=max_chars, overlap_chars=overlap_chars)

    if not chunks:
        stats = IndexBuildStats(
            documents_processed=len(records),
            chunks_indexed=0,
            embedding_model=active_provider.model_name,
            embedding_dimensions=active_provider.dimensions,
            sources_count={},
            languages_count={},
        )
        return [], stats

    vectors = active_provider.embed_documents(
        [c.normalized_text for c in chunks],
        titles=[c.title for c in chunks],
    )
    if len(vectors) != len(chunks):
        raise ValueError(
            f"Embedding count mismatch: expected {len(chunks)}, received {len(vectors)}"
        )

    indexed: list[IndexedChunk] = []
    for chunk, raw_vec in zip(chunks, vectors, strict=True):
        if len(raw_vec) != active_provider.dimensions:
            raise ValueError(
                f"Embedding dimension mismatch for {chunk.chunk_id}: "
                f"expected {active_provider.dimensions}, got {len(raw_vec)}"
            )
        indexed.append(
            IndexedChunk(
                chunk=chunk,
                embedding_model=active_provider.model_name,
                embedding=normalize_vector(raw_vec),
            )
        )

    source_counts = Counter(r.source for r in records)
    lang_counts = Counter(r.language for r in records)
    stats = IndexBuildStats(
        documents_processed=len(records),
        chunks_indexed=len(indexed),
        embedding_model=active_provider.model_name,
        embedding_dimensions=active_provider.dimensions,
        sources_count=dict(sorted(source_counts.items())),
        languages_count=dict(sorted(lang_counts.items())),
    )
    return indexed, stats


def ensure_index_schema(connection: Any, *, dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS) -> None:
    """Create the pgvector ``document_chunks`` table and RBAC/metadata indexes."""
    register_vector(connection)
    connection.execute(index_schema_ddl(dimensions=dimensions))


def rebuild_pgvector_index(
    connection: Any,
    records: Sequence[DocumentRecord],
    *,
    provider: EmbeddingProvider | None = None,
    truncate: bool = True,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> IndexBuildStats:
    """Idempotently rebuild the PostgreSQL/pgvector index from validated records."""
    active_provider: EmbeddingProvider = provider or HashEmbeddingProvider()
    indexed, stats = build_index_records(
        records,
        provider=active_provider,
        max_chars=max_chars,
        overlap_chars=overlap_chars,
    )

    ensure_index_schema(connection, dimensions=active_provider.dimensions)

    if truncate:
        connection.execute("TRUNCATE TABLE document_chunks")

    upsert_sql = """
        INSERT INTO document_chunks (
            chunk_id, document_id, title, source, source_ref, language,
            department, status, version, family_id, doc_date, access_roles,
            page, chunk_index, display_text, normalized_text, ocr_quality,
            content_hash, embedding_model, embedding
        )
        VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s
        )
        ON CONFLICT (chunk_id) DO UPDATE SET
            title = EXCLUDED.title,
            status = EXCLUDED.status,
            version = EXCLUDED.version,
            doc_date = EXCLUDED.doc_date,
            access_roles = EXCLUDED.access_roles,
            display_text = EXCLUDED.display_text,
            normalized_text = EXCLUDED.normalized_text,
            ocr_quality = EXCLUDED.ocr_quality,
            content_hash = EXCLUDED.content_hash,
            embedding_model = EXCLUDED.embedding_model,
            embedding = EXCLUDED.embedding
    """
    for item in indexed:
        c = item.chunk
        connection.execute(
            upsert_sql,
            (
                c.chunk_id,
                c.document_id,
                c.title,
                c.source,
                c.source_ref,
                c.language,
                c.department,
                c.status,
                c.version,
                c.family_id,
                c.date,
                c.access_roles,
                c.page,
                c.chunk_index,
                c.display_text,
                c.normalized_text,
                c.ocr_quality,
                c.content_hash,
                item.embedding_model,
                np.asarray(item.embedding, dtype=np.float32),
            ),
        )

    connection.commit()
    return stats
