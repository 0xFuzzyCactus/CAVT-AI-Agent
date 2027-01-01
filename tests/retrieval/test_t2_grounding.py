"""T2 grounding, partner agreement summarization, and conflict-detection tests (Issue #9).

Aligned directly with Member C's Partner X corpus fixtures (DOC-009, DOC-010,
DOC-011) and covers:
- Chronological dated summary of correspondence, minutes, and approved MoU.
- Verified citations matching ``contracts/response.json`` (zero hallucinations).
- Conflict detection (draft vs approved AND approved vs approved).
- Explicit abstention when authorized evidence is missing.
- Live Gemini ``gemini-helium`` check with ``thinking_level="low"``.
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
from src.agent.summarization import (
    build_chronological_timeline,
    detect_evidence_conflicts,
)
from src.agent.versioning import VersioningReport
from tests.retrieval.test_bilingual_retrieval import FakeMultilingualEmbedder

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


class FakeSummaryLLM:
    """Offline deterministic LLM stub for T2 unit tests in CI."""

    model_name = "fake-summary-llm"

    def __init__(
        self,
        *,
        cited_ids: list[str] | None = None,
        abstain: bool = False,
    ) -> None:
        self._cited_ids = cited_ids
        self._abstain = abstain

    def generate_grounded_answer(
        self,
        *,
        query: str,
        response_language: LanguageCode,
        evidence: Sequence[AuthorizedEvidence],
        versioning: VersioningReport,
    ) -> GroundedLLMOutput:
        return self.generate_with_prompt(system_instruction="", user_payload=query)

    def generate_with_prompt(
        self,
        *,
        system_instruction: str,
        user_payload: str,
    ) -> GroundedLLMOutput:
        if self._abstain:
            return GroundedLLMOutput(
                answer="Insufficient evidence to establish an agreement with Partner Z.",
                cited_document_ids=[],
                warnings=[],
                insufficient_evidence=True,
            )

        is_ar = "Requested response language: ar" in user_payload
        answer = (
            "تم الاتفاق رسمياً مع الشريك X بموجب مذكرة التفاهم المعتمدة DOC-009 (2026-04-18) "
            "ومحضر اللجنة التوجيهية DOC-010 (2026-05-04) على 45 مقعداً تدريبياً لمدة 6 أشهر، "
            "في حين تشير المسودة الأولية المتعارضة DOC-011 (2026-03-28) إلى 30 مقعداً فقط."
            if is_ar
            else (
                "Under approved MoU DOC-009 (2026-04-18) and Steering Committee minutes "
                "DOC-010 (2026-05-04), CAVT and Partner X agreed on 45 trainee seats for "
                "6 months, curriculum sign-off due 2026-06-01, and quarterly quality audits. "
                "Early draft DOC-011 (2026-03-28) conflicts by proposing 30 seats / 4 months."
            )
        )
        return GroundedLLMOutput(
            answer=answer,
            cited_document_ids=self._cited_ids
            if self._cited_ids is not None
            else [
                "DOC-009",
                "DOC-010",
            ],
            warnings=[],
            insufficient_evidence=False,
        )


def _partner_x_records() -> list[DocumentRecord]:
    """Partner X fixtures aligned with Member C's data/fixtures/mvp_corpus.json."""
    return [
        DocumentRecord(
            id="DOC-009",
            title="مذكرة تفاهم الشراكة التدريبية مع الشريك X (Partner X) - النسخة المعتمدة",
            source="DIWAN",
            source_ref="DIWAN-2026-PX-009",
            language="ar",
            department="Partnerships",
            status="approved",
            version=2,
            family_id="PARTNER-X-2026",
            date="2026-04-18",
            access_roles=["staff", "manager", "admin"],
            page=2,
            text=(
                "اتفق مركز CAVT مع الشريك X (Partner X) رسمياً بتاريخ 2026-04-18 على إطلاق "
                "برنامج تدريب مهني مشترك لمدة 6 أشهر يستوعب 45 متدرباً في مسارات الأتمتة "
                "والذكاء الاصطناعي التطبيقي، مع التزام الشريك بتوفير 3 مختبرات ومشرفين فنيين."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-010",
            title="Partner X Joint Steering Committee Minutes - Cohort & Milestone Decisions",
            source="SHARED_FOLDERS",
            source_ref="SF-PX-MINUTES-010",
            language="en",
            department="Partnerships",
            status="approved",
            version=1,
            family_id="PARTNER-X-2026",
            date="2026-05-04",
            access_roles=["staff", "manager", "admin"],
            page=3,
            text=(
                "Steering Committee Meeting Minutes with Partner X (2026-05-04): Confirmed "
                "45 trainee seats for Cohort 1, curriculum sign-off due 2026-06-01, and "
                "quarterly quality audits led jointly by CAVT Quality Assurance."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-011",
            title="مراسلة أولية غير محدثة حول عدد مقاعد الشريك X (تعارض مع المحضر المعتمد)",
            source="DIWAN",
            source_ref="DIWAN-2026-PX-CONFLICT-011",
            language="ar",
            department="Partnerships",
            status="draft",
            version=1,
            family_id="PARTNER-X-2026",
            date="2026-03-28",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "مسودة مراسلة أولية مقترحة قبل التفاوض النهائي مع الشريك X، تشير إلى استيعاب "
                "30 متدرباً فقط بدلاً من 45 متدرباً وبمدة 4 أشهر. يوجد تعارض مباشر بين هذه "
                "المسودة والمذكرة المعتمدة DOC-009 ومحضر اللجنة DOC-010."
            ),
            ocr_quality=None,
        ),
    ]


def test_t2_timeline_orders_dates_and_detects_partner_x_conflict() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.9) for rec in _partner_x_records()
    ]

    timeline = build_chronological_timeline(evidence)
    assert [entry.document_id for entry in timeline] == ["DOC-011", "DOC-009", "DOC-010"]
    assert [entry.date for entry in timeline] == ["2026-03-28", "2026-04-18", "2026-05-04"]

    conflicts = detect_evidence_conflicts(evidence, response_language="en")
    assert len(conflicts) == 1
    assert conflicts[0].kind == "draft_vs_approved"
    assert set(conflicts[0].authoritative_ids) == {"DOC-009", "DOC-010"}
    assert conflicts[0].conflicting_ids == ["DOC-011"]
    assert "DOC-011" in conflicts[0].warning


