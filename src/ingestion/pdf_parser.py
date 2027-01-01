"""Secure hybrid PDF parser with automatic native vs. scanned OCR routing.

Enforces resource-exhaustion safeguards (maximum file size and maximum page
count) and path-traversal protection before opening any PDF document.
"""

from __future__ import annotations

import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

from src.ingestion.loaders import resolve_safe_path
from src.ingestion.ocr import OCRPageResult, run_ocr_on_page

MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MiB cap against decompression/resource bombs
MAX_PDF_PAGES = 100
MIN_NATIVE_TEXT_CHARS = 25


class PDFSecurityError(ValueError):
    """Raised when a PDF violates file-size, page-count, or path security bounds."""


def parse_pdf_pages(
    pdf_path: str | Path,
    *,
    allowed_root: Path | None = None,
    ocr_dpi: int = 180,
    max_bytes: int = MAX_PDF_BYTES,
    max_pages: int = MAX_PDF_PAGES,
    expect_arabic: bool = False,
) -> list[OCRPageResult]:
    """Extract text page-by-page, routing image-only pages to Arabic/English OCR."""
    if allowed_root is not None:
        raw_candidate = Path(pdf_path)
        target = (
            raw_candidate
            if raw_candidate.is_absolute() or (allowed_root / raw_candidate).exists()
            else raw_candidate.resolve()
        )
        path = resolve_safe_path(allowed_root, target)
    else:
        path = Path(pdf_path).resolve()
    if not path.is_file():
        raise PDFSecurityError(f"PDF file not found: {path}")

    size_bytes = path.stat().st_size
    if size_bytes <= 0:
        raise PDFSecurityError(f"PDF file is empty: {path.name}")
    if size_bytes > max_bytes:
        raise PDFSecurityError(
            f"PDF size limit exceeded ({size_bytes} bytes > {max_bytes} bytes): {path.name}"
        )

    results: list[OCRPageResult] = []
    try:
        document = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001 — PyMuPDF raises generic RuntimeError/FileDataError
        raise PDFSecurityError(f"Unable to open PDF safely ({path.name}): {exc}") from exc

    with document:
        if document.page_count > max_pages:
            raise PDFSecurityError(
                f"PDF page limit exceeded ({document.page_count} > {max_pages}): {path.name}"
            )

        for idx in range(document.page_count):
            page = document[idx]
            page_num = idx + 1
            native_text = page.get_text("text").strip()

            if len(native_text) >= MIN_NATIVE_TEXT_CHARS:
                results.append(
                    OCRPageResult(
                        page_number=page_num,
                        text=native_text,
                        used_ocr=False,
                        ocr_quality=None,
                        low_quality_scan=False,
                        warnings=[],
                    )
                )
            else:
                results.append(
                    run_ocr_on_page(
                        page,
                        page_number=page_num,
                        dpi=ocr_dpi,
                        preprocess=True,
                        expect_arabic=expect_arabic,
                    )
                )

    return results


def create_native_pdf(
    output_path: Path,
    pages_html: list[str],
    *,
    width: float = 595,
    height: float = 420,
) -> Path:
    """Create a clean, deterministic synthetic native digital PDF."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        for html_body in pages_html:
            page = doc.new_page(width=width, height=height)
            page.insert_htmlbox(pymupdf.Rect(36, 36, width - 36, height - 36), html_body)
        doc.save(output_path)
    return output_path


def create_scanned_pdf(
    output_path: Path,
    pages_html: list[str],
    *,
    degraded: bool = False,
    dpi: int = 160,
    seed: int = 42,
) -> Path:
    """Create a synthetic image-only PDF (clean scan or degraded noisy/skewed scan).

    Used to test and document real Tesseract Arabic OCR behavior transparently.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    render_dpi = 85 if degraded else dpi

    with pymupdf.open() as source_doc, pymupdf.open() as scanned_doc:
        for html_body in pages_html:
            src_page = source_doc.new_page(width=595, height=300)
            src_page.insert_htmlbox(pymupdf.Rect(28, 28, 567, 272), html_body)
            pix = src_page.get_pixmap(dpi=render_dpi, alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

            if degraded:
                # Simulate real office scanner degradation: slight skew, blur, and speckle noise.
                img = img.rotate(2.4, resample=Image.Resampling.BICUBIC, fillcolor=(242, 240, 235))
                img = img.filter(ImageFilter.GaussianBlur(radius=1.1))
                pixels = img.load()
                if pixels is not None:
                    for y in range(0, img.height, 2):
                        for x in range(0, img.width, 2):
                            if rng.random() < 0.08:
                                tone = rng.randint(120, 210)
                                pixels[x, y] = (tone, tone, tone)

            buf = io.BytesIO()
            img.save(buf, format="PNG")
            out_page = scanned_doc.new_page(width=595, height=300)
            out_page.insert_image(out_page.rect, stream=buf.getvalue())

        scanned_doc.save(output_path)
    return output_path
