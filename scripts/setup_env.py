"""Generate local configuration once and fetch pinned Tesseract language data."""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVISION = "87416418657359cb625c412a48b6e1d6d41c29bd"
CHECKSUMS = {
    "ara": "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
}
TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})


def create_env(root: Path) -> None:
    """Create a private local ``.env`` from ``.env.example`` without overwriting existing values."""
    target = root / ".env"
    if target.exists():
        return
    template = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("POSTGRES_PASSWORD", "CAVT_DB_PASSWORD"):
        template = template.replace(f"{key}=\n", f"{key}={secrets.token_urlsafe(32)}\n")
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(template)


def download_with_retries(
    url: str,
    *,
    max_attempts: int = 4,
    base_delay: float = 1.5,
    timeout: int = 60,
    opener: Callable[..., object] = urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """Fetch a remote artifact with bounded exponential backoff on transient errors."""
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with opener(url, timeout=timeout) as response:  # type: ignore[union-attr]
                return response.read()
        except HTTPError as exc:
            last_error = exc
            if exc.code not in TRANSIENT_HTTP_STATUSES or attempt == max_attempts:
                raise
        except (URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt == max_attempts:
                raise
        sleep(base_delay * (2 ** (attempt - 1)))
    assert last_error is not None
    raise last_error


def prepare_ocr(
    directory: Path,
    *,
    opener: Callable[..., object] = urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Download pinned Arabic and English Tesseract models and verify SHA-256 digests."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for language, digest in CHECKSUMS.items():
        target = directory / f"{language}.traineddata"
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            continue
        url = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{REVISION}/{target.name}"
        data = download_with_retries(url, opener=opener, sleep=sleep)
        if hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError(f"Checksum mismatch for {target.name}")
        tmp_path = directory / f".{target.name}.{os.getpid()}.tmp"
        try:
            tmp_path.write_bytes(data)
            os.replace(tmp_path, target)
        finally:
            if tmp_path.exists():
                tmp_path.unlink()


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
