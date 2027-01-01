"""Unit and security tests for Task 05 normalization, chunking, and index rebuilding."""

from __future__ import annotations

import math

import pytest

from src.ingestion.chunking import chunk_document, split_text_with_overlap
from src.ingestion.indexing import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    HashEmbeddingProvider,
    build_index_records,
    index_schema_ddl,
)
from src.ingestion.loaders import load_document_fixtures
from src.ingestion.normalizer import normalize_for_display, normalize_for_search


def test_arabic_normalization_preserves_display_and_normalizes_search() -> None:
    raw = "إِجْراءات المُشْتَرياتُ — سَقفُ الشّراءِ ٢٥٠٠ دينارٍ أردنيّ\u202e"
    display = normalize_for_display(raw)
    search = normalize_for_search(raw, language="ar")

    # Display preserves authentic Arabic orthography while stripping invisible control chars.
    assert "إِجْراءات" in display
    assert "\u202e" not in display

    # Search unifies Alef/Yeh/Teh-Marbuta, strips diacritics/tatweel, and normalizes digits.
    assert "اجراءات" in search
    assert "2500" in search
    assert "ـ" not in search
    assert "\u064e" not in search


def test_chunking_with_overlap_and_fail_closed_acl_inheritance() -> None:
    records = load_document_fixtures()
    restricted = next(r for r in records if r.id == "DOC-005")

    chunks = chunk_document(restricted, max_chars=120, overlap_chars=30)
    assert len(chunks) >= 2
    for idx, chunk in enumerate(chunks):
        assert chunk.chunk_id == f"DOC-005::c{idx:03d}"
        assert chunk.access_roles == ["manager", "admin"]
        assert "staff" not in chunk.access_roles
        assert chunk.source == "DIWAN"
        assert chunk.source_ref == restricted.source_ref
        assert len(chunk.content_hash) == 64


def test_split_text_rejects_invalid_overlap_parameters() -> None:
    with pytest.raises(ValueError, match="max_chars"):
        split_text_with_overlap("hello", max_chars=0)
    with pytest.raises(ValueError, match="overlap_chars"):
        split_text_with_overlap("hello", max_chars=100, overlap_chars=100)


def test_index_rebuild_is_idempotent_and_matches_agreed_dimensions() -> None:
    records = load_document_fixtures()
    provider = HashEmbeddingProvider(dimensions=DEFAULT_EMBEDDING_DIMENSIONS)

    first_chunks, first_stats = build_index_records(records, provider=provider)
    second_chunks, second_stats = build_index_records(records, provider=provider)

    assert first_stats == second_stats
    assert first_stats.documents_processed == len(records)
    assert first_stats.chunks_indexed >= len(records)
    assert first_stats.embedding_dimensions == 768
    assert first_stats.sources_count == {"DIWAN": 4, "SHARED_FOLDERS": 4}
    assert first_stats.languages_count == {"ar": 5, "en": 3}

    # Verify deterministic L2-normalized vectors across rebuilds.
    for left, right in zip(first_chunks, second_chunks, strict=True):
        assert left.chunk.chunk_id == right.chunk.chunk_id
        assert left.chunk.content_hash == right.chunk.content_hash
        assert len(left.embedding) == 768
        norm = math.sqrt(sum(v * v for v in left.embedding))
        assert math.isclose(norm, 1.0, rel_tol=1e-4)
        assert left.embedding == right.embedding


def test_pgvector_ddl_enforces_fail_closed_rbac_and_gin_index() -> None:
    ddl = index_schema_ddl(dimensions=768)
    assert "vector(768)" in ddl
    assert "CHECK (cardinality(access_roles) > 0)" in ddl
    assert "USING GIN (access_roles)" in ddl
