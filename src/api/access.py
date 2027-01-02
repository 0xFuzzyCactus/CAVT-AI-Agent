"""Fail-closed RBAC filtering, scoped caching, and authorized retrieval service.

All permission checks run strictly BEFORE ranking, context construction,
caching, agent invocation, or direct source opening. Unauthorized callers learn
nothing about restricted titles, snippets, IDs, counts, or existence.
"""

from __future__ import annotations

import os
import re
import threading
import unicodedata
from collections import OrderedDict
from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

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

if TYPE_CHECKING:
    from src.agent.agent import DocumentationAgent
    from src.agent.schemas import AuthorizedEvidence

LOW_OCR_THRESHOLD = 0.75
DEFAULT_MAX_CACHE_ENTRIES = 512
MAX_AGENT_EVIDENCE_ITEMS = 8

QueryIntent = Literal["filing", "summary", "followups", "qa"]

_ARABIC_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670]")
_TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06ff]+(?:-[a-z0-9\u0600-\u06ff]+)*")
_CODE_TOKEN_RE = re.compile(r"\b(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)[a-z0-9]+(?:-[a-z0-9]+)+\b")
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

# Lightweight bilingual concept bridges for offline authorized retrieval and
# pre-retrieval candidate gathering over DIWAN and Shared Folders.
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
    "دليل": frozenset({"guide", "classification"}),
    "مجلد": frozenset({"folder", "filing"}),
    "شريك": frozenset({"partner"}),
    "الشريك": frozenset({"partner"}),
    "اتفاقيه": frozenset({"agreement", "mou", "contract"}),
    "اتفاق": frozenset({"agreement", "mou"}),
    "محضر": frozenset({"minutes"}),
    "محاضر": frozenset({"minutes"}),
    "قرار": frozenset({"decision", "decisions"}),
    "قرارات": frozenset({"decision", "decisions"}),
    "تعارض": frozenset({"conflict", "contradiction", "discrepancy"}),
    "تناقض": frozenset({"conflict", "contradiction", "discrepancy"}),
    "مقاعد": frozenset({"seats"}),
    "متابعه": frozenset({"follow-up", "followup", "pending"}),
    "متابعات": frozenset({"follow-up", "followup", "pending"}),
    "معلقه": frozenset({"pending", "awaiting", "follow-up"}),
    "معلق": frozenset({"pending", "awaiting", "follow-up"}),
    "مراسلات": frozenset({"correspondence"}),
    "مراسله": frozenset({"correspondence"}),
    "procurement": frozenset({"مشتريات", "المشتريات"}),
    "procedure": frozenset({"اجراء", "اجراءات"}),
    "approved": frozenset({"معتمد", "المعتمد", "المعتمده"}),
    "training": frozenset({"تدريب", "التدريب"}),
    "filing": frozenset({"حفظ", "تصنيف", "مجلد"}),
    "partner": frozenset({"شريك", "الشريك"}),
    "agreement": frozenset({"اتفاقيه", "اتفاق"}),
    "minutes": frozenset({"محضر", "محاضر"}),
    "conflict": frozenset({"تعارض", "تناقض"}),
    "pending": frozenset({"معلقه", "معلق", "متابعه", "بانتظار"}),
    "follow-up": frozenset({"متابعه", "متابعات", "معلقه"}),
    "followup": frozenset({"متابعه", "متابعات", "معلقه"}),
    "correspondence": frozenset({"مراسلات", "مراسله"}),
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
        "اين",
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

_FILING_INTENT_CUES: tuple[str, ...] = (
    "اين يحفظ",
    "اين نحفظ",
    "اقتراح حفظ",
    "مكان حفظ",
    "حفظ تقرير",
    "دليل التصنيف",
    "تصنيف وحفظ",
    "مجلد الحفظ",
    "where should",
    "where to file",
    "recommend where to file",
    "filing recommendation",
    "filing location",
    "classification guide",
    "classify",
    "guide-sec",
    "doc-012",
)

_FOLLOWUP_INTENT_CUES: tuple[str, ...] = (
    "متابعه",
    "متابعات",
    "مراسلات معلقه",
    "تحتاج متابعه",
    "تحتاج الي متابعه",
    "بانتظار رد",
    "غير محسومه",
    "follow-up",
    "follow up",
    "followup",
    "pending correspondence",
    "need follow",
    "needs follow",
    "awaiting reply",
    "uncertain status",
)

_SUMMARY_INTENT_CUES: tuple[str, ...] = (
    "ملخص",
    "لخص",
    "اتفاقيه الشريك",
    "الشريك x",
    "شريك x",
    "تعارض",
    "تناقض",
    "محاضر الاجتماع",
    "partner x",
    "summarize",
    "summary",
    "partner agreement",
    "conflict",
    "contradiction",
    "discrepancy",
)

