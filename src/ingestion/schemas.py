"""Strict, fail-closed data schemas for document ingestion and QA fixtures.

All field names follow snake_case and mirror ``contracts/document.json`` as well
as the shared agent schemas so ingestion outputs align cleanly across A, B, and C.
"""

from __future__ import annotations

import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentStatus = Literal["approved", "draft", "superseded", "unknown"]
LanguageCode = Literal["ar", "en"]
SourceName = Literal["DIWAN", "SHARED_FOLDERS"]
RoleName = Literal["staff", "manager", "admin"]
TestId = Literal["T1", "T2", "T3", "T4", "T5", "T6"]

ALLOWED_ROLES: frozenset[str] = frozenset({"staff", "manager", "admin"})

# Dangerous Unicode bidirectional overrides and zero-width characters often used
# in text spoofing or indirect prompt-injection obfuscation.
_DANGEROUS_CONTROL_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def _sanitize_untrusted_text(value: str, *, field_name: str) -> str:
    """Strip invisible bidi/zero-width characters and reject empty strings."""
    cleaned = _DANGEROUS_CONTROL_RE.sub("", value).strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty after sanitization")
    return cleaned


class DocumentRecord(BaseModel):
    """Canonical internal document record validated with fail-closed security rules."""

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

    @field_validator("id", "source_ref", "department", "family_id")
    @classmethod
    def _validate_identifier(cls, value: str, info) -> str:
        return _sanitize_untrusted_text(value, field_name=info.field_name)

    @field_validator("title", "text")
    @classmethod
    def _validate_text(cls, value: str, info) -> str:
        return _sanitize_untrusted_text(value, field_name=info.field_name)

    @field_validator("date")
    @classmethod
    def _validate_iso_date(cls, value: str) -> str:
        try:
            datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"date must be valid ISO YYYY-MM-DD, got {value!r}") from exc
        return value

    @field_validator("access_roles")
    @classmethod
    def _validate_fail_closed_roles(cls, roles: list[RoleName]) -> list[RoleName]:
        """Enforce fail-closed RBAC: every ingested record must declare explicit roles."""
        if not roles:
            raise ValueError(
                "Fail-closed ACL violation: access_roles must contain at least one authorized role"
            )
        # Preserve deterministic ordering while removing accidental duplicates.
        deduplicated: list[RoleName] = list(dict.fromkeys(roles))
        unknown = [role for role in deduplicated if role not in ALLOWED_ROLES]
        if unknown:
            raise ValueError(f"Unsupported access_roles: {unknown}")
        return deduplicated


class ExpectedQueryCase(BaseModel):
    """Ground-truth evaluation case linking queries, roles, and expected/forbidden docs."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    test_id: TestId
    query: str = Field(min_length=1)
    language: LanguageCode
    role: RoleName
    expected_document_ids: list[str] = Field(default_factory=list)
    forbidden_document_ids: list[str] = Field(default_factory=list)
    expected_status: DocumentStatus | None = None
    notes: str = Field(min_length=1)

    @field_validator("query", "notes")
    @classmethod
    def _validate_non_empty(cls, value: str, info) -> str:
        return _sanitize_untrusted_text(value, field_name=info.field_name)
