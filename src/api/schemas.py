"""Canonical Pydantic v2 schemas for CAVT document and API contracts (Task 01 / Issue #2).

All fields use ``snake_case``, ISO dates, and language codes ``ar`` and ``en``.
Internal permission metadata (``access_roles``) is fail-closed on ingestion and
strictly excluded from all agent, UI, citation, and error responses.
"""

from __future__ import annotations

import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DocumentStatus = Literal["approved", "draft", "superseded", "unknown"]
LanguageCode = Literal["ar", "en"]
SourceName = Literal["DIWAN", "SHARED_FOLDERS"]
RoleName = Literal["staff", "manager", "admin"]
ReviewDecision = Literal["approve", "override", "reject"]
ErrorCode = Literal[
    "invalid_request",
    "unauthorized",
    "access_denied",
    "not_found",
    "rate_limited",
    "service_unavailable",
    "internal_error",
]

ALLOWED_ROLES: frozenset[str] = frozenset({"staff", "manager", "admin"})

# Strip invisible bidirectional override and zero-width characters to mitigate
# text spoofing and indirect prompt-injection obfuscation.
_INVISIBLE_CONTROL_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _sanitize_non_empty(value: str, *, field_name: str) -> str:
    """Strip invisible control characters and reject blank strings."""
    cleaned = _INVISIBLE_CONTROL_RE.sub("", value).strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


def _validate_iso_date(value: str) -> str:
    """Ensure ``YYYY-MM-DD`` ISO calendar date."""
    try:
        datetime.date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"date must be valid ISO YYYY-MM-DD, got {value!r}") from exc
    return value


def _validate_iso_timestamp(value: str) -> str:
    """Ensure ISO 8601 timestamp with timezone designator (e.g. ``Z`` or offset)."""
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"timestamp must be valid ISO 8601, got {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone information (UTC 'Z' or offset)")
    return value


class DocumentRecord(BaseModel):
    """Canonical internal source record matching ``contracts/document.json``.

    Enforces fail-closed ACLs: ``access_roles`` must be non-empty and contain
    only recognized ``RoleName`` values. Never serialize this model directly to
    UI responses or LLM prompts.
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
    access_roles: list[RoleName]
    page: int | None = Field(default=None, ge=1)
    text: str = Field(min_length=1)
    ocr_quality: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("id", "title", "source_ref", "department", "family_id", "text")
    @classmethod
    def _validate_text_fields(cls, value: str, info) -> str:
        return _sanitize_non_empty(value, field_name=info.field_name)

    @field_validator("date")
    @classmethod
    def _check_date(cls, value: str) -> str:
        return _validate_iso_date(value)

    @field_validator("access_roles")
    @classmethod
    def _validate_fail_closed_roles(cls, roles: list[RoleName]) -> list[RoleName]:
        if not roles:
            raise ValueError("access_roles must contain at least one authorized role (fail-closed)")
        deduplicated: list[RoleName] = list(dict.fromkeys(roles))
        unknown = [role for role in deduplicated if role not in ALLOWED_ROLES]
        if unknown:
            raise ValueError(f"Unsupported access_roles: {unknown}")
        return deduplicated


class AuthorizedDocument(BaseModel):
    """Safe authorized document projection with ``access_roles`` stripped."""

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

    @classmethod
    def from_record(cls, record: DocumentRecord) -> AuthorizedDocument:
        """Project an authorized ``DocumentRecord`` without internal permission metadata."""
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
        )


class SourceDocumentResponse(AuthorizedDocument):
    """Safe API payload for ``GET /documents/{document_id}`` after access re-check."""


class QueryRequest(BaseModel):
    """Client query payload matching ``contracts/query.json``.

    Strictly forbids client-supplied identity, roles, or access filters.
    """

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    language: LanguageCode = "ar"

    @field_validator("query")
    @classmethod
    def _check_query(cls, value: str) -> str:
        return _sanitize_non_empty(value, field_name="query")


class Citation(BaseModel):
    """Verifiable source citation matching ``contracts/response.json``."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    source: SourceName
    source_ref: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    status: DocumentStatus = "unknown"

    @field_validator("document_id", "source_ref")
    @classmethod
    def _check_identifiers(cls, value: str, info) -> str:
        return _sanitize_non_empty(value, field_name=info.field_name)


