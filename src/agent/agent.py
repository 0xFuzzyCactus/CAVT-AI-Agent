"""Core AI Documentation Officer orchestrator (Member A).

Coordinates authorized retrieval/reranking, version resolution, agreement
summarization with conflict detection, grounded LLM generation, and citation
verification while strictly preserving the shared 4-key ``AgentResponse``
contract (``answer``, ``citations``, ``warnings``, ``filing_suggestion``).
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from src.agent.citations import build_verified_citations, default_citations_from_evidence
from src.agent.classification import FilingRecommendationResult, recommend_filing
from src.agent.followups import FollowUpExtractionResult, identify_pending_followups
from src.agent.llm import LLMProvider
from src.agent.retrieval import BilingualRetriever, IndexedDocument
from src.agent.schemas import AgentResponse, AuthorizedEvidence, LanguageCode, QueryRequest
from src.agent.summarization import AgreementSummaryResult, summarize_partner_agreement
from src.agent.versioning import VersioningReport, resolve_versions


@dataclass(frozen=True, slots=True)
class AgentRunResult:
    """Agent response bundled with observed T1/T2 evaluation metadata."""

    response: AgentResponse
    latency_ms: float
    selected_document_id: str | None = None
    prior_version_ids: list[str] = field(default_factory=list)
    competing_draft_ids: list[str] = field(default_factory=list)


def _insufficient_evidence_response(language: LanguageCode) -> AgentResponse:
    if language == "ar":
        return AgentResponse(
            answer="لا تتوفر أدلة كافية ضمن الوثائق المصرح لك بالوصول إليها للإجابة عن هذا السؤال.",
            citations=[],
            warnings=["لم يتم العثور على وثائق مطابقة ضمن النطاق المصرح به."],
            filing_suggestion=None,
        )
    return AgentResponse(
        answer=(
            "Insufficient evidence was found within your authorized records to establish "
            "an answer to this question."
        ),
        citations=[],
        warnings=["No matching authorized documents were found for this query."],
        filing_suggestion=None,
    )


def _merge_warnings(*groups: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for group in groups:
        for item in group:
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                merged.append(cleaned)
    return merged


def _extract_version_metadata(
    versioning: VersioningReport,
) -> tuple[str | None, list[str], list[str]]:
    pf = versioning.primary_family
    if pf is None:
        return None, [], []
    selected_id = pf.selected_approved.id if pf.selected_approved is not None else None
    prior_ids = [item.id for item in pf.prior_versions]
    draft_ids = [item.id for item in pf.competing_drafts]
    return selected_id, prior_ids, draft_ids


class DocumentationAgent:
    """Bilingual, evidence-backed agent operating strictly on authorized evidence."""

    def __init__(
        self,
        *,
        llm: LLMProvider,
        retriever: BilingualRetriever | None = None,
    ) -> None:
        self._llm = llm
        self._retriever = retriever

    def answer_from_authorized_evidence(
        self,
        request: QueryRequest,
        authorized_evidence: Sequence[AuthorizedEvidence],
    ) -> AgentRunResult:
        """Generate a grounded, version-aware response from pre-authorized evidence.

        Intended entry point for Member B's backend service after session
        authentication and role-filtered ``pgvector`` retrieval.
        """
        started = time.perf_counter()

        if not authorized_evidence:
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            return AgentRunResult(
                response=_insufficient_evidence_response(request.language),
                latency_ms=elapsed_ms,
            )

        ordered = (
            self._retriever.rerank_prescored(
                request.query,
                authorized_evidence,
                top_k=len(authorized_evidence),
            ).results
            if self._retriever is not None
            else list(authorized_evidence)
        )

        versioning = resolve_versions(ordered, response_language=request.language)
        selected_id, prior_ids, draft_ids = _extract_version_metadata(versioning)

        llm_output = self._llm.generate_grounded_answer(
            query=request.query,
            response_language=request.language,
            evidence=ordered,
            versioning=versioning,
        )

        verified_citations, citation_warnings = build_verified_citations(
            llm_output.cited_document_ids,
            ordered,
            response_language=request.language,
        )

        if llm_output.insufficient_evidence:
            # Do not leak unrelated document citations or version warnings on abstentions.
            verified_citations = []
            warnings = _merge_warnings(llm_output.warnings)
            selected_id = None
            prior_ids = []
            draft_ids = []
        else:
            # If the LLM answered affirmatively from evidence but omitted citations,
            # attach verified citations from the resolved authoritative record(s).
            if not verified_citations:
                fallback_pool: list[AuthorizedEvidence] = []
                if versioning.primary_family and versioning.primary_family.selected_approved:
                    fallback_pool.append(versioning.primary_family.selected_approved)
                    fallback_pool.extend(versioning.primary_family.prior_versions)
                else:
                    fallback_pool.extend(ordered)
                verified_citations = default_citations_from_evidence(fallback_pool)
            warnings = _merge_warnings(versioning.warnings, citation_warnings, llm_output.warnings)
        response = AgentResponse(
            answer=llm_output.answer.strip(),
            citations=verified_citations,
            warnings=warnings,
            filing_suggestion=None,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return AgentRunResult(
            response=response,
            latency_ms=elapsed_ms,
            selected_document_id=selected_id,
            prior_version_ids=prior_ids,
            competing_draft_ids=draft_ids,
        )

    def answer_query(
        self,
        request: QueryRequest,
        authorized_corpus: Sequence[IndexedDocument],
        *,
        top_k: int = 5,
        min_similarity: float = 0.0,
    ) -> AgentRunResult:
        """Run authorized bilingual retrieval followed by grounded answer generation."""
        if self._retriever is None:
            raise ValueError("A BilingualRetriever is required for answer_query().")

        started = time.perf_counter()
        retrieval_out = self._retriever.retrieve(
            request.query,
            authorized_corpus,
            top_k=top_k,
            min_similarity=min_similarity,
        )
        run_result = self.answer_from_authorized_evidence(request, retrieval_out.results)
        total_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return AgentRunResult(
            response=run_result.response,
            latency_ms=total_ms,
            selected_document_id=run_result.selected_document_id,
            prior_version_ids=run_result.prior_version_ids,
            competing_draft_ids=run_result.competing_draft_ids,
        )

    def summarize_agreement_from_evidence(
        self,
        request: QueryRequest,
        authorized_evidence: Sequence[AuthorizedEvidence],
    ) -> AgreementSummaryResult:
        """Summarize dated correspondence, minutes, and decisions with conflict checks (T2)."""
        return summarize_partner_agreement(request, authorized_evidence, llm=self._llm)

    def summarize_agreement_query(
        self,
        request: QueryRequest,
        authorized_corpus: Sequence[IndexedDocument],
        *,
        top_k: int = 5,
        min_similarity: float = 0.0,
    ) -> AgreementSummaryResult:
        """Retrieve authorized records and produce a dated, conflict-aware summary (T2)."""
        if self._retriever is None:
            raise ValueError("A BilingualRetriever is required for summarize_agreement_query().")

        started = time.perf_counter()
        retrieval_out = self._retriever.retrieve(
            request.query,
            authorized_corpus,
            top_k=top_k,
            min_similarity=min_similarity,
        )
        summary = self.summarize_agreement_from_evidence(request, retrieval_out.results)
        total_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return AgreementSummaryResult(
            response=summary.response,
            timeline=summary.timeline,
            conflicts=summary.conflicts,
            latency_ms=total_ms,
        )

    def recommend_filing_from_evidence(
        self,
        request: QueryRequest,
        authorized_evidence: Sequence[AuthorizedEvidence],
        *,
        document_title: str | None = None,
        document_text: str | None = None,
    ) -> FilingRecommendationResult:
        """Recommend category, owner, folder, and tags from authorized guide evidence (T4)."""
        return recommend_filing(
            request,
            authorized_evidence,
            llm=self._llm,
            document_title=document_title,
            document_text=document_text,
        )

    def recommend_filing_query(
        self,
        request: QueryRequest,
        authorized_corpus: Sequence[IndexedDocument],
        *,
        document_title: str | None = None,
        document_text: str | None = None,
        top_k: int = 5,
        min_similarity: float = 0.0,
    ) -> FilingRecommendationResult:
        """Retrieve authorized guide records and generate a T4 filing recommendation."""
        if self._retriever is None:
            raise ValueError("A BilingualRetriever is required for recommend_filing_query().")

        started = time.perf_counter()
        retrieval_out = self._retriever.retrieve(
            request.query,
            authorized_corpus,
            top_k=top_k,
            min_similarity=min_similarity,
        )
        filing = self.recommend_filing_from_evidence(
            request,
            retrieval_out.results,
            document_title=document_title,
            document_text=document_text,
        )
        total_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return FilingRecommendationResult(
            response=filing.response,
            guide_entries=filing.guide_entries,
            latency_ms=total_ms,
        )

    def identify_followups_from_evidence(
        self,
        request: QueryRequest,
        authorized_evidence: Sequence[AuthorizedEvidence],
    ) -> FollowUpExtractionResult:
        """Identify pending correspondence follow-ups and flag uncertain statuses (Task 12)."""
        return identify_pending_followups(request, authorized_evidence, llm=self._llm)

    def identify_followups_query(
        self,
        request: QueryRequest,
        authorized_corpus: Sequence[IndexedDocument],
        *,
        top_k: int = 8,
        min_similarity: float = 0.0,
    ) -> FollowUpExtractionResult:
        """Retrieve authorized correspondence and extract pending/uncertain follow-ups."""
        if self._retriever is None:
            raise ValueError("A BilingualRetriever is required for identify_followups_query().")

        started = time.perf_counter()
        retrieval_out = self._retriever.retrieve(
            request.query,
            authorized_corpus,
            top_k=top_k,
            min_similarity=min_similarity,
        )
        followups = self.identify_followups_from_evidence(request, retrieval_out.results)
        total_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return FollowUpExtractionResult(
            response=followups.response,
            items=followups.items,
            confirmed_ids=followups.confirmed_ids,
            uncertain_ids=followups.uncertain_ids,
            latency_ms=total_ms,
        )
