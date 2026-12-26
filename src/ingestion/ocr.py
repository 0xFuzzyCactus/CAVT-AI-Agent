"""Local OCR resources shared by development and container environments."""

import os
from pathlib import Path

LANGUAGES = ("ara", "eng")


def tessdata_path() -> Path:
    return Path(os.environ.get("TESSDATA_PREFIX", ".local/tessdata"))


def languages_available() -> bool:
    return all((tessdata_path() / f"{code}.traineddata").is_file() for code in LANGUAGES)
