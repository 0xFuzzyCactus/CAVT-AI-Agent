"""Structure-aware text chunking with overlap and strict ACL metadata inheritance."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.ingestion.normalizer import normalize_for_display, normalize_for_search
from src.ingestion.schemas import (
    DocumentRecord,
    DocumentStatus,
    LanguageCode,
    RoleName,
    SourceName,
)

DEFAULT_MAX_CHUNK_CHARS = 600
DEFAULT_OVERLAP_CHARS = 100

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?؟])\s+")


class DocumentChunk(BaseModel):
    """A single indexable chunk inheriting its parent document's provenance and RBAC ACL."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source: SourceName
    source_ref: str = Field(min_length=1)
    language: LanguageCode
    department: str = Field(min_length=1)
    status: DocumentStatus
    version: int = Field(ge=1)
    family_id: str = Field(min_length=1)
    date: str
    access_roles: list[RoleName]
    page: int | None = Field(default=None, ge=1)
    chunk_index: int = Field(ge=0)
    display_text: str = Field(min_length=1)
    normalized_text: str = Field(min_length=1)
    ocr_quality: float | None = Field(default=None, ge=0.0, le=1.0)
    content_hash: str = Field(min_length=64, max_length=64)

    @field_validator("access_roles")
    @classmethod
    def _enforce_non_empty_roles(cls, roles: list[RoleName]) -> list[RoleName]:
        if not roles:
            raise ValueError("Fail-closed ACL violation: chunk must inherit access_roles")
        return list(dict.fromkeys(roles))


def compute_content_hash(document_id: str, page: int | None, text: str) -> str:
    """Return a deterministic SHA-256 hash used for idempotent re-indexing."""
    payload = f"{document_id}|{page if page is not None else ''}|{text}".encode()
    return hashlib.sha256(payload).hexdigest()


def _split_long_segment(segment: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split an oversized text segment on word boundaries with overlap."""
    words = segment.split()
    if not words:
        return []

    pieces: list[str] = []
    current: list[str] = []
    current_len = 0

    for word in words:
        added_len = len(word) + (1 if current else 0)
        if current and current_len + added_len > max_chars:
            pieces.append(" ".join(current))
            # Build overlap tail from the end of the previous chunk.
            overlap_words: list[str] = []
            overlap_len = 0
            for prev_word in reversed(current):
                next_len = overlap_len + len(prev_word) + (1 if overlap_words else 0)
                if next_len > overlap_chars:
                    break
                overlap_words.insert(0, prev_word)
                overlap_len = next_len
            current = [*overlap_words, word]
            current_len = sum(len(w) for w in current) + max(0, len(current) - 1)
        else:
            current.append(word)
            current_len += added_len

    if current:
        pieces.append(" ".join(current))
    return pieces


def split_text_with_overlap(
    text: str,
    *,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> list[str]:
    """Split text cleanly respecting paragraphs and sentence boundaries."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars must be >= 0 and < max_chars")

    cleaned = normalize_for_display(text)
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    sentences: list[str] = []
    for paragraph in cleaned.splitlines():
        parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(paragraph) if p.strip()]
        sentences.extend(parts)

    chunks: list[str] = []
    buffer: list[str] = []
    buffer_len = 0

    for sentence in sentences:
        if len(sentence) > max_chars:
            if buffer:
                chunks.append(" ".join(buffer))
                buffer = []
                buffer_len = 0
            chunks.extend(_split_long_segment(sentence, max_chars, overlap_chars))
            continue

        added = len(sentence) + (1 if buffer else 0)
        if buffer and buffer_len + added > max_chars:
            chunks.append(" ".join(buffer))
            # Retain trailing sentence(s) that fit inside overlap_chars.
            overlap_buf: list[str] = []
            overlap_len = 0
            for prev in reversed(buffer):
                next_len = overlap_len + len(prev) + (1 if overlap_buf else 0)
                if next_len > overlap_chars:
                    break
                overlap_buf.insert(0, prev)
                overlap_len = next_len
            buffer = [*overlap_buf, sentence]
            buffer_len = sum(len(s) for s in buffer) + max(0, len(buffer) - 1)
        else:
            buffer.append(sentence)
            buffer_len += added

    if buffer:
        chunks.append(" ".join(buffer))
    return chunks


def chunk_document(
    record: DocumentRecord,
    *,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> list[DocumentChunk]:
    """Chunk a validated DocumentRecord while propagating provenance and ACLs."""
    text_segments = split_text_with_overlap(
        record.text,
        max_chars=max_chars,
        overlap_chars=overlap_chars,
    )
    chunks: list[DocumentChunk] = []
    for idx, display_segment in enumerate(text_segments):
        normalized_segment = normalize_for_search(display_segment, language=record.language)
        content_hash = compute_content_hash(record.id, record.page, display_segment)
        chunks.append(
            DocumentChunk(
                chunk_id=f"{record.id}::c{idx:03d}",
                document_id=record.id,
                title=record.title,
                source=record.source,
                source_ref=record.source_ref,
                language=record.language,
                department=record.department,
                status=record.status,
                version=record.version,
                family_id=record.family_id,
                date=record.date,
                access_roles=list(record.access_roles),
                page=record.page,
                chunk_index=idx,
                display_text=display_segment,
                normalized_text=normalized_segment,
                ocr_quality=record.ocr_quality,
                content_hash=content_hash,
            )
        )
    return chunks


def chunk_documents(
    records: Sequence[DocumentRecord],
    *,
    max_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> list[DocumentChunk]:
    """Chunk a collection of validated DocumentRecords into a flat ordered list."""
    all_chunks: list[DocumentChunk] = []
    for record in records:
        all_chunks.extend(chunk_document(record, max_chars=max_chars, overlap_chars=overlap_chars))
    return all_chunks