_FOLLOWUP_DOC_CUES: tuple[str, ...] = (
    "متابعه",
    "بانتظار",
    "لم يرد",
    "غير محسومه",
    "follow-up",
    "pending",
    "awaiting",
    "unconfirmed",
    "action required",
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


def detect_query_intent(query: str) -> QueryIntent:
    """Route a bilingual user query to T4 filing, Task 12 follow-ups, T2 summary, or T1 Q&A."""
    normalized = _normalize_text(query)
    if any(cue in normalized for cue in _FILING_INTENT_CUES):
        return "filing"
    if any(cue in normalized for cue in _FOLLOWUP_INTENT_CUES):
        return "followups"
    if any(cue in normalized for cue in _SUMMARY_INTENT_CUES):
        return "summary"
    return "qa"


def _is_authorized(session: SessionUser, record: DocumentRecord) -> bool:
    """Fail-closed RBAC check: deny missing/empty roles or inactive sessions."""
    if not session.active or not session.roles or not record.access_roles:
        return False
    return bool(session.roles.intersection(record.access_roles))


def _to_agent_evidence(doc: AuthorizedDocument, rank_index: int) -> AuthorizedEvidence:
    """Convert an already-authorized ``AuthorizedDocument`` into agent evidence (no ACLs)."""
    from src.agent.schemas import AuthorizedEvidence

    score = round(max(0.1, 1.0 - (rank_index * 0.05)), 4)
    return AuthorizedEvidence(
        id=doc.id,
        title=doc.title,
        source=doc.source,
        source_ref=doc.source_ref,
        language=doc.language,
        department=doc.department,
        status=doc.status,
        version=doc.version,
        family_id=doc.family_id,
        date=doc.date,
        page=doc.page,
        text=doc.text,
        ocr_quality=doc.ocr_quality,
        similarity_score=score,
        rerank_score=score,
    )


class AuthorizedRepository:
    """Permission-enforcing gateway over read-only DIWAN and Shared Folders connectors."""

    def __init__(
        self,
        connectors: Sequence[ReadOnlyConnector] | None = None,
        *,
        max_cache_entries: int = DEFAULT_MAX_CACHE_ENTRIES,
        agent: DocumentationAgent | None = None,
        enable_live_agent: bool = False,
    ) -> None:
        if isinstance(max_cache_entries, bool) or max_cache_entries < 0:
            raise ValueError("max_cache_entries must be >= 0")
        self._connectors: tuple[ReadOnlyConnector, ...] = (
            tuple(connectors)
            if connectors is not None
            else (DiwanReadOnlyConnector(), SharedFoldersReadOnlyConnector())
        )
        self._max_cache_entries = max_cache_entries
        self._injected_agent = agent
        self._enable_live_agent = enable_live_agent
        self._live_agent: DocumentationAgent | None = None
        self._agent_lock = threading.RLock()
        self._cache_lock = threading.RLock()
        self._query_cache: OrderedDict[
            tuple[str, frozenset[str], int, str, LanguageCode, int, bool],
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

    def _resolve_agent(self) -> DocumentationAgent | None:
        """Return an injected agent or lazily build Gemini ``DocumentationAgent`` if configured."""
        if self._injected_agent is not None:
            return self._injected_agent
        if not self._enable_live_agent:
            return None
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            return None
        with self._agent_lock:
            if self._live_agent is None:
                from src.agent.agent import DocumentationAgent
                from src.agent.config import AgentConfig
                from src.agent.llm import GeminiLLMClient

                cfg = AgentConfig.from_env()
                self._live_agent = DocumentationAgent(
                    llm=GeminiLLMClient(api_key=api_key, model_name=cfg.llm_model)
                )
            return self._live_agent

    def _get_cached(
        self,
        cache_key: tuple[str, frozenset[str], int, str, LanguageCode, int, bool],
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
        cache_key: tuple[str, frozenset[str], int, str, LanguageCode, int, bool],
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

    def _rank_authorized(
        self,
        authorized: Sequence[AuthorizedDocument],
        query: str,
        *,
        limit: int = 5,
    ) -> list[AuthorizedDocument]:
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

    def search_authorized_documents(
        self,
        session: SessionUser,
        query: str,
        *,
        limit: int = 5,
    ) -> list[AuthorizedDocument]:
        """Filter strictly by ``session`` before ranking authorized documents."""
        authorized = self.list_authorized_documents(session)
        return self._rank_authorized(authorized, query, limit=limit)

    def _collect_agent_candidates(
        self,
        authorized: Sequence[AuthorizedDocument],
        matches: Sequence[AuthorizedDocument],
        intent: QueryIntent,
    ) -> list[AuthorizedDocument]:
        """Expand top authorized matches with authorized family siblings / guides only."""
        selected: list[AuthorizedDocument] = []
        seen_ids: set[str] = set()

        def _add(doc: AuthorizedDocument) -> None:
            if doc.id not in seen_ids and len(selected) < MAX_AGENT_EVIDENCE_ITEMS:
                seen_ids.add(doc.id)
                selected.append(doc)

        for doc in matches:
            _add(doc)

        if matches:
            top_family = matches[0].family_id
            for doc in authorized:
                if doc.family_id == top_family:
                    _add(doc)

        if intent == "filing":
            for doc in authorized:
                if "GUIDE" in doc.family_id.upper() or "GUIDE-SEC-" in doc.text.upper():
                    _add(doc)
        elif intent == "followups":
            for doc in authorized:
                norm_text = _normalize_text(f"{doc.title} {doc.text}")
                if any(cue in norm_text for cue in _FOLLOWUP_DOC_CUES):
                    _add(doc)

        return selected

    def _run_agent_on_authorized(
        self,
        agent: DocumentationAgent,
        request: QueryRequest,
        candidates: Sequence[AuthorizedDocument],
        authorized_ids: frozenset[str],
        intent: QueryIntent,
    ) -> QueryResponse:
        """Invoke ``DocumentationAgent`` strictly on pre-authorized evidence and verify output."""
        evidence = [_to_agent_evidence(doc, idx) for idx, doc in enumerate(candidates)]
        if intent == "filing":
            target = next(
                (
                    d
                    for d in candidates
                    if "GUIDE" not in d.family_id.upper() and "GUIDE-SEC-" not in d.text.upper()
                ),
                None,
            )
            result = agent.recommend_filing_from_evidence(
                request,
                evidence,
                document_title=target.title if target is not None else None,
                document_text=target.text if target is not None else None,
            )
            raw_response = result.response
        elif intent == "summary":
            raw_response = agent.summarize_agreement_from_evidence(request, evidence).response
        elif intent == "followups":
            raw_response = agent.identify_followups_from_evidence(request, evidence).response
        else:
            raw_response = agent.answer_from_authorized_evidence(request, evidence).response

        # Defense-in-depth: strip any citation outside the caller's authorized ID set.
        safe_citations = [
            citation
            for citation in raw_response.citations
            if citation.document_id in authorized_ids
        ]
        return QueryResponse(
            answer=raw_response.answer,
            citations=safe_citations,
            warnings=list(raw_response.warnings),
            filing_suggestion=raw_response.filing_suggestion,
        )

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

        active_agent = self._resolve_agent()
        use_agent = active_agent is not None

        cache_key = (
            session.user_id,
            frozenset(session.roles),
            auth_epoch,
            _normalize_text(request.query),
            request.language,
            limit,
            use_agent,
        )
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        # Gate 2: Filter strictly by verified session roles BEFORE ranking or LLM context.
        authorized = self.list_authorized_documents(session)
        matches = self._rank_authorized(authorized, request.query, limit=limit)
        intent = detect_query_intent(request.query)

        if not matches and intent == "followups" and active_agent is not None:
            matches = [
                doc
                for doc in authorized
                if any(
                    cue in _normalize_text(f"{doc.title} {doc.text}") for cue in _FOLLOWUP_DOC_CUES
                )
            ][:limit]

        if not matches:
            response = self._insufficient_evidence_response(request.language)
            self._put_cached(cache_key, response)
            return response.model_copy(deep=True)

        fallback_warning: str | None = None
        if active_agent is not None:
            candidates = self._collect_agent_candidates(authorized, matches, intent)
            authorized_ids = frozenset(doc.id for doc in authorized)
            try:
                response = self._run_agent_on_authorized(
                    active_agent,
                    request,
                    candidates,
                    authorized_ids,
                    intent,
                )
                self._put_cached(cache_key, response)
                return response.model_copy(deep=True)
            except Exception:  # noqa: BLE001 — fail safely to offline deterministic gateway
                fallback_warning = (
                    (
                        "تعذّر الاتصال بخدمة Gemini الحية؛ "
                        "تم الرجوع تلقائيًا إلى الاسترجاع المحلي المصرح به."
                    )
                    if request.language == "ar"
                    else (
                        "Live Gemini generation was unavailable; fell back automatically "
                        "to the local authorized retrieval gateway."
                    )
                )

        selected, warnings = self._select_authoritative_records(
            authorized,
            matches,
            request.language,
        )
        if fallback_warning is not None:
            warnings.append(fallback_warning)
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
        authorized: Sequence[AuthorizedDocument],
        matches: list[AuthorizedDocument],
        language: LanguageCode,
    ) -> tuple[list[AuthorizedDocument], list[str]]:
        """Prefer latest explicitly approved version within the top family over newer drafts."""
        primary_family = matches[0].family_id
        family_docs = [doc for doc in authorized if doc.family_id == primary_family]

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
