"""T4 filing recommendation and reviewer-override tests (Task 10 / Issue #11).

Aligned with Member C's fixtures (``DOC-008`` classification guide + ``DOC-012``
training report) and verifies:
- Category, owner department, canonical folder, tags, and ``guide_ref``
  (``GUIDE-SEC-3.2``) grounded directly in the supplied guide.
- Reviewer override (editing folder/owner/tags) with path-traversal protection
  and zero mutation of official source records.
- Safe abstention when no authorized classification guide exists.
- Live Gemini ``gemini-helium`` check when ``GEMINI_API_KEY`` is configured.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pytest
from dotenv import load_dotenv
from pydantic import BaseModel

from src.agent.agent import DocumentationAgent
from src.agent.classification import (
    FilingLLMOutput,
    apply_reviewer_override,
    parse_guide_entries,
)
from src.agent.config import AgentConfig
from src.agent.embeddings import GeminiEmbeddingClient
from src.agent.llm import GeminiLLMClient, GroundedLLMOutput
from src.agent.retrieval import BilingualRetriever
from src.agent.schemas import AuthorizedEvidence, DocumentRecord, LanguageCode, QueryRequest
from src.agent.versioning import VersioningReport
from tests.retrieval.test_bilingual_retrieval import FakeMultilingualEmbedder

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


class FakeFilingLLM:
    """Offline deterministic LLM stub for T4 CI tests."""

    model_name = "fake-filing-llm"

    def __init__(self, *, inject_hallucinated_id: str | None = None) -> None:
        self._inject_hallucinated_id = inject_hallucinated_id

    def generate_grounded_answer(
        self,
        *,
        query: str,
        response_language: LanguageCode,
        evidence: Sequence[AuthorizedEvidence],
        versioning: VersioningReport,
    ) -> GroundedLLMOutput:
        return GroundedLLMOutput(answer="unused", cited_document_ids=[])

    def generate_with_prompt(
        self,
        *,
        system_instruction: str,
        user_payload: str,
    ) -> GroundedLLMOutput:
        return GroundedLLMOutput(answer="unused", cited_document_ids=[])

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_payload: str,
        response_model: type[BaseModel],
    ) -> BaseModel:
        is_ar = "Requested response language: ar" in user_payload
        cited = ["DOC-008", "DOC-012"]
        if self._inject_hallucinated_id:
            cited.append(self._inject_hallucinated_id)

        answer = (
            "وفق البند GUIDE-SEC-3.2 من دليل التصنيف (DOC-008 / SF-GUIDE-2026-001 ص 5)، "
            "يُقترح حفظ تقرير التدريب في المجلد /Shared/Training/Reports/2026 تحت قسم "
            "Training & Quality. هذا اقتراح فقط ويتطلب موافقة مراجع بشري مع إمكانية التعديل."
            if is_ar
            else (
                "Per GUIDE-SEC-3.2 of the Documentation Classification Guide (DOC-008 / "
                "SF-GUIDE-2026-001, p. 5), file the 2026 vocational training report under "
                "/Shared/Training/Reports/2026 owned by Training & Quality. This is a "
                "recommendation only and requires explicit human reviewer confirmation."
            )
        )
        return response_model.model_validate(
            FilingLLMOutput(
                answer=answer,
                cited_document_ids=cited,
                warnings=[],
                category="Training Reports",
                owner_department="Training & Quality",
                folder="/Shared/Training/Reports/2026",
                tags=["training", "report", "quality"],
                guide_ref="GUIDE-SEC-3.2",
                rationale=(
                    "Matched GUIDE-SEC-3.2 (Training Reports) in DOC-008."
                    if not is_ar
                    else "مطابق للبند GUIDE-SEC-3.2 (تقارير التدريب) في الوثيقة DOC-008."
                ),
                insufficient_evidence=False,
            ).model_dump()
        )


def _filing_records() -> list[DocumentRecord]:
    """Approved synthetic fixtures aligned with Member C's DOC-008 and DOC-012."""
    return [
        DocumentRecord(
            id="DOC-008",
            title="CAVT Documentation Classification Guide - Filing Rules Excerpt",
            source="SHARED_FOLDERS",
            source_ref="SF-GUIDE-2026-001",
            language="en",
            department="Quality Assurance",
            status="approved",
            version=1,
            family_id="GUIDE-CLASS-001",
            date="2026-03-15",
            access_roles=["staff", "manager", "admin"],
            page=5,
            text=(
                "Section GUIDE-SEC-2.1 (Procurement Policies): Owner Department is Procurement; "
                "canonical folder is /Shared/Policies/Procurement/Approved; required tags are "
                "[procurement, policy, approved]. Section GUIDE-SEC-3.2 (Training Reports): "
                "Owner Department is Training & Quality; canonical folder is "
                "/Shared/Training/Reports/2026; required tags are [training, report, quality]. "
                "All filing recommendations require explicit human reviewer approval."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-012",
            title="تقرير التدريب المهني للدفعة الربيعية 2026 - مختبرات الذكاء التطبيقي",
            source="SHARED_FOLDERS",
            source_ref="SF-TRN-REP-012",
            language="ar",
            department="Training & Quality",
            status="draft",
            version=1,
            family_id="TRN-REP-2026-Q2",
            date="2026-06-02",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "تقرير تدريبي فصلي يلخص نسب إنجاز المتدربين ونتائج التقييم العملي في مختبرات "
                "التدريب المهني للربع الثاني 2026. يحتاج هذا التقرير إلى تصنيف واقتراح مجلد "
                "الحفظ الرسمي وفق البند GUIDE-SEC-3.2 من دليل التصنيف مع موافقة المراجع."
            ),
            ocr_quality=None,
        ),
    ]