def test_t2_summarizes_partner_x_with_verified_citations_and_conflict_warning() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_partner_x_records())
    agent = DocumentationAgent(llm=FakeSummaryLLM(), retriever=retriever)

    result = agent.summarize_agreement_query(
        QueryRequest(
            query="What was agreed with Partner X regarding trainee seats and milestones?",
            language="en",
        ),
        corpus,
        top_k=5,
    )

    payload = result.response.model_dump()
    assert set(payload.keys()) == {"answer", "citations", "warnings", "filing_suggestion"}
    assert payload["filing_suggestion"] is None
    assert [c["document_id"] for c in payload["citations"]] == ["DOC-009", "DOC-010"]
    assert payload["citations"][0]["source_ref"] == "DIWAN-2026-PX-009"
    assert payload["citations"][1]["source_ref"] == "SF-PX-MINUTES-010"
    assert any("DOC-011" in w for w in payload["warnings"])
    assert result.latency_ms >= 0.0


def test_t2_abstains_without_fabrication_when_evidence_is_missing() -> None:
    agent = DocumentationAgent(llm=FakeSummaryLLM(abstain=True))

    result = agent.summarize_agreement_from_evidence(
        QueryRequest(query="ما الذي تم الاتفاق عليه مع الشريك غير الموجود Z؟", language="ar"),
        authorized_evidence=[],
    )

    assert result.response.citations == []
    assert result.timeline == []
    assert "لا تتوفر أدلة كافية" in result.response.answer
    assert result.response.warnings


