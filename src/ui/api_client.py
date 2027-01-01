"""HTTP API client obeying contracts/query.json and contracts/response.json strictly.

Security invariant: the UI NEVER sends client-supplied roles or access_roles.
Identity and RBAC permissions are resolved exclusively on the backend server.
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


def api_base_url() -> str:
    """Read configured FastAPI base URL without trailing slash."""
    return os.environ.get("CAVT_API_URL", DEFAULT_API_URL).rstrip("/")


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
    base = (api_url or api_base_url()).rstrip("/")
    started = time.perf_counter()

    try:
        response = httpx.post(
            f"{base}/query",
            json=request_payload,
            timeout=15,
            trust_env=False,
        )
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

    # If the API is up but POST /query is not implemented yet, fall back honestly to contract mode.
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
