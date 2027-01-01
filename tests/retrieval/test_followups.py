"""Pending follow-up extraction and strict contract tests (Task 12 / Issue #13).

Aligned with Member C's correspondence fixtures (``DOC-013``, ``DOC-014``,
``DOC-007``) and Member B's canonical strict schemas (``src/api/schemas.py``):
- Separates confirmed pending follow-ups (``DOC-013`` with due date) from
  uncertain/unconfirmed items (``DOC-014``, ``DOC-007`` with ``status=unknown``).
- Ties every follow-up strictly to verified citations without hallucination.
- Abstains cleanly when no pending correspondence exists in authorized records.
- Verifies strict fail-closed ``DocumentRecord`` and ``QueryResponse`` alignment.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pytest
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from src.agent.agent import DocumentationAgent
from src.agent.config import AgentConfig
from src.agent.embeddings import GeminiEmbeddingClient
from src.agent.followups import extract_followup_candidates
from src.agent.llm import GeminiLLMClient, GroundedLLMOutput
from src.agent.retrieval import BilingualRetriever
from src.agent.schemas import AuthorizedEvidence, DocumentRecord, LanguageCode, QueryRequest
from src.agent.versioning import VersioningReport
from src.api.schemas import QueryResponse
from tests.retrieval.test_bilingual_retrieval import FakeMultilingualEmbedder

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


class FakeFollowUpLLM:
    """Offline deterministic LLM stub for Task 12 CI tests."""

    model_name = "fake-followup-llm"

    def __init__(self, *, cited_ids: list[str] | None = None) -> None:
        self._cited_ids = cited_ids

    def generate_grounded_answer(
        self,
        *,
        query: str,
        response_language: LanguageCode,
        evidence: Sequence[AuthorizedEvidence],
        versioning: VersioningReport,
    ) -> GroundedLLMOutput:
        return GroundedLLMOutput(answer="unused", cited_document_ids=[])

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_payload: str,
        response_model: type[BaseModel],
    ) -> BaseModel:
        return response_model.model_validate(
            self.generate_with_prompt(
                system_instruction=system_instruction,
                user_payload=user_payload,
            ).model_dump()
        )

    def generate_with_prompt(
        self,
        *,
        system_instruction: str,
        user_payload: str,
    ) -> GroundedLLMOutput:
        is_ar = "Requested response language: ar" in user_payload
        answer = (
            "المراسلات التي تحتاج إلى متابعة:\n"
            "1) متابعة مؤكدة: الوثيقة DOC-013 (DIWAN-2026-FU-013) بخصوص تقرير معايرة مختبر "
            "الشبكات الصناعية قبل 2026-06-20 دون رد رسمي حتى تاريخه.\n"
            "2) حالة غير محسومة (uncertain): الوثيقة DOC-014 (DIWAN-2026-FU-014، الحالة unknown) "
            "حول تسليم أجهزة الشريك X لعدم أرشفة محضر الاستلام والفحص."
            if is_ar
            else (
                "Correspondence items requiring follow-up:\n"
                "1) Confirmed pending: DOC-013 (DIWAN-2026-FU-013) awaiting the Industrial "
                "Networks Lab calibration report before 2026-06-20.\n"
                "2) Uncertain status: DOC-014 (DIWAN-2026-FU-014, status=unknown) regarding "
                "Partner X equipment delivery with no archived receiving inspection sign-off."
            )
        )
        return GroundedLLMOutput(
            answer=answer,
            cited_document_ids=self._cited_ids
            if self._cited_ids is not None
            else ["DOC-013", "DOC-014"],
            warnings=[],
            insufficient_evidence=False,
        )


def _correspondence_records() -> list[DocumentRecord]:
    """Approved synthetic fixtures aligned with Member C's DOC-013, DOC-014, and DOC-001."""
    return [
        DocumentRecord(
            id="DOC-013",
            title="كتاب متابعة رسمي حول استكمال اعتماد مختبر الشبكات الصناعية",
            source="DIWAN",
            source_ref="DIWAN-2026-FU-013",
            language="ar",
            department="Quality Assurance",
            status="approved",
            version=1,
            family_id="FU-NET-2026",
            date="2026-05-29",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "متابعة معلّقة: يُرجى موافاة وحدة ضمان الجودة بتقرير معايرة أجهزة مختبر "
                "الشبكات الصناعية قبل تاريخ 2026-06-20. لم يرد رد رسمي حتى تاريخه وتحتاج "
                "المراسلة إلى متابعة فورية من قسم الصيانة والتجهيزات."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-014",
            title="Partner X Equipment Delivery Follow-Up - Uncertain Closure Status",
            source="DIWAN",
            source_ref="DIWAN-2026-FU-014",
            language="en",
            department="Partnerships",
            status="unknown",
            version=1,
            family_id="FU-PX-EQUIP-2026",
            date="2026-06-05",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "Follow-up item with uncertain closure status: Partner X shipped laboratory "
                "workstations under customs notice PX-882, but no receiving inspection sign-off "
                "has been archived yet. Status remains unconfirmed pending warehouse receipt."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-001",
            title="إجراءات المشتريات المعتمدة - الإصدار الثالث",
            source="SHARED_FOLDERS",
            source_ref="SF-PROC-2026-V3",
            language="ar",
            department="Procurement",
            status="approved",
            version=3,
            family_id="PROC-001",
            date="2026-05-10",
            access_roles=["staff", "manager", "admin"],
            page=4,
            text=(
                "اعتُمد الإصدار الثالث من إجراءات المشتريات بتاريخ 2026-05-10. "
                "يُسمح بالشراء المباشر حتى 2,500 دينار أردني بموافقة رئيس القسم."
            ),
            ocr_quality=None,
        ),
    ]


