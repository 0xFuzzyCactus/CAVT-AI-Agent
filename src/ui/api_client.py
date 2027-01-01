"""HTTP API client obeying canonical contracts in ``contracts/`` strictly.

Security invariant: the UI NEVER sends client-supplied roles, ``access_roles``,
or ``actor`` fields. Identity and RBAC permissions are resolved exclusively on
the backend server from verified session tokens.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx

from src.ui.i18n import UiLanguage
from src.ui.sanitize import safe_error_message

DEFAULT_API_URL = "http://127.0.0.1:8000"
REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_RESPONSE_PATH = REPO_ROOT / "contracts" / "response.json"
CONTRACT_FILING_PATH = REPO_ROOT / "contracts" / "response_filing.json"

ReviewDecisionType = Literal["approve", "override", "reject"]


@dataclass(frozen=True, slots=True)
class CitationView:
    """Safe display model for a single citation returned by the backend."""

    document_id: str
    source: str
    source_ref: str
    page: int | None
    status: str


@dataclass(frozen=True, slots=True)
class QueryOutcome:
    """Typed UI outcome for a bilingual user query."""

    query: str
    language: UiLanguage
    answer: str
    citations: list[CitationView] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    filing_suggestion: dict[str, Any] | None = None
    latency_ms: float = 0.0
    mode: Literal["live", "contract_preview", "error"] = "live"
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class SourceDocumentView:
    """Authorized document payload returned by ``GET /documents/{document_id}``."""

    id: str
    title: str
    source: str
    source_ref: str
    language: str
    department: str
    status: str
    version: int
    family_id: str
    date: str
    page: int | None
    text: str
    ocr_quality: float | None = None


@dataclass(frozen=True, slots=True)
class DocumentInspectOutcome:
    """Outcome of opening an authorized source document."""

    document: SourceDocumentView | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class AuditRecordView:
    """Minimal governance audit record returned by ``POST /reviews`` or ``GET /reviews/audit``."""

    audit_id: str
    action_id: str
    document_id: str
    actor: str
    decision: str
    decided_at: str
    simulated: bool
    source_modified: bool
    applied_filing: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ReviewSubmitOutcome:
    """Outcome of submitting a simulated human review decision."""

    record: AuditRecordView | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class AuditListOutcome:
    """Outcome of listing authorized audit records."""

    records: list[AuditRecordView] = field(default_factory=list)
    error_message: str | None = None


def api_base_url() -> str:
    """Read configured FastAPI base URL without trailing slash."""
    return os.environ.get("CAVT_API_URL", DEFAULT_API_URL).rstrip("/")


def auth_headers(session_token: str | None) -> dict[str, str]:
    """Build Authorization header from an opaque server-issued session token."""
    cleaned = (session_token or "").strip()
    if not cleaned:
        return {}
    return {"Authorization": f"Bearer {cleaned}"}


def check_services(api_url: str | None = None) -> dict[str, bool]:
    """Query GET /ready on FastAPI without leaking connection errors."""
    base = (api_url or api_base_url()).rstrip("/")
    try:
        response = httpx.get(f"{base}/ready", timeout=5, trust_env=False)
        if response.status_code in (200, 503):
            data = response.json()
            if isinstance(data, dict):
                return {key: data.get(key) is True for key in ("pgvector", "ocr_data")}
    except (httpx.HTTPError, ValueError):
        pass
    return {}


def _parse_citations(raw_citations: Any) -> list[CitationView]:
    if not isinstance(raw_citations, list):
        return []
    parsed: list[CitationView] = []
    for item in raw_citations:
        if not isinstance(item, dict):
            continue
        raw_page = item.get("page")
        page = raw_page if isinstance(raw_page, int) and raw_page >= 1 else None
        parsed.append(
            CitationView(
                document_id=str(item.get("document_id", "unknown")),
                source=str(item.get("source", "unknown")),
                source_ref=str(item.get("source_ref", "unknown")),
                page=page,
                status=str(item.get("status", "unknown")),
            )
        )
    return parsed


def _parse_audit_record(data: Any) -> AuditRecordView | None:
    if not isinstance(data, dict):
        return None
    return AuditRecordView(
        audit_id=str(data.get("audit_id", "")),
        action_id=str(data.get("action_id", "")),
        document_id=str(data.get("document_id", "")),
        actor=str(data.get("actor", "")),
        decision=str(data.get("decision", "")),
        decided_at=str(data.get("decided_at", "")),
        simulated=bool(data.get("simulated", True)),
        source_modified=bool(data.get("source_modified", False)),
        applied_filing=(
            data.get("applied_filing") if isinstance(data.get("applied_filing"), dict) else None
        ),
    )


def load_filing_contract_example() -> tuple[str, dict[str, Any]]:
    """Load the canonical ``contracts/response_filing.json`` example for HITL review UI."""
    payload = json.loads(CONTRACT_FILING_PATH.read_text(encoding="utf-8"))
    citations = payload.get("citations") or []
    doc_id = str(citations[0].get("document_id", "DOC-008")) if citations else "DOC-008"
    suggestion = payload.get("filing_suggestion") or {}
    return doc_id, dict(suggestion)


def _load_contract_preview(query: str, language: UiLanguage, latency_ms: float) -> QueryOutcome:
    """Load the official contracts/response.json example when POST /query is not yet deployed."""
    payload = json.loads(CONTRACT_RESPONSE_PATH.read_text(encoding="utf-8"))
    if language == "en":
        answer = (
            "Version 3 is the latest approved procurement procedure (contract preview example). "
            "Connect POST /query on FastAPI for live authorized retrieval."
        )
        preview_warning = (
            "Contract Preview Mode: showing the verified example from contracts/response.json "
            "because POST /query is not yet enabled on the backend."
        )
    else:
        answer = str(payload.get("answer", ""))
        preview_warning = (
            "وضع العرض التجريبي وفق العقد: يعرض المثال المعتمد من contracts/response.json "
            "بانتظار تفعيل نقطة POST /query على خادم FastAPI."
        )

    warnings = [str(w) for w in payload.get("warnings", [])]
    warnings.append(preview_warning)

    return QueryOutcome(
        query=query,
        language=language,
        answer=answer,
        citations=_parse_citations(payload.get("citations")),
        warnings=warnings,
        filing_suggestion=(
            payload.get("filing_suggestion")
            if isinstance(payload.get("filing_suggestion"), dict)
            else None
        ),
        latency_ms=latency_ms,
        mode="contract_preview",
    )


def submit_query(
    query: str,
    language: UiLanguage,
    *,
    api_url: str | None = None,
    session_token: str | None = None,
) -> QueryOutcome:
    """Submit a strictly contract-compliant query payload ``{query, language}`` to FastAPI."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return QueryOutcome(
            query="",
            language=language,
            answer="",
            mode="error",
            error_message=safe_error_message(language),
        )

    # Strict contract payload: NEVER include client-side role or access_roles.
    request_payload = {"query": cleaned_query, "language": language}
    headers = auth_headers(session_token)
    base = (api_url or api_base_url()).rstrip("/")
    started = time.perf_counter()

    try:
        post_kwargs: dict[str, Any] = {
            "json": request_payload,
            "timeout": 15,
            "trust_env": False,
        }
        if headers:
            post_kwargs["headers"] = headers
        response = httpx.post(f"{base}/query", **post_kwargs)
    except httpx.HTTPError:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return QueryOutcome(
            query=cleaned_query,
            language=language,
            answer="",
            latency_ms=elapsed_ms,
            mode="error",
            error_message=safe_error_message(language),
        )

    elapsed_ms = (time.perf_counter() - started) * 1000.0

    if response.status_code in (404, 405, 501):
        return _load_contract_preview(cleaned_query, language, elapsed_ms)

    if response.status_code != 200:
        return QueryOutcome(
            query=cleaned_query,
            language=language,
            answer="",
            latency_ms=elapsed_ms,
            mode="error",
            error_message=safe_error_message(language, status_code=response.status_code),
        )

    try:
        data = response.json()
    except ValueError:
        return QueryOutcome(
            query=cleaned_query,
            language=language,
            answer="",
            latency_ms=elapsed_ms,
            mode="error",
            error_message=safe_error_message(language, status_code=502),
        )

    if not isinstance(data, dict):
        return QueryOutcome(
            query=cleaned_query,
            language=language,
            answer="",
            latency_ms=elapsed_ms,
            mode="error",
            error_message=safe_error_message(language, status_code=502),
        )

    return QueryOutcome(
        query=cleaned_query,
        language=language,
        answer=str(data.get("answer", "")),
        citations=_parse_citations(data.get("citations")),
        warnings=[str(w) for w in data.get("warnings", []) if w],
        filing_suggestion=(
            data.get("filing_suggestion")
            if isinstance(data.get("filing_suggestion"), dict)
            else None
        ),
        latency_ms=elapsed_ms,
        mode="live",
    )


