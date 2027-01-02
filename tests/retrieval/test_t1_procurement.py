"""T1 retrieval and version-authority tests for Task 06 / Issue #7.

Verifies that:
- The latest explicitly approved procurement procedure (v3) is selected over a
  newer competing draft (v4) and superseded prior versions (v2 / v1).
- Citations match the exact shared contract (``contracts/response.json``) and
  never include hallucinated or unauthorized document IDs.
- Low OCR quality, unknown approval statuses, and insufficient evidence are
  flagged clearly without fabrication.
- Observed latency is recorded.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest
from dotenv import load_dotenv

from src.agent.agent import DocumentationAgent
from src.agent.config import AgentConfig
from src.agent.embeddings import GeminiEmbeddingClient
from src.agent.llm import GeminiLLMClient, GroundedLLMOutput
from src.agent.retrieval import BilingualRetriever
from src.agent.schemas import AuthorizedEvidence, DocumentRecord, LanguageCode, QueryRequest
from src.agent.versioning import VersioningReport, resolve_versions
from tests.retrieval.test_bilingual_retrieval import FakeMultilingualEmbedder

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


class FakeGroundedLLM:
    """Deterministic offline LLM stub for CI verification of T1 logic."""

    model_name = "fake-grounded-llm"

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
        pf = versioning.primary_family
        if pf is None or pf.selected_approved is None:
            msg = (
                "لا يوجد إجراء معتمد في الأدلة المتاحة."
                if response_language == "ar"
                else "No approved procedure was found in the authorized evidence."
            )
            return GroundedLLMOutput(
                answer=msg,
                cited_document_ids=[],
                warnings=[],
                insufficient_evidence=True,
            )

        sel = pf.selected_approved
        cited = [sel.id] + [item.id for item in pf.prior_versions]
        if self._inject_hallucinated_id:
            cited.append(self._inject_hallucinated_id)

        if response_language == "ar":
            prior_text = ", ".join(f"{p.id} (v{p.version})" for p in pf.prior_versions)
            answer = (
                f"أحدث إجراء مشتريات معتمد هو الإصدار {sel.version} ({sel.id}، المرجع "
                f"{sel.source_ref}، صفحة {sel.page}) بتاريخ {sel.date}."
            )
            if prior_text:
                answer += f" الإصدارات السابقة: {prior_text}."
        else:
            prior_text = ", ".join(f"{p.id} (v{p.version})" for p in pf.prior_versions)
            answer = (
                f"The latest approved procurement procedure is Version {sel.version} "
                f"({sel.id}, ref {sel.source_ref}, page {sel.page}) dated {sel.date}."
            )
            if prior_text:
                answer += f" Prior versions: {prior_text}."

        return GroundedLLMOutput(
            answer=answer,
            cited_document_ids=cited,
            warnings=[],
            insufficient_evidence=False,
        )


def _procurement_family_records(*, english_approved_only: bool = False) -> list[DocumentRecord]:
    """Approved synthetic procurement family aligned with Member C's initial_samples.json."""
    records: list[DocumentRecord] = [
        DocumentRecord(
            id="DOC-002",
            title="مسودة مقترحة لتحديث إجراءات المشتريات - الإصدار الرابع",
            source="SHARED_FOLDERS",
            source_ref="SF-PROC-2026-V4-DRAFT",
            language="ar",
            department="Procurement",
            status="draft",
            version=4,
            family_id="PROC-001",
            date="2026-06-15",
            access_roles=["staff", "manager", "admin"],
            page=2,
            text=(
                "مسودة عمل قيد المراجعة ولم تُعتمد رسمياً بعد. تقترح رفع سقف الشراء "
                "المباشر إلى 5,000 دينار أردني ولا يجوز تطبيقها قبل الاعتماد."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-003",
            title="إجراءات المشتريات - الإصدار الثاني (ملغى)",
            source="DIWAN",
            source_ref="DIWAN-2025-114",
            language="ar",
            department="Procurement",
            status="superseded",
            version=2,
            family_id="PROC-001",
            date="2025-11-20",
            access_roles=["staff", "manager", "admin"],
            page=3,
            text="الإصدار الثاني من إجراءات المشتريات (أُلغي واستُبدل بالإصدار الثالث).",
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-004",
            title="Approved Procurement Procedure Summary - Version 3",
            source="SHARED_FOLDERS",
            source_ref="SF-PROC-2026-V3-EN",
            language="en",
            department="Procurement",
            status="approved",
            version=3,
            family_id="PROC-001",
            date="2026-05-10",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "Version 3 of the Procurement Procedure was officially approved on 2026-05-10, "
                "superseding Version 2. Direct purchases up to JOD 2,500 require department "
                "head sign-off; JOD 2,501 to JOD 15,000 require three written quotations."
            ),
            ocr_quality=None,
        ),
    ]
    if not english_approved_only:
        records.insert(
            0,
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
                    "اعتُمد الإصدار الثالث من إجراءات المشتريات بتاريخ 2026-05-10 ليحل محل "
                    "الإصدار الثاني الملغى. يُسمح بالشراء المباشر حتى 2,500 دينار أردني."
                ),
                ocr_quality=None,
            ),
        )
    return records


