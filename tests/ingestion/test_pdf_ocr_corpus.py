"""Tests for Task 07: 108-record corpus, hybrid PDF parsing, Arabic OCR quality, and security."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.ingestion.indexing import HashEmbeddingProvider, build_index_records
from src.ingestion.loaders import (
    FixtureValidationError,
    load_document_fixtures,
    load_expected_qa,
)
from src.ingestion.normalizer import normalize_for_display
from src.ingestion.ocr import (
    LOW_OCR_QUALITY_THRESHOLD,
    character_error_rate,
    estimate_ocr_quality,
    languages_available,
)
from src.ingestion.pdf_parser import (
    PDFSecurityError,
    create_native_pdf,
    create_scanned_pdf,
    parse_pdf_pages,
)


def test_mvp_corpus_meets_100_plus_bilingual_two_source_requirement() -> None:
    records = load_document_fixtures("mvp_corpus.json")
    assert len(records) >= 100

    diwan = [r for r in records if r.source == "DIWAN"]
    shared = [r for r in records if r.source == "SHARED_FOLDERS"]
    arabic = [r for r in records if r.language == "ar"]
    english = [r for r in records if r.language == "en"]
    restricted = [r for r in records if "staff" not in r.access_roles]
    low_ocr = [
        r
        for r in records
        if r.ocr_quality is not None and r.ocr_quality < LOW_OCR_QUALITY_THRESHOLD
    ]
    high_ocr = [
        r
        for r in records
        if r.ocr_quality is not None and r.ocr_quality >= LOW_OCR_QUALITY_THRESHOLD
    ]

    assert len(diwan) >= 50
    assert len(shared) >= 50
    assert len(arabic) >= 40
    assert len(english) >= 30
    assert len(restricted) >= 10
    assert len(low_ocr) >= 3
    assert len(high_ocr) >= 3

    # Verify all 108 records index cleanly with agreed 768-dimensional vectors.
    _, stats = build_index_records(records, provider=HashEmbeddingProvider(dimensions=768))
    assert stats.documents_processed == len(records)
    assert stats.chunks_indexed >= len(records)
    assert stats.embedding_dimensions == 768


def test_expected_qa_validates_against_expanded_mvp_corpus() -> None:
    records = {r.id: r for r in load_document_fixtures("mvp_corpus.json")}
    qa_cases = load_expected_qa()
    test_ids = {case.test_id for case in qa_cases}
    assert {"T1", "T2", "T3", "T4"}.issubset(test_ids)

    for case in qa_cases:
        for doc_id in case.expected_document_ids:
            assert doc_id in records
            assert case.role in records[doc_id].access_roles
        for doc_id in case.forbidden_document_ids:
            assert doc_id in records
            assert case.role not in records[doc_id].access_roles


def test_nfkc_normalizes_arabic_presentation_forms_from_pdfs() -> None:
    # Arabic Presentation Forms-B often extracted from native Arabic PDFs.
    presentation_forms = "\ufee5\ufebb \ufee3\ufeae\ufed3\ufee0 \ufee3\ufee6 PDF"
    normalized = normalize_for_display(presentation_forms)
    assert "\ufee5" not in normalized
    assert "PDF" in normalized


def test_character_error_rate_and_quality_heuristics() -> None:
    assert character_error_rate("إجراءات المشتريات", "إجراءات المشتريات") == 0.0
    assert character_error_rate("2026", "2926") == 0.25

    clean_score = estimate_ocr_quality(
        "إجراءات المشتريات المعتمدة ديوان مركز التدريب المهني المتقدم 2026",
        expect_arabic=True,
    )
    garbled_score = estimate_ocr_quality(
        "0 -إجراءات '0ا0اديوانمركزالتدريبالمهني المتقدم2926 □■",
        expect_arabic=True,
    )
    assert clean_score >= LOW_OCR_QUALITY_THRESHOLD
    assert garbled_score < LOW_OCR_QUALITY_THRESHOLD


def test_hybrid_pdf_parser_handles_native_clean_and_degraded_arabic_scans(
    tmp_path: Path,
) -> None:
    assert languages_available(), "Run `make setup` to install Arabic/English Tesseract models"

    native_pdf = create_native_pdf(
        tmp_path / "native_ar.pdf",
        [
            "<div dir='ltr' lang='en' style='font-size:14pt'>"
            "CAVT Approved Procurement Procedure Version 3 (2026-05-10) - Official Policy."
            "</div>"
        ],
    )
    native_pages = parse_pdf_pages(native_pdf, allowed_root=tmp_path)
    assert len(native_pages) == 1
    assert native_pages[0].used_ocr is False
    assert native_pages[0].ocr_quality is None
    assert "Procurement Procedure" in native_pages[0].text

    reference = "إجراءات المشتريات المعتمدة ديوان مركز التدريب المهني المتقدم 2026"
    scan_html = [
        "<div dir='rtl' lang='ar' style='font-size:24pt;text-align:center;line-height:1.8'>"
        "<p>إجراءات المشتريات المعتمدة</p>"
        "<p>ديوان مركز التدريب المهني المتقدم 2026</p>"
        "</div>"
    ]
    clean_pdf = create_scanned_pdf(tmp_path / "clean_ar.pdf", scan_html, degraded=False)
    degraded_pdf = create_scanned_pdf(tmp_path / "degraded_ar.pdf", scan_html, degraded=True)

    clean_res = parse_pdf_pages(clean_pdf, allowed_root=tmp_path, expect_arabic=True)[0]
    degraded_res = parse_pdf_pages(degraded_pdf, allowed_root=tmp_path, expect_arabic=True)[0]

    assert clean_res.used_ocr is True
    assert degraded_res.used_ocr is True
    assert clean_res.ocr_quality is not None and degraded_res.ocr_quality is not None

    clean_cer = character_error_rate(reference, clean_res.text)
    degraded_cer = character_error_rate(reference, degraded_res.text)

    assert clean_cer < 0.15
    assert degraded_cer > clean_cer
    assert clean_res.low_quality_scan is False
    assert degraded_res.low_quality_scan is True
    assert degraded_res.warnings


def test_pdf_parser_enforces_size_page_and_path_traversal_limits(tmp_path: Path) -> None:
    pdf = create_native_pdf(
        tmp_path / "two_pages.pdf",
        ["<p>Page one content for limit test.</p>", "<p>Page two content for limit test.</p>"],
    )

    with pytest.raises(PDFSecurityError, match="size limit"):
        parse_pdf_pages(pdf, allowed_root=tmp_path, max_bytes=10)

    with pytest.raises(PDFSecurityError, match="page limit"):
        parse_pdf_pages(pdf, allowed_root=tmp_path, max_pages=1)

    with pytest.raises(FixtureValidationError, match="Path traversal blocked"):
        parse_pdf_pages("../../etc/passwd", allowed_root=tmp_path)
