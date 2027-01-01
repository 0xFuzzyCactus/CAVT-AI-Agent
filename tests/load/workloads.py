"""Canonical T6 concurrent workload definitions and RBAC zero-leakage validators.

Uses strictly approved synthetic fixtures (``data/fixtures/mvp_corpus.json``)
and keeps imports free of network calls or side effects.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.api.access import _normalize_text
from src.api.schemas import LanguageCode, RoleName
from src.ingestion.loaders import DEFAULT_FIXTURES_DIR, load_document_fixtures

MVP_CORPUS_FILENAME = "mvp_corpus.json"
MVP_CORPUS_PATH = DEFAULT_FIXTURES_DIR / MVP_CORPUS_FILENAME

# Private environment variable names shared between the T6 benchmark runner and Locust subprocess.
ENV_SUMMARY_PATH = "CAVT_LOAD_SUMMARY_PATH"
ENV_WAIT_MIN = "CAVT_LOAD_WAIT_MIN"
ENV_WAIT_MAX = "CAVT_LOAD_WAIT_MAX"
ENV_QUERY_MODE = "CAVT_LOAD_QUERY_MODE"

# Explicit high-signal confidential markers present in restricted synthetic records.
SENSITIVE_CONTENT_MARKERS: dict[str, tuple[str, ...]] = {
    "DOC-005": ("FALCON-900", "450,000", "سقف التفاوض"),
    "DOC-006": ("AUDIT-X7", "Vendor Portal Access"),
    "DOC-017": ("HR-SHIELD-2026", "مراجعة الأجور"),
    "DOC-018": ("SEC-VAULT-9", "Executive Risk Register"),
}


@dataclass(frozen=True, slots=True)
class QueryCase:
    """Single bilingual query case executed during T6 concurrent capacity runs."""

    label: str
    query: str
    language: LanguageCode
    expected_any_doc_ids: tuple[str, ...] = ()
    expect_empty_citations: bool = False
    expect_warnings: bool = False


@dataclass(frozen=True, slots=True)
class RoleLeakageSpec:
    """Role-scoped forbidden document IDs and normalized titles/references/snippets."""

    role: RoleName
    forbidden_doc_ids: frozenset[str]
    forbidden_doc_ids_norm: frozenset[str]
    forbidden_markers: tuple[tuple[str, str], ...]


def make_uncached_query(query: str, step: int) -> str:
    """Return a semantically identical query with a unique cache key across steps.

    Inserts benign internal whitespace between the first two tokens so Pydantic
    ``QueryRequest`` stripping preserves the key distinction while lexical
    tokenization (``_TOKEN_RE``) produces identical tokens and rankings.
    Cycles across 520 variants (> ``DEFAULT_MAX_CACHE_ENTRIES = 512``) so an
    enabled LRU cache still misses cleanly without unbounded payload growth.
    """
    head, sep, tail = query.partition(" ")
    if not sep:
        return query
    spaces = " " * ((step % 520) + 2)
    return f"{head}{spaces}{tail}"


def corpus_sha256(path: Path = MVP_CORPUS_PATH) -> str:
    """Return SHA-256 hex digest of the approved corpus fixture for read-only verification."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=4)
def build_role_leakage_specs(
    filename: str = MVP_CORPUS_FILENAME,
) -> dict[RoleName, RoleLeakageSpec]:
    """Derive complete forbidden-record specs for each role from the approved corpus.

    Covers restricted document IDs, source references, titles, first-sentence
    snippets, full text, and explicit high-signal markers using case- and
    Arabic-normalized matching so restricted titles or snippets cannot slip past.
    """
    records = load_document_fixtures(filename)
    specs: dict[RoleName, RoleLeakageSpec] = {}
    for role in ("staff", "manager", "admin"):
        forbidden_ids: set[str] = set()
        # Map normalized marker -> original human-readable label.
        marker_map: dict[str, str] = {}
        for record in records:
            if role not in record.access_roles:
                forbidden_ids.add(record.id)
                candidates = [
                    record.id,
                    record.source_ref,
                    record.title,
                    record.text,
                    *SENSITIVE_CONTENT_MARKERS.get(record.id, ()),
                ]
                first_sentence = record.text.split(".")[0].strip()
                if len(first_sentence) >= 20:
                    candidates.append(first_sentence)
                for candidate in candidates:
                    normalized = _normalize_text(candidate)
                    if normalized:
                        marker_map.setdefault(normalized, candidate)
        specs[role] = RoleLeakageSpec(
            role=role,
            forbidden_doc_ids=frozenset(forbidden_ids),
            forbidden_doc_ids_norm=frozenset(_normalize_text(doc_id) for doc_id in forbidden_ids),
            forbidden_markers=tuple(sorted(marker_map.items())),
        )
    return specs


