import pymupdf
import pytest

from src.ingestion.ocr import LANGUAGES, languages_available, tessdata_path


@pytest.mark.parametrize(
    ("text", "language", "direction"),
    [("إجراءات المشتريات", "ar", "rtl"), ("Procurement 2026", "en", "ltr")],
)
def test_ocr_language_models_load(text: str, language: str, direction: str) -> None:
    """Force raster OCR on clean synthetic text. This is not a scan-quality benchmark."""
    assert languages_available(), "Run make setup to install the OCR data"
    with pymupdf.open() as document:
        page = document.new_page(width=480, height=100)
        page.insert_htmlbox(
            pymupdf.Rect(10, 18, 470, 98),
            f"<div dir='{direction}' lang='{language}' "
            f"style='font-size:32pt;text-align:center'>{text}</div>",
        )
        result = page.get_textpage_ocr(
            language="+".join(LANGUAGES), full=True, dpi=180, tessdata=str(tessdata_path())
        )
        assert text in page.get_text(textpage=result)