def test_extract_followup_candidates_separates_confirmed_and_uncertain() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.9)
        for rec in _correspondence_records()
    ]

    candidates = extract_followup_candidates(evidence)

    assert [c.document_id for c in candidates] == ["DOC-013", "DOC-014"]
    assert candidates[0].certainty == "confirmed_pending"
    assert candidates[0].due_date == "2026-06-20"
    assert candidates[1].certainty == "uncertain"
    assert candidates[1].status == "unknown"


def test_followups_arabic_query_cites_doc_013_and_flags_uncertain_doc_014() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_correspondence_records())
    agent = DocumentationAgent(llm=FakeFollowUpLLM(), retriever=retriever)

    result = agent.identify_followups_query(
        QueryRequest(query="ما هي المراسلات التي تحتاج إلى متابعة معلقة؟", language="ar"),
        corpus,
        top_k=5,
    )

    assert result.confirmed_ids == ["DOC-013"]
    assert result.uncertain_ids == ["DOC-014"]
    # Validate strictly against Member B's canonical QueryResponse (extra="forbid").
    validated = QueryResponse.model_validate(result.response.model_dump())
    assert [c.document_id for c in validated.citations] == ["DOC-013", "DOC-014"]
    assert validated.citations[1].status == "unknown"
    assert any("DOC-014" in w and "غير محسومة" in w for w in validated.warnings)
    assert result.latency_ms >= 0.0


def test_followups_abstains_safely_when_no_pending_correspondence_exists() -> None:
    non_followup_only = [
        AuthorizedEvidence.from_record(_correspondence_records()[2], similarity_score=0.8),
    ]
    agent = DocumentationAgent(llm=FakeFollowUpLLM())

    result = agent.identify_followups_from_evidence(
        QueryRequest(query="Which correspondence items need follow-up?", language="en"),
        non_followup_only,
    )

    assert result.items == []
    assert result.response.citations == []
    assert result.response.warnings
    assert "No authorized correspondence" in result.response.answer


def test_followups_strips_hallucinated_citations() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.9)
        for rec in _correspondence_records()
    ]
    agent = DocumentationAgent(
        llm=FakeFollowUpLLM(cited_ids=["DOC-013", "DOC-005-RESTRICTED"]),
    )

    result = agent.identify_followups_from_evidence(
        QueryRequest(query="Which correspondence items need follow-up?", language="en"),
        evidence,
    )

    assert [c.document_id for c in result.response.citations] == ["DOC-013"]
    assert any("Unverified citation IDs" in w for w in result.response.warnings)


def test_agent_schemas_enforce_strict_fail_closed_api_contract() -> None:
    base_doc = _correspondence_records()[0].model_dump()

    # Empty access_roles must fail closed.
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate({**base_doc, "access_roles": []})

    # Unknown source must be rejected.
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate({**base_doc, "source": "UNTRUSTED_DRIVE"})

    # Extra fields must be forbidden.
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate({**base_doc, "unexpected_field": "nope"})


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY", "").strip(),
    reason="Live Gemini follow-up test skipped when GEMINI_API_KEY is not set (CI mode).",
)
def test_followups_live_gemini_helium_correspondence() -> None:
    """Live Task 12 check using real Gemini embeddings + gemini-helium (low thinking)."""
    cfg = AgentConfig.from_env()
    embedder = GeminiEmbeddingClient(
        model_name=cfg.embedding_model,
        dimensions=cfg.embedding_dimensions,
    )
    retriever = BilingualRetriever(embedder)
    llm = GeminiLLMClient(model_name=cfg.llm_model, thinking_level="low")
    agent = DocumentationAgent(llm=llm, retriever=retriever)

    corpus = retriever.index_authorized_records(_correspondence_records())
    result = agent.identify_followups_query(
        QueryRequest(query="ما هي المراسلات التي تحتاج إلى متابعة معلقة؟", language="ar"),
        corpus,
        top_k=5,
    )

    cited_ids = {c.document_id for c in result.response.citations}
    assert "DOC-013" in cited_ids
    assert "DOC-014" in cited_ids
    assert any("DOC-014" in w for w in result.response.warnings)
    print(
        f"\n[FOLLOWUPS LIVE] model={cfg.llm_model} latency_ms={result.latency_ms}\n"
        f"Confirmed: {result.confirmed_ids} | Uncertain: {result.uncertain_ids}\n"
        f"Answer: {result.response.answer}\n"
        f"Warnings: {result.response.warnings}"
    )
