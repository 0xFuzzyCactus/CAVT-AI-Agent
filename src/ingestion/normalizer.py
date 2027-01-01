"""Bilingual Arabic/English text normalization with dual display/search forms.

Maintaining two forms solves a classic Arabic IR trade-off:
- ``display_text`` keeps authentic Arabic orthography for verifiable citations.
- ``normalized_text`` unifies Alef/Yeh/Teh-Marbuta, strips diacritics and
  tatweel, and normalizes Arabic-Indic digits for high-recall search.
"""

from __future__ import annotations

import re
import unicodedata

from src.ingestion.schemas import LanguageCode

_INVISIBLE_CONTROL_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_ARABIC_DIACRITICS_RE = re.compile(r"[\u064b-\u065f\u0670]")
_WHITESPACE_RE = re.compile(r"\s+")

_ARABIC_SEARCH_TABLE = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ى": "ي",
        "ة": "ه",
        "ـ": "",
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
    }
)


def normalize_for_display(text: str) -> str:
    """Normalize Arabic Presentation Forms (NFKC) and strip invisible control characters."""
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = _INVISIBLE_CONTROL_RE.sub("", normalized)
    lines = [_WHITESPACE_RE.sub(" ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def normalize_for_search(text: str, language: LanguageCode = "ar") -> str:
    """Produce a normalized search string optimized for Arabic/English retrieval recall."""
    cleaned = normalize_for_display(text)
    if language == "ar":
        cleaned = _ARABIC_DIACRITICS_RE.sub("", cleaned)
        cleaned = cleaned.translate(_ARABIC_SEARCH_TABLE)
    else:
        # Still normalize Arabic-Indic digits if an English document embeds Arabic numbers.
        cleaned = cleaned.translate(_ARABIC_SEARCH_TABLE)
    return _WHITESPACE_RE.sub(" ", cleaned).strip().lower()