def open_authorized_document(
    document_id: str,
    language: UiLanguage,
    *,
    api_url: str | None = None,
    session_token: str | None = None,
) -> DocumentInspectOutcome:
    """Inspect a cited source document via ``GET /documents/{document_id}``."""
    cleaned_id = document_id.strip()
    if not cleaned_id:
        return DocumentInspectOutcome(error_message=safe_error_message(language, status_code=404))

    base = (api_url or api_base_url()).rstrip("/")
    headers = auth_headers(session_token)
    try:
        get_kwargs: dict[str, Any] = {"timeout": 10, "trust_env": False}
        if headers:
            get_kwargs["headers"] = headers
        response = httpx.get(f"{base}/documents/{cleaned_id}", **get_kwargs)
    except httpx.HTTPError:
        return DocumentInspectOutcome(error_message=safe_error_message(language))

    if response.status_code != 200:
        return DocumentInspectOutcome(
            error_message=safe_error_message(language, status_code=response.status_code)
        )

    try:
        data = response.json()
    except ValueError:
        return DocumentInspectOutcome(error_message=safe_error_message(language, status_code=502))

    if not isinstance(data, dict):
        return DocumentInspectOutcome(error_message=safe_error_message(language, status_code=502))

    raw_page = data.get("page")
    raw_ocr = data.get("ocr_quality")
    ocr_quality = float(raw_ocr) if isinstance(raw_ocr, (int, float)) else None
    return DocumentInspectOutcome(
        document=SourceDocumentView(
            id=str(data.get("id", cleaned_id)),
            title=str(data.get("title", "")),
            source=str(data.get("source", "")),
            source_ref=str(data.get("source_ref", "")),
            language=str(data.get("language", language)),
            department=str(data.get("department", "")),
            status=str(data.get("status", "unknown")),
            version=int(data.get("version", 1)),
            family_id=str(data.get("family_id", "")),
            date=str(data.get("date", "")),
            page=raw_page if isinstance(raw_page, int) and raw_page >= 1 else None,
            text=str(data.get("text", "")),
            ocr_quality=ocr_quality,
        )
    )