def test_parse_guide_entries_extracts_both_sections() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.92) for rec in _filing_records()
    ]

    entries = parse_guide_entries(evidence)
    assert [e.guide_ref for e in entries] == ["GUIDE-SEC-2.1", "GUIDE-SEC-3.2"]
    training = entries[1]
    assert training.category == "Training Reports"
    assert training.owner_department == "Training & Quality"
    assert training.folder == "/Shared/Training/Reports/2026"
    assert training.tags == ["training", "report", "quality"]


def test_t4_recommends_training_report_filing_tied_to_guide_sec_3_2() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_filing_records())
    agent = DocumentationAgent(llm=FakeFilingLLM(), retriever=retriever)

    result = agent.recommend_filing_query(
        QueryRequest(
            query="Where should a 2026 vocational training report be filed?",
            language="en",
        ),
        corpus,
        document_title="تقرير التدريب المهني للدفعة الربيعية 2026",
        top_k=4,
    )

    payload = result.response.model_dump()
    assert set(payload.keys()) == {"answer", "citations", "warnings", "filing_suggestion"}
    suggestion = result.response.filing_suggestion
    assert suggestion is not None
    assert suggestion.category == "Training Reports"
    assert suggestion.owner_department == "Training & Quality"
    assert suggestion.folder == "/Shared/Training/Reports/2026"
    assert suggestion.tags == ["training", "report", "quality"]
    assert suggestion.guide_ref == "GUIDE-SEC-3.2"
    assert suggestion.requires_human_approval is True
    assert suggestion.editable_by_reviewer is True
    assert any(c.document_id == "DOC-008" for c in result.response.citations)
    assert any("human reviewer" in w.lower() for w in result.response.warnings)


def test_t4_reviewer_override_updates_fields_and_blocks_path_traversal() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.95) for rec in _filing_records()
    ]
    agent = DocumentationAgent(llm=FakeFilingLLM())
    result = agent.recommend_filing_from_evidence(
        QueryRequest(query="أين يُحفظ تقرير التدريب المهني 2026؟", language="ar"),
        evidence,
    )
    original = result.response.filing_suggestion
    assert original is not None

    override = apply_reviewer_override(
        original,
        folder="/Shared/Training/Reports/2026/Applied-AI",
        tags=["training", "report", "quality", "applied-ai"],
        reviewer_note="Placed in Applied-AI cohort subfolder per QA lead.",
    )

    assert override.overridden_fields == ["folder", "tags"]
    assert override.updated.folder == "/Shared/Training/Reports/2026/Applied-AI"
    assert override.updated.owner_department == "Training & Quality"
    assert override.updated.guide_ref == "GUIDE-SEC-3.2"
    assert override.updated.requires_human_approval is True
    assert override.original.folder == "/Shared/Training/Reports/2026"

    with pytest.raises(ValueError, match="parent traversal"):
        apply_reviewer_override(original, folder="/Shared/../etc/passwd")


def test_t4_abstains_without_fabricating_folder_when_guide_is_missing() -> None:
    non_guide_only = [
        AuthorizedEvidence.from_record(_filing_records()[1], similarity_score=0.85),
    ]
    agent = DocumentationAgent(llm=FakeFilingLLM())

    result = agent.recommend_filing_from_evidence(
        QueryRequest(query="Where should this training report be filed?", language="en"),
        non_guide_only,
    )

    assert result.response.filing_suggestion is None
    assert result.response.citations == []
    assert result.response.warnings


def test_t4_strips_hallucinated_citations() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.9) for rec in _filing_records()
    ]
    agent = DocumentationAgent(
        llm=FakeFilingLLM(inject_hallucinated_id="DOC-005-RESTRICTED"),
    )

    result = agent.recommend_filing_from_evidence(
        QueryRequest(query="Where should this training report be filed?", language="en"),
        evidence,
    )

    cited_ids = [c.document_id for c in result.response.citations]
    assert "DOC-005-RESTRICTED" not in cited_ids
    assert "DOC-008" in cited_ids
    assert any("Unverified citation IDs" in w for w in result.response.warnings)


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY", "").strip(),
    reason="Live Gemini T4 test skipped when GEMINI_API_KEY is not set (CI mode).",
)
def test_t4_live_gemini_helium_training_report_filing() -> None:
    """Live T4 check using real Gemini embeddings + gemini-helium (low thinking)."""
    cfg = AgentConfig.from_env()
    embedder = GeminiEmbeddingClient(
        model_name=cfg.embedding_model,
        dimensions=cfg.embedding_dimensions,
    )
    retriever = BilingualRetriever(embedder)
    llm = GeminiLLMClient(model_name=cfg.llm_model, thinking_level="low")
    agent = DocumentationAgent(llm=llm, retriever=retriever)

    corpus = retriever.index_authorized_records(_filing_records())
    result = agent.recommend_filing_query(
        QueryRequest(
            query="Where should a 2026 vocational training report be filed?",
            language="en",
        ),
        corpus,
        document_title="تقرير التدريب المهني للدفعة الربيعية 2026 - مختبرات الذكاء التطبيقي",
        top_k=4,
    )

    suggestion = result.response.filing_suggestion
    assert suggestion is not None
    assert suggestion.guide_ref == "GUIDE-SEC-3.2"
    assert suggestion.folder == "/Shared/Training/Reports/2026"
    assert "Training" in suggestion.owner_department
    assert suggestion.requires_human_approval is True
    assert any(c.document_id == "DOC-008" for c in result.response.citations)
    print(
        f"\n[T4 LIVE] model={cfg.llm_model} latency_ms={result.latency_ms}\n"
        f"Suggestion: {suggestion.model_dump()}\n"
        f"Answer: {result.response.answer}"
    )
