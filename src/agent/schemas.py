"""Typed schemas matching the shared contracts under contracts/.

All fields follow snake_case, ISO dates, and language codes ``ar`` and ``en``.
Missing approval statuses remain ``unknown`` rather than being guessed.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DocumentStatus = Literal["approved", "draft", "superseded", "unknown"]
LanguageCode = Literal["ar", "en"]
SourceName = Literal["DIWAN", "SHARED_FOLDERS"]


class DocumentRecord(BaseModel):
    """Internal authorized record matching contracts/document.json."""

    id: str
    title: str
    source: str
    source_ref: str
    language: LanguageCode
    department: str
    status: DocumentStatus = "unknown"
    version: int = Field(default=1, ge=1)
    family_id: str
    date: str
    access_roles: list[str] = Field(default_factory=list)
    page: int | None = Field(default=None, ge=1)
    text: str
    ocr_quality: float | None = Field(default=None, ge=0.0, le=1.0)


class AuthorizedEvidence(BaseModel):
    """Authorized document snippet with retrieval and reranking scores.

    Excludes ``access_roles`` so internal permission metadata never leaks to UI
    responses or prompts.
    """

    id: str
    title: str
    source: str
    source_ref: str
    language: LanguageCode
    department: str
    status: DocumentStatus = "unknown"
    version: int = Field(default=1, ge=1)
    family_id: str
    date: str
    page: int | None = Field(default=None, ge=1)
    text: str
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


class Citation(BaseModel):
    """Verifiable source citation matching contracts/response.json."""

    document_id: str
    source: str
    source_ref: str
    page: int | None = Field(default=None, ge=1)
    status: DocumentStatus = "unknown"


class FilingSuggestion(BaseModel):
    """Guide-backed filing recommendation requiring explicit human review."""

    category: str
    owner_department: str
    folder: str
    tags: list[str] = Field(default_factory=list)
    guide_ref: str
    rationale: str
    requires_human_approval: bool = True
    editable_by_reviewer: bool = True


class QueryRequest(BaseModel):
    """Planned request payload matching contracts/query.json (no client roles)."""

    query: str = Field(min_length=1)
    language: LanguageCode = "ar"


class AgentResponse(BaseModel):
    """Grounded response payload matching contracts/response.json."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    filing_suggestion: FilingSuggestion | None = None
