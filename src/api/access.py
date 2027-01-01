"""Fail-closed RBAC filtering, scoped caching, and authorized retrieval service.

All permission checks run strictly BEFORE ranking, context construction,
caching, or direct source opening. Unauthorized callers learn nothing about
restricted titles, snippets, IDs, counts, or existence.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections import OrderedDict
from collections.abc import Sequence

from src.api.auth import SessionUser
from src.api.schemas import (
    AuthorizedDocument,
    Citation,
    DocumentRecord,
    LanguageCode,
    QueryRequest,
    QueryResponse,
    SourceDocumentResponse,
)
from src.connectors.base import ReadOnlyConnector
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector

LOW_OCR_THRESHOLD = 0.75
DEFAULT_MAX_CACHE_ENTRIES = 512

_ARABIC_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670]")
_TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06ff]+(?:-[a-z0-9\u0600-\u06ff]+)*")
_CODE_TOKEN_RE = re.compile(r"\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)[a-z0-9]+-[a-z0-9]+\b")
_ARABIC_NORM_TABLE = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ـ": "",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
    }
)

# Lightweight bilingual concept bridges for offline authorized retrieval before
# Member A's embedding retriever is wired in Issue #7.
_BILINGUAL_SYNONYMS: dict[str, frozenset[str]] = {
    "مشتريات": frozenset({"procurement", "purchase", "purchases"}),
    "المشتريات": frozenset({"procurement", "purchase", "purchases"}),
    "اجراء": frozenset({"procedure", "policy"}),
    "اجراءات": frozenset({"procedure", "procedures", "policy"}),
    "معتمد": frozenset({"approved"}),
    "معتمد؟": frozenset({"approved"}),
    "مسوده": frozenset({"draft"}),
    "تدريب": frozenset({"training"}),
    "تقرير": frozenset({"report", "reports"}),
    "حفظ": frozenset({"filing", "file", "folder"}),
    "تصنيف": frozenset({"classification", "guide"}),
    "procurement": frozenset({"مشتريات", "المشتريات"}),
    "procedure": frozenset({"اجراء", "اجراءات"}),
    "approved": frozenset({"معتمد", "المعتمد", "المعتمده"}),
    "training": frozenset({"تدريب", "التدريب"}),
    "filing": frozenset({"حفظ", "تصنيف"}),
}

_STOP_TOKENS: frozenset[str] = frozenset(
    {
        "ما",
        "هو",
        "هي",
        "في",
        "من",
        "على",
        "عن",
        "الى",
        "احدث",
        "ماهي",
        "what",
        "is",
        "the",
        "a",
        "an",
        "of",
        "in",
        "on",
        "to",
        "for",
        "be",
        "where",
        "should",
        "latest",
    }
)


def _normalize_text(text: str) -> str:
    cleaned = unicodedata.normalize("NFKC", text)
    cleaned = _ARABIC_DIACRITICS_RE.sub("", cleaned)
    cleaned = cleaned.translate(_ARABIC_NORM_TABLE)
    return cleaned.lower()


def _tokenize(text: str) -> set[str]:
    normalized = _normalize_text(text)
    tokens: set[str] = set()
    for token in _TOKEN_RE.findall(normalized):
        if token in _STOP_TOKENS or len(token) < 2:
            continue
        tokens.add(token)
        if token.startswith("ال") and len(token) > 3:
            tokens.add(token[2:])
    return tokens


def _expand_query_tokens(query: str) -> set[str]:
    base = _tokenize(query)
    expanded = set(base)
    for token in base:
        expanded.update(_BILINGUAL_SYNONYMS.get(token, ()))
    return expanded


def _is_authorized(session: SessionUser, record: DocumentRecord) -> bool:
    """Fail-closed RBAC check: deny missing/empty roles or inactive sessions."""
    if not session.active or not session.roles or not record.access_roles:
        return False
    return bool(session.roles.intersection(record.access_roles))


class AuthorizedRepository:
    """Permission-enforcing gateway over read-only DIWAN and Shared Folders connectors."""

    def __init__(
        self,
        connectors: Sequence[ReadOnlyConnector] | None = None,
        *,
        max_cache_entries: int = DEFAULT_MAX_CACHE_ENTRIES,
    ) -> None:
        if isinstance(max_cache_entries, bool) or max_cache_entries < 0:
            raise ValueError("max_cache_entries must be >= 0")
        self._connectors: tuple[ReadOnlyConnector, ...] = (
            tuple(connectors)
            if connectors is not None
            else (DiwanReadOnlyConnector(), SharedFoldersReadOnlyConnector())
        )
        self._max_cache_entries = max_cache_entries
        self._cache_lock = threading.RLock()
        self._query_cache: OrderedDict[
            tuple[str, frozenset[str], int, str, LanguageCode, int],
            QueryResponse,
        ] = OrderedDict()

    @property
    def connectors(self) -> tuple[ReadOnlyConnector, ...]:
        return self._connectors

    @property
    def cache_size(self) -> int:
        """Return the current number of cached identity-scoped query responses."""
        with self._cache_lock:
            return len(self._query_cache)

    def clear_cache(self) -> None:
        """Evict all cached identity-scoped query responses."""
        with self._cache_lock:
            self._query_cache.clear()

    def _get_cached(
        self,
        cache_key: tuple[str, frozenset[str], int, str, LanguageCode, int],
    ) -> QueryResponse | None:
        if self._max_cache_entries == 0:
            return None
        with self._cache_lock:
            cached = self._query_cache.get(cache_key)
            if cached is None:
                return None
            self._query_cache.move_to_end(cache_key)
            return cached.model_copy(deep=True)

    def _put_cached(
        self,
        cache_key: tuple[str, frozenset[str], int, str, LanguageCode, int],
        response: QueryResponse,
    ) -> None:
        if self._max_cache_entries == 0:
            return
        with self._cache_lock:
            self._query_cache[cache_key] = response.model_copy(deep=True)
            self._query_cache.move_to_end(cache_key)
            while len(self._query_cache) > self._max_cache_entries:
                self._query_cache.popitem(last=False)

    def _all_records(self) -> list[DocumentRecord]:
        records: list[DocumentRecord] = []
        for connector in self._connectors:
            records.extend(connector.list_records())
        return records

    def list_authorized_documents(self, session: SessionUser) -> list[AuthorizedDocument]:
        """Return only documents permitted for ``session``, with ``access_roles`` stripped."""
        if not session.active or not session.roles:
            return []
        return [
            AuthorizedDocument.from_record(record)
            for record in self._all_records()
            if _is_authorized(session, record)
        ]

    def get_authorized_document(
        self,
        session: SessionUser,
        document_id: str,
    ) -> SourceDocumentResponse | None:
        """Re-check live permissions before opening a cited record (existence-masked)."""
        if not session.active or not session.roles:
            return None
        for connector in self._connectors:
            record = connector.get_record(document_id)
            if record is not None:
                if _is_authorized(session, record):
                    return SourceDocumentResponse.from_record(record)
                # Mask existence: return None identically to a missing record.
                return None
        return None

    def search_authorized_documents(
        self,
        session: SessionUser,
        query: str,
        *,
        limit: int = 5,
    ) -> list[AuthorizedDocument]:
        """Filter strictly by ``session`` before ranking authorized documents."""
        authorized = self.list_authorized_documents(session)
        if not authorized:
            return []

        query_tokens = _expand_query_tokens(query)
        if not query_tokens:
            return []
        required_codes = set(_CODE_TOKEN_RE.findall(_normalize_text(query)))

        scored: list[tuple[float, AuthorizedDocument]] = []
        for doc in authorized:
            doc_tokens = _tokenize(
                f"{doc.id} {doc.family_id} {doc.source_ref} {doc.title} {doc.department} {doc.text}"
            )
            if required_codes and not required_codes.intersection(doc_tokens):
                continue
            overlap = query_tokens.intersection(doc_tokens)
            if not overlap:
                continue
            title_tokens = _tokenize(f"{doc.id} {doc.title} {doc.family_id}")
            score = float(len(overlap)) + 0.5 * float(len(query_tokens.intersection(title_tokens)))
            if doc.status == "approved":
                score += 0.25
            scored.append((score, doc))

        scored.sort(key=lambda pair: (pair[0], pair[1].version, pair[1].date), reverse=True)
        return [doc for _, doc in scored[:limit]]

    def answer_authorized_query(
        self,
        session: SessionUser,
        request: QueryRequest,
        *,
        auth_epoch: int = 0,
        limit: int = 5,
    ) -> QueryResponse:
        """Answer a query strictly from authorized records with identity-scoped caching."""
        if not session.active or not session.roles:
            return self._insufficient_evidence_response(request.language)

        cache_key = (
            session.user_id,
            frozenset(session.roles),
            auth_epoch,
            _normalize_text(request.query),
            request.language,
            limit,
        )
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        matches = self.search_authorized_documents(session, request.query, limit=limit)
        if not matches:
            response = self._insufficient_evidence_response(request.language)
            self._put_cached(cache_key, response)
            return response.model_copy(deep=True)

        selected, warnings = self._select_authoritative_records(matches, request.language)
        citations = [
            Citation(
                document_id=doc.id,
                source=doc.source,
                source_ref=doc.source_ref,
                page=doc.page,
                status=doc.status,
            )
            for doc in selected
        ]
        primary = selected[0]
        answer = self._format_grounded_answer(primary, request.language)
        response = QueryResponse(
            answer=answer,
            citations=citations,
            warnings=warnings,
            filing_suggestion=None,
        )
        self._put_cached(cache_key, response)
        return response.model_copy(deep=True)

    def _select_authoritative_records(
        self,
        matches: list[AuthorizedDocument],
        language: LanguageCode,
    ) -> tuple[list[AuthorizedDocument], list[str]]:
        """Prefer latest explicitly approved version within the top family over newer drafts."""
        primary_family = matches[0].family_id
        family_docs = [doc for doc in matches if doc.family_id == primary_family]

        approved = sorted(
            (d for d in family_docs if d.status == "approved"),
            key=lambda d: (d.version, d.date, d.language == language),
            reverse=True,
        )
        drafts = sorted(
            (d for d in family_docs if d.status == "draft"),
            key=lambda d: (d.version, d.date),
            reverse=True,
        )

        warnings: list[str] = []
        if approved:
            latest_version = approved[0].version
            selected = [d for d in approved if d.version == latest_version]
            newer_drafts = [d for d in drafts if d.version > latest_version]
            if newer_drafts:
                warnings.append(
                    "توجد مسودة أحدث غير معتمدة؛ تم اختيار أحدث إصدار معتمد."
                    if language == "ar"
                    else "A newer unapproved draft exists; selected the latest approved version."
                )
        else:
            selected = [matches[0]]
            if selected[0].status == "unknown":
                warnings.append(
                    "حالة اعتماد هذه الوثيقة غير محددة (unknown)."
                    if language == "ar"
                    else "Approval status for this record is unknown."
                )
            elif selected[0].status == "draft":
                warnings.append(
                    "لا يوجد إصدار معتمد متاح؛ السجل المعروض مسودة غير معتمدة."
                    if language == "ar"
                    else "No approved version is available; the returned record is a draft."
                )

        if any(d.ocr_quality is not None and d.ocr_quality < LOW_OCR_THRESHOLD for d in selected):
            warnings.append(
                "جودة المسح الضوئي (OCR) منخفضة وقد تتطلب مراجعة بشرية."
                if language == "ar"
                else "OCR quality is low and may require human verification."
            )

        return selected, warnings

    def _format_grounded_answer(self, doc: AuthorizedDocument, language: LanguageCode) -> str:
        if language == "ar":
            return f"وفق الوثيقة المصرح بها «{doc.title}» ({doc.source_ref}): {doc.text}"
        return f"According to authorized record '{doc.title}' ({doc.source_ref}): {doc.text}"

    def _insufficient_evidence_response(self, language: LanguageCode) -> QueryResponse:
        message = (
            "لا توجد أدلة كافية ضمن الوثائق المصرح بها للإجابة عن هذا السؤال."
            if language == "ar"
            else "Insufficient evidence was found within your authorized records for this query."
        )
        return QueryResponse(
            answer=message,
            citations=[],
            warnings=[],
            filing_suggestion=None,
        )
