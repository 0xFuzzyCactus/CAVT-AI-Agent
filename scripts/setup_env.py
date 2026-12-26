"""Generate local configuration once and fetch pinned Tesseract language data."""

import argparse
import hashlib
import os
import secrets
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVISION = "87416418657359cb625c412a48b6e1d6d41c29bd"
CHECKSUMS = {
    "ara": "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
}


def create_env(root: Path) -> None:
    target = root / ".env"
    if target.exists():
        return
    template = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("POSTGRES_PASSWORD", "CAVT_DB_PASSWORD"):
        template = template.replace(f"{key}=\n", f"{key}={secrets.token_urlsafe(32)}\n")
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(template)


def prepare_ocr(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for language, digest in CHECKSUMS.items():
        target = directory / f"{language}.traineddata"
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            continue
        url = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{REVISION}"
        with urlopen(f"{url}/{target.name}", timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError(f"Checksum mismatch for {target.name}")
        target.write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--env-only", action="store_true")
    group.add_argument("--ocr-only", action="store_true")
    args = parser.parse_args()
    if not args.ocr_only:
        create_env(ROOT)
    if not args.env_only:
        prepare_ocr(ROOT / ".local" / "tessdata")