class FilingSuggestion(BaseModel):
    """Guide-backed filing recommendation requiring explicit human review."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1)
    owner_department: str = Field(min_length=1)
    folder: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    guide_ref: str = Field(min_length=1)
    rationale: str = Field(min_length=1)

    @field_validator("category", "owner_department", "folder", "guide_ref", "rationale")
    @classmethod
    def _check_fields(cls, value: str, info) -> str:
        return _sanitize_non_empty(value, field_name=info.field_name)

    @field_validator("tags")
    @classmethod
    def _check_tags(cls, tags: list[str]) -> list[str]:
        cleaned = [_sanitize_non_empty(tag, field_name="tags") for tag in tags]
        return list(dict.fromkeys(cleaned))


class QueryResponse(BaseModel):
    """Grounded response payload matching ``contracts/response.json``."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1)
    citations: list[Citation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    filing_suggestion: FilingSuggestion | None = None

    @field_validator("answer")
    @classmethod
    def _check_answer(cls, value: str) -> str:
        return _sanitize_non_empty(value, field_name="answer")


class ReviewDecisionRequest(BaseModel):
    """Client request for simulated human review of a filing suggestion (T5).

    Actor identity and reviewer role are derived exclusively from the verified
    server session and must never be accepted from client input.
    """

    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    decision: ReviewDecision
    confirmed: bool
    override: FilingSuggestion | None = None
    reason: str | None = None

    @field_validator("action_id", "document_id")
    @classmethod
    def _check_ids(cls, value: str, info) -> str:
        return _sanitize_non_empty(value, field_name=info.field_name)

    @field_validator("reason")
    @classmethod
    def _check_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _sanitize_non_empty(value, field_name="reason")

    @model_validator(mode="after")
    def _check_decision_rules(self) -> ReviewDecisionRequest:
        if self.decision in ("approve", "override") and not self.confirmed:
            raise ValueError("Explicit confirmation (confirmed=true) is required to apply a review")
        if self.decision == "override" and self.override is None:
            raise ValueError("override payload is required when decision is 'override'")
        if self.decision == "reject" and self.override is not None:
            raise ValueError("override payload must be omitted when decision is 'reject'")
        return self


class ReviewAuditRecord(BaseModel):
    """Minimal audit record produced by simulated human review (read-only sources)."""

    model_config = ConfigDict(extra="forbid")

    audit_id: str = Field(min_length=1)
    action_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    actor: str = Field(min_length=1)
    decision: ReviewDecision
    decided_at: str
    simulated: Literal[True] = True
    source_modified: Literal[False] = False
    applied_filing: FilingSuggestion | None = None

    @field_validator("audit_id", "action_id", "document_id", "actor")
    @classmethod
    def _check_ids(cls, value: str, info) -> str:
        return _sanitize_non_empty(value, field_name=info.field_name)

    @field_validator("decided_at")
    @classmethod
    def _check_decided_at(cls, value: str) -> str:
        return _validate_iso_timestamp(value)

    @model_validator(mode="after")
    def _check_audit_consistency(self) -> ReviewAuditRecord:
        if self.decision == "reject" and self.applied_filing is not None:
            raise ValueError("rejected reviews must not record an applied_filing")
        return self


class ErrorResponse(BaseModel):
    """Safe, non-leaking API error payload matching ``contracts/error.json``."""

    model_config = ConfigDict(extra="forbid")

    error_code: ErrorCode
    message: str = Field(min_length=1)

    @field_validator("message")
    @classmethod
    def _check_message(cls, value: str) -> str:
        return _sanitize_non_empty(value, field_name="message")