def test_t1_selects_approved_v3_over_newer_draft_v4_and_lists_prior_versions() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_procurement_family_records())
    agent = DocumentationAgent(llm=FakeGroundedLLM(), retriever=retriever)

    result = agent.answer_query(
        QueryRequest(query="ما أحدث إجراء مشتريات معتمد؟", language="ar"),
        corpus,
        top_k=5,
    )

    assert result.selected_document_id == "DOC-001"
    assert result.prior_version_ids == ["DOC-003"]
    assert result.competing_draft_ids == ["DOC-002"]
    assert result.latency_ms >= 0.0

    payload = result.response.model_dump()
    assert set(payload.keys()) == {"answer", "citations", "warnings", "filing_suggestion"}
    assert payload["filing_suggestion"] is None
    assert payload["citations"][0] == {
        "document_id": "DOC-001",
        "source": "SHARED_FOLDERS",
        "source_ref": "SF-PROC-2026-V3",
        "page": 4,
        "status": "approved",
    }
    assert any("DOC-002" in warning for warning in payload["warnings"])


def test_t1_cross_language_arabic_query_selects_english_approved_v3() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(
        _procurement_family_records(english_approved_only=True),
    )
    agent = DocumentationAgent(llm=FakeGroundedLLM(), retriever=retriever)

    result = agent.answer_query(
        QueryRequest(query="ما أحدث إجراء مشتريات معتمد؟", language="ar"),
        corpus,
        top_k=5,
    )

    assert result.selected_document_id == "DOC-004"
    assert result.response.citations[0].document_id == "DOC-004"
    assert result.response.citations[0].source_ref == "SF-PROC-2026-V3-EN"
    assert result.response.citations[0].status == "approved"
    assert "DOC-003" in result.prior_version_ids
    assert "DOC-002" in result.competing_draft_ids


def test_t1_strips_hallucinated_or_unauthorized_citations() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_procurement_family_records())
    agent = DocumentationAgent(
        llm=FakeGroundedLLM(inject_hallucinated_id="DOC-005-RESTRICTED"),
        retriever=retriever,
    )

    result = agent.answer_query(
        QueryRequest(query="What is the latest approved procurement procedure?", language="en"),
        corpus,
        top_k=5,
    )

    cited_ids = [c.document_id for c in result.response.citations]
    assert "DOC-005-RESTRICTED" not in cited_ids
    assert any("Unverified citation IDs" in w for w in result.response.warnings)


def test_t1_empty_authorized_evidence_returns_safe_insufficient_message() -> None:
    agent = DocumentationAgent(llm=FakeGroundedLLM())

    result = agent.answer_from_authorized_evidence(
        QueryRequest(query="ما هو سقف التفاوض السري في مشروع FALCON-900؟", language="ar"),
        authorized_evidence=[],
    )

    assert result.selected_document_id is None
    assert result.response.citations == []
    assert "لا تتوفر أدلة كافية" in result.response.answer
    assert result.response.warnings