def test_t2_detects_conflict_between_two_approved_records() -> None:
    conflicting_approved = [
        AuthorizedEvidence(
            id="DOC-CONF-1",
            title="سياسة ساعات الدوام الرسمي",
            source="SHARED_FOLDERS",
            source_ref="SF-HR-2026-005",
            language="ar",
            department="HR",
            status="approved",
            version=1,
            family_id="HR-HOURS-2026",
            date="2026-02-01",
            page=3,
            text="ساعات الدوام الرسمي هي من 08:00 حتى 16:00.",
            ocr_quality=None,
            similarity_score=0.9,
            rerank_score=0.9,
        ),
        AuthorizedEvidence(
            id="DOC-CONF-2",
            title="HR Circular on Official Working Hours",
            source="DIWAN",
            source_ref="DIWAN-CIR-2026-0110",
            language="en",
            department="HR",
            status="approved",
            version=1,
            family_id="HR-HOURS-2026",
            date="2026-02-01",
            page=1,
            text="Official working hours for all CAVT staff are 08:30 to 16:30.",
            ocr_quality=None,
            similarity_score=0.89,
            rerank_score=0.89,
        ),
    ]

    conflicts = detect_evidence_conflicts(conflicting_approved, response_language="ar")
    assert len(conflicts) == 1
    assert conflicts[0].kind == "approved_vs_approved"
    assert set(conflicts[0].conflicting_ids) == {"DOC-CONF-1", "DOC-CONF-2"}


def test_t2_strips_hallucinated_citations_from_summary() -> None:
    evidence = [
        AuthorizedEvidence.from_record(rec, similarity_score=0.9) for rec in _partner_x_records()
    ]
    agent = DocumentationAgent(
        llm=FakeSummaryLLM(cited_ids=["DOC-009", "DOC-FAKE-999"]),
    )

    result = agent.summarize_agreement_from_evidence(
        QueryRequest(query="What was agreed with Partner X?", language="en"),
        evidence,
    )

    assert [c.document_id for c in result.response.citations] == ["DOC-009"]
    assert any("Unverified citation IDs" in w for w in result.response.warnings)


def test_gemini_llm_passes_low_thinking_level_for_fast_latency() -> None:
    captured: dict[str, object] = {}

    class FakeInteractions:
        def create(self, **kwargs: object) -> object:
            captured.update(kwargs)
            sample = GroundedLLMOutput(
                answer="Agreed on 45 seats.",
                cited_document_ids=["DOC-009"],
                warnings=[],
                insufficient_evidence=False,
            )
            return SimpleNamespace(output_text=sample.model_dump_json())

    llm = GeminiLLMClient(
        model_name="gemini-helium",
        thinking_level="low",
        client=SimpleNamespace(interactions=FakeInteractions()),
    )
    out = llm.generate_with_prompt(system_instruction="sys", user_payload="usr")

    assert out.answer == "Agreed on 45 seats."
    assert captured["generation_config"] == {"thinking_level": "low"}
    assert captured["store"] is False


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY", "").strip(),
    reason="Live Gemini T2 test skipped when GEMINI_API_KEY is not set (CI mode).",
)
def test_t2_live_gemini_helium_partner_x_summary() -> None:
    """Live end-to-end T2 summary using real Gemini embeddings + gemini-helium (low thinking)."""
    cfg = AgentConfig.from_env()
    embedder = GeminiEmbeddingClient(
        model_name=cfg.embedding_model,
        dimensions=cfg.embedding_dimensions,
    )
    retriever = BilingualRetriever(embedder)
    llm = GeminiLLMClient(model_name=cfg.llm_model, thinking_level="low")
    agent = DocumentationAgent(llm=llm, retriever=retriever)

    corpus = retriever.index_authorized_records(_partner_x_records())
    result = agent.summarize_agreement_query(
        QueryRequest(
            query="What was agreed with Partner X regarding trainee seats and milestones?",
            language="en",
        ),
        corpus,
        top_k=4,
    )

    cited_ids = {c.document_id for c in result.response.citations}
    assert "DOC-009" in cited_ids
    assert "DOC-010" in cited_ids
    assert "45" in result.response.answer
    assert any("DOC-011" in w for w in result.response.warnings)
    assert result.latency_ms > 0.0
    print(
        f"\n[T2 LIVE] model={cfg.llm_model} thinking=low latency_ms={result.latency_ms}\n"
        f"Citations: {[c.document_id for c in result.response.citations]}\n"
        f"Answer: {result.response.answer}\n"
        f"Warnings: {result.response.warnings}"
    )