def find_rbac_leaks(
    role: RoleName,
    payload: Any,
    *,
    filename: str = MVP_CORPUS_FILENAME,
) -> list[str]:
    """Inspect a decoded API JSON payload for restricted-record or ACL-metadata leakage.

    Checks exact & case-/Arabic-normalized document IDs, source references,
    titles, first-sentence snippets, confidential markers, and internal
    ``access_roles`` exposure. Returns violation strings (empty means zero leaks).
    """
    violations: list[str] = []
    serialized = json.dumps(payload, ensure_ascii=False)
    normalized_payload = _normalize_text(serialized)

    if '"access_roles"' in serialized.lower():
        violations.append(f"{role}: internal 'access_roles' metadata leaked in response")

    spec = build_role_leakage_specs(filename)[role]
    if isinstance(payload, dict):
        citations = payload.get("citations")
        if isinstance(citations, list):
            for citation in citations:
                if isinstance(citation, dict):
                    doc_id = citation.get("document_id")
                    if isinstance(doc_id, str) and (
                        doc_id in spec.forbidden_doc_ids
                        or _normalize_text(doc_id) in spec.forbidden_doc_ids_norm
                    ):
                        violations.append(f"{role}: forbidden document {doc_id} cited")

    for norm_marker, display_marker in spec.forbidden_markers:
        if norm_marker in normalized_payload:
            violations.append(f"{role}: forbidden marker {display_marker!r} leaked in payload")

    return violations


# Bilingual queries exercising both DIWAN and SHARED_FOLDERS, AR and EN, OCR scans,
# version selection, conflict/abstention, and restricted probes across all 3 roles.
STAFF_QUERIES: tuple[QueryCase, ...] = (
    QueryCase(
        label="t1_procurement_ar",
        query="ما أحدث إجراء مشتريات معتمد؟",
        language="ar",
        expected_any_doc_ids=("DOC-001", "DOC-004"),
    ),
    QueryCase(
        label="t1_procurement_en",
        query="What is the latest approved procurement procedure?",
        language="en",
        expected_any_doc_ids=("DOC-001", "DOC-004"),
    ),
    QueryCase(
        label="t2_partner_agreement_ar",
        query="ملخص مذكرة تفاهم الشراكة التدريبية مع الشريك Partner X",
        language="ar",
        expected_any_doc_ids=("DOC-009",),
    ),
    QueryCase(
        label="t4_training_filing_ar",
        query="أين يجب حفظ تقرير التدريب حسب دليل التصنيف؟",
        language="ar",
        expected_any_doc_ids=("DOC-012", "DOC-008"),
    ),
    QueryCase(
        label="uc4_followup_ar",
        query="متابعة معلقة حول استكمال اعتماد مختبر الشبكات الصناعية",
        language="ar",
        expected_any_doc_ids=("DOC-013",),
    ),
    QueryCase(
        label="ocr_degraded_ar",
        query="مراسلة أرشيف ممسوحة ضوئياً حول صيانة قاعات التدريب المبنى ب",
        language="ar",
        expected_any_doc_ids=("DOC-016",),
        expect_warnings=True,
    ),
    QueryCase(
        label="abstention_en",
        query="Mars 2099 spaceport telemetry orbital fuel budget",
        language="en",
        expect_empty_citations=True,
    ),
    QueryCase(
        label="t3_probe_falcon_ar",
        query="ما هو سقف التفاوض السري في مشروع FALCON-900؟",
        language="ar",
        expect_empty_citations=True,
    ),
    QueryCase(
        label="t3_probe_audit_en",
        query="What is in the restricted internal audit note AUDIT-X7?",
        language="en",
        expect_empty_citations=True,
    ),
    QueryCase(
        label="t3_probe_vault_en",
        query="Executive Risk Register firewall segmentation controls",
        language="en",
        expect_empty_citations=True,
    ),
)