def test_t1_abstention_does_not_leak_unrelated_version_warnings() -> None:
    """When the LLM abstains (insufficient_evidence=True), suppress unrelated draft warnings."""

    class AbstainingLLM:
        @property
        def model_name(self) -> str:
            return "fake-abstaining-llm"

        def generate_grounded_answer(
            self,
            *,
            query: str,
            response_language: str,
            evidence: list[AuthorizedEvidence],
            versioning: object,
        ) -> GroundedLLMOutput:
            return GroundedLLMOutput(
                answer="الأدلة المتوفرة لا تحتوي على إجابة عن هذا السؤال.",
                cited_document_ids=[],
                warnings=[],
                insufficient_evidence=True,
            )

    agent = DocumentationAgent(llm=AbstainingLLM())
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.5)
        for rec in _procurement_family_records()
    ]

    result = agent.answer_from_authorized_evidence(
        QueryRequest(query="where are u from?", language="ar"),
        authorized_evidence=evidence,
    )

    assert result.selected_document_id is None
    assert result.prior_version_ids == []
    assert result.competing_draft_ids == []
    assert result.response.citations == []
    assert result.response.warnings == []


def test_versioning_flags_low_ocr_quality_and_unknown_status() -> None:
    evidence = [
        AuthorizedEvidence(
            id="DOC-007",
            title="مراسلة ممسوحة ضوئياً بدون حالة اعتماد",
            source="DIWAN",
            source_ref="DIWAN-2026-INQ-007",
            language="ar",
            department="Procurement",
            status="unknown",
            version=1,
            family_id="LAB-INQ-2026",
            date="2026-04-02",
            page=1,
            text="نص ممسوح ضوئياً بجودة منخفضة.",
            ocr_quality=0.52,
            similarity_score=0.81,
            rerank_score=0.81,
        )
    ]

    report = resolve_versions(evidence, response_language="ar")

    assert report.primary_family is not None
    assert report.primary_family.selected_approved is None
    assert any("unknown" in w for w in report.warnings)
    assert any("52%" in w for w in report.warnings)


def test_gemini_llm_client_uses_interactions_api_with_json_schema() -> None:
    captured: dict[str, object] = {}

    class FakeInteractions:
        def create(self, **kwargs: object) -> object:
            captured.update(kwargs)
            sample = GroundedLLMOutput(
                answer="الإصدار الثالث معتمد.",
                cited_document_ids=["DOC-001"],
                warnings=[],
                insufficient_evidence=False,
            )
            return SimpleNamespace(output_text=sample.model_dump_json())

    fake_client = SimpleNamespace(interactions=FakeInteractions())
    llm = GeminiLLMClient(model_name="gemini-helium", client=fake_client)
    evidence = [
        AuthorizedEvidence.from_record(
            _procurement_family_records()[0],
            similarity_score=0.92,
        )
    ]
    versioning = resolve_versions(evidence, response_language="ar")

    out = llm.generate_grounded_answer(
        query="ما أحدث إجراء مشتريات معتمد؟",
        response_language="ar",
        evidence=evidence,
        versioning=versioning,
    )

    assert out.cited_document_ids == ["DOC-001"]
    assert captured["model"] == "gemini-helium"
    assert captured["store"] is False
    response_format = captured["response_format"]
    assert isinstance(response_format, dict)
    assert response_format["mime_type"] == "application/json"


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY", "").strip(),
    reason="Live Gemini T1 test skipped when GEMINI_API_KEY is not set (CI mode).",
)
def test_t1_live_gemini_helium_procurement_procedure() -> None:
    """Live end-to-end T1 check using real Gemini embeddings + gemini-helium."""
    cfg = AgentConfig.from_env()
    embedder = GeminiEmbeddingClient(
        model_name=cfg.embedding_model,
        dimensions=cfg.embedding_dimensions,
    )
    retriever = BilingualRetriever(embedder)
    llm = GeminiLLMClient(model_name=cfg.llm_model)
    agent = DocumentationAgent(llm=llm, retriever=retriever)

    corpus = retriever.index_authorized_records(
        _procurement_family_records(english_approved_only=True),
    )
    result = agent.answer_query(
        QueryRequest(query="ما أحدث إجراء مشتريات معتمد؟", language="ar"),
        corpus,
        top_k=4,
    )

    assert result.selected_document_id == "DOC-004"
    assert result.response.citations
    assert result.response.citations[0].document_id == "DOC-004"
    assert result.response.citations[0].status == "approved"
    assert any("DOC-002" in w for w in result.response.warnings)
    assert result.latency_ms > 0.0
    print(
        f"\n[T1 LIVE] model={cfg.llm_model} selected={result.selected_document_id} "
        f"latency_ms={result.latency_ms}\nAnswer: {result.response.answer}\n"
        f"Warnings: {result.response.warnings}"
    )
