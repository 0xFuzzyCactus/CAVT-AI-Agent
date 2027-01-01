"""Local OCR resources, image preprocessing, and Arabic scan quality scoring.

Shared by development, container environments, and the Task 07 scanned Arabic
ingestion pipeline. Keeps imports free of network calls.
"""

from __future__ import annotations

import io
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter, ImageOps

LANGUAGES = ("ara", "eng")
LOW_OCR_QUALITY_THRESHOLD = 0.65
MAX_OCR_DPI = 300

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06ff]")
_VALID_SCRIPT_RE = re.compile(r"[\u0600-\u06ffA-Za-z0-9\s.,:;!?؟،\-()/\"'%+]")
_NOISE_SYMBOL_RE = re.compile(r"[□■▪~`^|\\<>{}\[\]@#$*_]{2,}|[□■]")
_FUSED_ARABIC_DIGIT_RE = re.compile(r"[\u0600-\u06ff][0-9'\"`]|[0-9'\"`][\u0600-\u06ff]")


@dataclass(frozen=True, slots=True)
class OCRPageResult:
    """Structured result of extracting text from a single PDF page."""

    page_number: int
    text: str
    used_ocr: bool
    ocr_quality: float | None
    low_quality_scan: bool = False
    warnings: list[str] = field(default_factory=list)


def tessdata_path() -> Path:
    """Return the configured directory containing Tesseract traineddata files."""
    return Path(os.environ.get("TESSDATA_PREFIX", ".local/tessdata"))


def languages_available() -> bool:
    """Check whether both Arabic and English Tesseract models exist locally."""
    return all((tessdata_path() / f"{code}.traineddata").is_file() for code in LANGUAGES)


def preprocess_scan_image(image: Image.Image) -> Image.Image:
    """Apply grayscale, autocontrast, and gentle denoising before Arabic OCR."""
    gray = ImageOps.grayscale(image)
    contrasted = ImageOps.autocontrast(gray, cutoff=1)
    denoised = contrasted.filter(ImageFilter.MedianFilter(size=3))
    return denoised


def estimate_ocr_quality(text: str, *, expect_arabic: bool = False) -> float:
    """Estimate OCR text reliability in ``[0.0, 1.0]`` using script and noise heuristics.

    This transparent heuristic flags garbled or sparse OCR output so downstream
    grounding and the bilingual UI warn users about unreliable scans instead of
    presenting degraded text as high-confidence evidence.
    """
    stripped = text.strip()
    if not stripped:
        return 0.0

    total_chars = len(stripped)
    valid_chars = len(_VALID_SCRIPT_RE.findall(stripped))
    valid_ratio = valid_chars / total_chars

    noise_hits = len(_NOISE_SYMBOL_RE.findall(stripped))
    noise_penalty = min(0.45, noise_hits * 0.12)

    tokens = stripped.split()
    if not tokens:
        return 0.0
    short_fragments = sum(1 for tok in tokens if len(tok) == 1)
    fragment_ratio = short_fragments / len(tokens)
    fragment_penalty = min(0.35, fragment_ratio * 0.5)

    # Arabic OCR degradation frequently fuses adjacent words (run-on tokens >= 14 chars)
    # or embeds stray digits/quotes directly inside Arabic words (e.g. "'0ا0اديوان").
    run_on_tokens = sum(1 for tok in tokens if len(tok) >= 14 and _ARABIC_CHAR_RE.search(tok))
    run_on_penalty = min(0.35, run_on_tokens * 0.22)

    fused_hits = len(_FUSED_ARABIC_DIGIT_RE.findall(stripped))
    fused_penalty = min(0.35, fused_hits * 0.14)

    # Very short extractions from a full scanned page typically indicate poor recognition.
    length_factor = min(1.0, total_chars / 40.0)

    script_bonus = 0.0
    if expect_arabic and not _ARABIC_CHAR_RE.search(stripped):
        script_bonus = -0.35

    score = (
        (valid_ratio * length_factor)
        - noise_penalty
        - fragment_penalty
        - run_on_penalty
        - fused_penalty
        + script_bonus
    )
    return round(max(0.0, min(1.0, score)), 3)


def character_error_rate(reference: str, hypothesis: str) -> float:
    """Compute Character Error Rate (CER) via Levenshtein edit distance.

    CER = edit_distance(reference, hypothesis) / len(reference).
    Lower is better (0.0 = exact match; >= 1.0 = severe degradation).
    """
    ref = " ".join(reference.split())
    hyp = " ".join(hypothesis.split())
    if not ref:
        return 0.0 if not hyp else 1.0

    # Space-optimized Wagner-Fischer edit distance (O(min(m, n)) memory).
    prev = list(range(len(hyp) + 1))
    for i, ref_char in enumerate(ref, start=1):
        curr = [i] + [0] * len(hyp)
        for j, hyp_char in enumerate(hyp, start=1):
            cost = 0 if ref_char == hyp_char else 1
            curr[j] = min(
                prev[j] + 1,  # deletion
                curr[j - 1] + 1,  # insertion
                prev[j - 1] + cost,  # substitution
            )
        prev = curr
    return round(prev[-1] / len(ref), 4)


def run_ocr_on_page(
    page: pymupdf.Page,
    *,
    page_number: int,
    dpi: int = 180,
    preprocess: bool = True,
    expect_arabic: bool = False,
) -> OCRPageResult:
    """Rasterize and run local Tesseract OCR on a single PyMuPDF page."""
    if not languages_available():
        raise RuntimeError("OCR language models missing; run `make setup` first.")

    safe_dpi = max(72, min(dpi, MAX_OCR_DPI))
    lang_spec = "+".join(LANGUAGES)
    tess_dir = str(tessdata_path())

    if preprocess:
        pix = page.get_pixmap(dpi=safe_dpi, alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        cleaned = preprocess_scan_image(img)
        buf = io.BytesIO()
        cleaned.save(buf, format="PNG")
        with pymupdf.open(stream=buf.getvalue(), filetype="png") as img_doc:
            img_page = img_doc[0]
            tp = img_page.get_textpage_ocr(
                language=lang_spec,
                full=True,
                dpi=safe_dpi,
                tessdata=tess_dir,
            )
            extracted = img_page.get_text(textpage=tp).strip()
    else:
        tp = page.get_textpage_ocr(
            language=lang_spec,
            full=True,
            dpi=safe_dpi,
            tessdata=tess_dir,
        )
        extracted = page.get_text(textpage=tp).strip()

    quality = estimate_ocr_quality(extracted, expect_arabic=expect_arabic)
    low_quality = quality < LOW_OCR_QUALITY_THRESHOLD
    warnings: list[str] = []
    if low_quality:
        warnings.append(
            f"Low Arabic/bilingual OCR quality on page {page_number} "
            f"(score={quality:.2f} < {LOW_OCR_QUALITY_THRESHOLD:.2f}); manual verification advised."
        )

    return OCRPageResult(
        page_number=page_number,
        text=extracted,
        used_ocr=True,
        ocr_quality=quality,
        low_quality_scan=low_quality,
        warnings=warnings,
    )