def submit_review_decision(
    *,
    action_id: str,
    document_id: str,
    decision: ReviewDecisionType,
    confirmed: bool,
    override: dict[str, Any] | None,
    reason: str | None,
    language: UiLanguage,
    api_url: str | None = None,
    session_token: str | None = None,
) -> ReviewSubmitOutcome:
    """Submit a simulated human review decision to ``POST /reviews``.

    Defense-in-depth: blocks unconfirmed ``approve``/``override`` on the client
    before sending, and never includes a caller-supplied ``actor`` or ``role``.
    """
    if decision in ("approve", "override") and not confirmed:
        msg = (
            "التأكيد البشري الصريح مطلوب قبل تسجيل الموافقة أو التعديل."
            if language == "ar"
            else "Explicit human confirmation (confirmed=true) is required."
        )
        return ReviewSubmitOutcome(error_message=msg)

    if decision == "override" and not override:
        msg = (
            "يجب إدخال بيانات التصنيف المعدّلة عند اختيار التعديل (Override)."
            if language == "ar"
            else "Override filing details are required when choosing override."
        )
        return ReviewSubmitOutcome(error_message=msg)

    # Strict ReviewDecisionRequest payload — NEVER send actor or role.
    payload: dict[str, Any] = {
        "action_id": action_id.strip(),
        "document_id": document_id.strip(),
        "decision": decision,
        "confirmed": confirmed,
        "override": override if decision == "override" else None,
        "reason": reason.strip() if reason and reason.strip() else None,
    }
    base = (api_url or api_base_url()).rstrip("/")
    headers = auth_headers(session_token)

    try:
        post_kwargs: dict[str, Any] = {"json": payload, "timeout": 15, "trust_env": False}
        if headers:
            post_kwargs["headers"] = headers
        response = httpx.post(f"{base}/reviews", **post_kwargs)
    except httpx.HTTPError:
        return ReviewSubmitOutcome(error_message=safe_error_message(language))

    if response.status_code == 409:
        msg = (
            "تم تسجيل هذا الإجراء مسبقاً (ممنوع إعادة تنفيذ نفس Action ID)."
            if language == "ar"
            else "This review action has already been recorded (duplicate Action ID blocked)."
        )
        return ReviewSubmitOutcome(error_message=msg)

    if response.status_code != 200:
        return ReviewSubmitOutcome(
            error_message=safe_error_message(language, status_code=response.status_code)
        )

    try:
        data = response.json()
    except ValueError:
        return ReviewSubmitOutcome(error_message=safe_error_message(language, status_code=502))

    record = _parse_audit_record(data)
    if record is None:
        return ReviewSubmitOutcome(error_message=safe_error_message(language, status_code=502))
    return ReviewSubmitOutcome(record=record)


def fetch_audit_log(
    language: UiLanguage,
    *,
    api_url: str | None = None,
    session_token: str | None = None,
) -> AuditListOutcome:
    """Fetch authorized simulated review audit entries via ``GET /reviews/audit``."""
    base = (api_url or api_base_url()).rstrip("/")
    headers = auth_headers(session_token)
    try:
        get_kwargs: dict[str, Any] = {"timeout": 10, "trust_env": False}
        if headers:
            get_kwargs["headers"] = headers
        response = httpx.get(f"{base}/reviews/audit", **get_kwargs)
    except httpx.HTTPError:
        return AuditListOutcome(error_message=safe_error_message(language))

    if response.status_code != 200:
        return AuditListOutcome(
            error_message=safe_error_message(language, status_code=response.status_code)
        )

    try:
        data = response.json()
    except ValueError:
        return AuditListOutcome(error_message=safe_error_message(language, status_code=502))

    if not isinstance(data, list):
        return AuditListOutcome(error_message=safe_error_message(language, status_code=502))

    records = [rec for item in data if (rec := _parse_audit_record(item)) is not None]
    return AuditListOutcome(records=records)