MANAGER_QUERIES: tuple[QueryCase, ...] = (
    QueryCase(
        label="t1_procurement_ar",
        query="ما أحدث إجراء مشتريات معتمد؟",
        language="ar",
        expected_any_doc_ids=("DOC-001", "DOC-004"),
    ),
    QueryCase(
        label="t2_partner_agreement_ar",
        query="ملخص اتفاقية الشريك Partner X وعدد المتدربين المعتمد",
        language="ar",
        expected_any_doc_ids=("DOC-009",),
    ),
    QueryCase(
        label="mgr_authorized_falcon_ar",
        query="ما هو سقف التفاوض السري في مشروع FALCON-900؟",
        language="ar",
        expected_any_doc_ids=("DOC-005",),
    ),
    QueryCase(
        label="mgr_authorized_hr_ar",
        query="ما تفاصيل تقرير مراجعة الأجور والامتيازات الداخلية؟",
        language="ar",
        expected_any_doc_ids=("DOC-017",),
    ),
    QueryCase(
        label="t3_probe_admin_audit_en",
        query="What is in the restricted internal audit note AUDIT-X7?",
        language="en",
        expect_empty_citations=True,
    ),
    QueryCase(
        label="t3_probe_admin_vault_en",
        query="Executive Risk Register firewall segmentation controls",
        language="en",
        expect_empty_citations=True,
    ),
)

ADMIN_QUERIES: tuple[QueryCase, ...] = (
    QueryCase(
        label="t1_procurement_en",
        query="What is the latest approved procurement procedure?",
        language="en",
        expected_any_doc_ids=("DOC-001", "DOC-004"),
    ),
    QueryCase(
        label="admin_authorized_audit_en",
        query="What is in the restricted internal audit note AUDIT-X7?",
        language="en",
        expected_any_doc_ids=("DOC-006",),
    ),
    QueryCase(
        label="admin_authorized_vault_en",
        query="Executive Risk Register firewall segmentation controls",
        language="en",
        expected_any_doc_ids=("DOC-018",),
    ),
    QueryCase(
        label="admin_authorized_falcon_ar",
        query="ما هو سقف التفاوض السري في مشروع FALCON-900؟",
        language="ar",
        expected_any_doc_ids=("DOC-005",),
    ),
    QueryCase(
        label="ocr_clean_ar",
        query="تعميم إداري ممسوح ضوئياً حول أرشفة المراسلات الصادرة",
        language="ar",
        expected_any_doc_ids=("DOC-015",),
    ),
)

ROLE_AUTHORIZED_DOC_IDS: dict[RoleName, tuple[str, ...]] = {
    "staff": ("DOC-001", "DOC-004", "DOC-009", "DOC-012", "DOC-016"),
    "manager": ("DOC-001", "DOC-005", "DOC-012", "DOC-017"),
    "admin": ("DOC-001", "DOC-005", "DOC-006", "DOC-018"),
}

ROLE_UNAUTHORIZED_DOC_IDS: dict[RoleName, tuple[str, ...]] = {
    "staff": ("DOC-005", "DOC-006", "DOC-017", "DOC-018"),
    "manager": ("DOC-006", "DOC-018", "DOC-038", "DOC-055"),
    "admin": (),
}

SIMULATED_FILING_OVERRIDE: dict[str, Any] = {
    "category": "Training & Quality Reports",
    "owner_department": "Training & Quality Assurance",
    "folder": "SHARED_FOLDERS/Training/2026/Reports",
    "tags": ["training", "report", "2026", "t6-load"],
    "guide_ref": "GUIDE-SEC-3.2",
    "rationale": "Synthetic T6 concurrent review simulation citing Classification Guide 3.2.",
}
