"""Cross-language retrieval tests for Task 03 / Issue #4.

- Offline tests run deterministically in CI without external API keys.
- The live Gemini test runs automatically when ``GEMINI_API_KEY`` is configured
  in the local environment or ``.env`` file.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from dotenv import load_dotenv

from src.agent.config import AgentConfig
from src.agent.embeddings import GeminiEmbeddingClient, normalize_vector
from src.agent.retrieval import BilingualRetriever, cosine_similarity, detect_query_language
from src.agent.schemas import DocumentRecord

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env", override=False)


class FakeMultilingualEmbedder:
    """Deterministic bilingual concept embedder for offline CI tests.

    Maps Arabic and English terms for the same institutional concepts onto
    shared unit vector axes so CI verifies cross-language retrieval logic
    without making network calls.
    """

    model_name = "fake-multilingual-test"
    dimensions = 4

    _CONCEPTS: tuple[tuple[str, ...], ...] = (
        ("procurement", "purchasing", "vendor", "توريد", "المشتريات", "مشتريات", "إجراء", "معتمد"),
        (
            "partner",
            "agreement",
            "mou",
            "apprenticeship",
            "شريك",
            "الشريك",
            "اتفاق",
            "شراكات",
            "محضر",
        ),
        ("training", "report", "workshop", "filing", "تدريب", "تقرير", "حفظ", "تصنيف"),
        ("safety", "welding", "follow-up", "inspection", "سلامة", "متابعة", "مراسلة", "اعتماد"),
    )

    def _encode(self, text: str) -> list[float]:
        lowered = text.casefold()
        vec = [0.05] * self.dimensions
        for axis, keywords in enumerate(self._CONCEPTS):
            hits = sum(1 for kw in keywords if kw in lowered)
            vec[axis] += float(hits)
        return normalize_vector(vec)

    def embed_query(self, query: str) -> list[float]:
        return self._encode(query)

    def embed_documents(
        self,
        texts: Sequence[str],
        *,
        titles: Sequence[str | None] | None = None,
    ) -> list[list[float]]:
        out: list[list[float]] = []
        for idx, text in enumerate(texts):
            title = titles[idx] if titles is not None else ""
            out.append(self._encode(f"{title or ''} {text}"))
        return out


def _sample_bilingual_records() -> list[DocumentRecord]:
    """Approved synthetic Arabic and English records for cross-language testing."""
    return [
        DocumentRecord(
            id="DOC-PROC-003",
            title="CAVT Standard Procurement Procedure v3",
            source="SHARED_FOLDERS",
            source_ref="SF-PROC-2026-003",
            language="en",
            department="Procurement",
            status="approved",
            version=3,
            family_id="PROC-001",
            date="2026-05-10",
            access_roles=["staff", "manager"],
            page=4,
            text=(
                "Approved Procurement Procedure v3. Direct purchasing up to 2,500 JOD. "
                "Purchases above 2,500 JOD require three sealed vendor quotations."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-PART-002",
            title="محضر اجتماع لجنة الشراكات مع الشريك X",
            source="SHARED_FOLDERS",
            source_ref="SF-PART-2026-019",
            language="ar",
            department="Partnerships",
            status="approved",
            version=1,
            family_id="PART-X-2026",
            date="2026-07-03",
            access_roles=["staff", "manager"],
            page=2,
            text=(
                "تم الاتفاق مع الشريك X على تدريب 20 متدرباً في مسار الروبوتات الصناعية "
                "لمدة 12 شهراً بمكافأة شهرية 350 ديناراً."
            ),
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-TRAIN-001",
            title="تقرير ورشة التدريب المهني في اللحام",
            source="SHARED_FOLDERS",
            source_ref="SF-TRAIN-2026-008",
            language="ar",
            department="Training & Quality Assurance",
            status="approved",
            version=1,
            family_id="TRAIN-2026",
            date="2026-04-22",
            access_roles=["staff", "manager"],
            page=1,
            text="تقرير تقييم دورة التدريب العملي لـ 18 متدرباً بنسبة نجاح 94%.",
            ocr_quality=None,
        ),
        DocumentRecord(
            id="DOC-DIW-102",
            title="Safety Inspection Follow-Up Notice for Welding Lab",
            source="DIWAN",
            source_ref="DIWAN-IN-2026-0914",
            language="en",
            department="Facilities",
            status="approved",
            version=1,
            family_id="SAFE-2026",
            date="2026-12-01",
            access_roles=["staff", "manager"],
            page=2,
            text=(
                "Safety inspection notice for Welding Lab B requiring a follow-up "
                "corrective action report within 10 business days."
            ),
            ocr_quality=None,
        ),
    ]


def test_normalize_vector_produces_unit_norm_and_handles_zero() -> None:
    unit = normalize_vector([3.0, 4.0])
    assert pytest.approx(float(np.linalg.norm(unit)), abs=1e-6) == 1.0
    assert normalize_vector([0.0, 0.0, 0.0]) == [0.0, 0.0, 0.0]


def test_config_defaults_match_coordinated_gemini_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_LLM_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_DIMENSIONS", raising=False)
    cfg = AgentConfig.from_env()
    assert cfg.llm_model == "gemini-helium"
    assert cfg.embedding_model == "gemini-embedding-001"
    assert cfg.embedding_dimensions == 768


def test_gemini_embedding_client_passes_task_types_and_normalizes() -> None:
    calls: list[dict[str, object]] = []

    class FakeModels:
        def embed_content(self, *, model: str, contents: object, config: object) -> object:
            calls.append({"model": model, "contents": contents, "config": config})
            if isinstance(contents, list):
                embs = [SimpleNamespace(values=[3.0, 4.0]) for _ in contents]
            else:
                embs = [SimpleNamespace(values=[0.0, 5.0])]
            return SimpleNamespace(embeddings=embs)

    fake_client = SimpleNamespace(models=FakeModels())
    embedder = GeminiEmbeddingClient(
        model_name="gemini-embedding-001",
        dimensions=768,
        client=fake_client,
    )

    doc_vecs = embedder.embed_documents(["نص تجريبي"], titles=["عنوان"])
    query_vec = embedder.embed_query("سؤال تجريبي")

    assert len(doc_vecs) == 1
    assert pytest.approx(float(np.linalg.norm(doc_vecs[0])), abs=1e-6) == 1.0
    assert pytest.approx(float(np.linalg.norm(query_vec)), abs=1e-6) == 1.0
    assert calls[0]["config"].task_type == "RETRIEVAL_DOCUMENT"
    assert calls[0]["config"].output_dimensionality == 768
    assert calls[1]["config"].task_type == "RETRIEVAL_QUERY"
    assert calls[1]["config"].output_dimensionality == 768


def test_arabic_query_retrieves_english_reference() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_sample_bilingual_records())

    output = retriever.retrieve("ما أحدث إجراء مشتريات معتمد؟", corpus, top_k=3)

    assert output.query_language == "ar"
    assert output.results
    top = output.results[0]
    assert top.id == "DOC-PROC-003"
    assert top.language == "en"
    assert top.source_ref == "SF-PROC-2026-003"
    assert output.latency_ms >= 0.0


def test_english_query_retrieves_arabic_reference() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    corpus = retriever.index_authorized_records(_sample_bilingual_records())

    output = retriever.retrieve("What was agreed with Partner X in the MOU?", corpus, top_k=3)

    assert output.query_language == "en"
    assert output.results
    top = output.results[0]
    assert top.id == "DOC-PART-002"
    assert top.language == "ar"
    assert top.source_ref == "SF-PART-2026-019"


def test_evidence_never_leaks_access_roles_or_unauthorized_docs() -> None:
    retriever = BilingualRetriever(FakeMultilingualEmbedder())
    authorized_only = [r for r in _sample_bilingual_records() if r.id != "DOC-PROC-003"]
    corpus = retriever.index_authorized_records(authorized_only)

    output = retriever.retrieve("ما أحدث إجراء مشتريات معتمد؟", corpus, top_k=4)

    returned_ids = {item.id for item in output.results}
    assert "DOC-PROC-003" not in returned_ids
    for item in output.results:
        assert not hasattr(item, "access_roles")


def test_language_detection_and_cosine_helpers() -> None:
    assert detect_query_language("ما هي سياسة المشتريات؟") == "ar"
    assert detect_query_language("Latest procurement procedure") == "en"
    assert pytest.approx(cosine_similarity([1.0, 0.0], [1.0, 0.0]), abs=1e-6) == 1.0
    assert pytest.approx(cosine_similarity([1.0, 0.0], [0.0, 1.0]), abs=1e-6) == 0.0


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY", "").strip(),
    reason="Live Gemini API test skipped when GEMINI_API_KEY is not set (CI mode).",
)
def test_live_gemini_cross_language_retrieval() -> None:
    """Verify real Gemini gemini-embedding-001 Arabic <-> English retrieval."""
    cfg = AgentConfig.from_env()
    embedder = GeminiEmbeddingClient(
        model_name=cfg.embedding_model,
        dimensions=cfg.embedding_dimensions,
    )
    retriever = BilingualRetriever(embedder)
    corpus = retriever.index_authorized_records(_sample_bilingual_records())

    ar_to_en = retriever.retrieve("ما أحدث إجراء مشتريات معتمد؟", corpus, top_k=3)
    assert ar_to_en.results[0].id == "DOC-PROC-003"
    assert ar_to_en.results[0].language == "en"

    en_to_ar = retriever.retrieve(
        "What was agreed with Partner X about the apprenticeship stipend?",
        corpus,
        top_k=3,
    )
    assert en_to_ar.results[0].id == "DOC-PART-002"
    assert en_to_ar.results[0].language == "ar"
