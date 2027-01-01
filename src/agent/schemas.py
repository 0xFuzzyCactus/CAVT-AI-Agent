"""Typed schemas aligned directly with the canonical contracts in ``src/api/schemas.py``.

Re-exports the strict fail-closed models from ``src.api.schemas`` (Task 01 /
PR #28) so Member A (AI), Member B (Systems), and Member C (Data & UI) share a
single source of truth with ``extra="forbid"``, non-empty ``access_roles``, and
validated ``SourceName`` values.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from src.api.schemas import (
    Citation,
    DocumentRecord,
    DocumentStatus,
    FilingSuggestion,
    LanguageCode,
    QueryRequest,
    QueryResponse,
    RoleName,
    SourceName,
)

# Alias preserving backward compatibility inside src/agent/ while sharing the
# exact strict 4-key contract from src/api/schemas.py.
AgentResponse = QueryResponse


class AuthorizedEvidence(BaseModel):
    """Authorized document snippet with retrieval and reranking scores.

    Excludes ``access_roles`` so internal permission metadata never leaks to UI
    responses or prompts.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    source: SourceName
    source_ref: str = Field(min_length=1)
    language: LanguageCode
    department: str = Field(min_length=1)
    status: DocumentStatus = "unknown"
    version: int = Field(default=1, ge=1)
    family_id: str = Field(min_length=1)
    date: str
    page: int | None = Field(default=None, ge=1)
    text: str = Field(min_length=1)
    ocr_quality: float | None = Field(default=None, ge=0.0, le=1.0)
    similarity_score: float = 0.0
    rerank_score: float = 0.0

    @classmethod
    def from_record(
        cls,
        record: DocumentRecord,
        *,
        similarity_score: float,
        rerank_score: float | None = None,
    ) -> AuthorizedEvidence:
        """Convert an authorized DocumentRecord into scored evidence without access_roles."""
        return cls(
            id=record.id,
            title=record.title,
            source=record.source,
            source_ref=record.source_ref,
            language=record.language,
            department=record.department,
            status=record.status,
            version=record.version,
            family_id=record.family_id,
            date=record.date,
            page=record.page,
            text=record.text,
            ocr_quality=record.ocr_quality,
            similarity_score=similarity_score,
            rerank_score=similarity_score if rerank_score is None else rerank_score,
        )


__all__ = [
    "AgentResponse",
    "AuthorizedEvidence",
    "Citation",
    "DocumentRecord",
    "DocumentStatus",
    "FilingSuggestion",
    "LanguageCode",
    "QueryRequest",
    "QueryResponse",
    "RoleName",
    "SourceName",
]
