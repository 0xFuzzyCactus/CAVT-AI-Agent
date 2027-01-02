"""Deployment, clean-clone setup, and repository hygiene checks (Task 14 / Issue #15)."""

from __future__ import annotations

import hashlib
import io
from email.message import Message
from pathlib import Path
from urllib.error import HTTPError

import pytest

from scripts import check_repo_hygiene, setup_env

ROOT = Path(__file__).resolve().parents[1]


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_repository_hygiene_passes_on_current_checkout() -> None:
    assert check_repo_hygiene.scan_repository(ROOT) == []


@pytest.mark.parametrize(
    "bad_path",
    [
        ".env",
        ".env.production",
        "secrets/server.pem",
        "tls/private.key",
        ".streamlit/secrets.toml",
        ".local/tessdata/ara.traineddata",
        "data/real_sample.pdf",
        "models/weights.gguf",
    ],
)
def test_hygiene_blocks_forbidden_tracked_paths(bad_path: str) -> None:
    assert check_repo_hygiene.check_forbidden_path(bad_path) is not None


@pytest.mark.parametrize(
    "allowed_path",
    [
        ".env.example",
        "data/README.md",
        "data/fixtures/initial_samples.json",
        "data/fixtures/mvp_corpus.json",
        "contracts/document.json",
        "src/api/main.py",
    ],
)
def test_hygiene_allows_approved_repo_paths(allowed_path: str) -> None:
    assert check_repo_hygiene.check_forbidden_path(allowed_path) is None


def test_hygiene_detects_secret_patterns_without_echoing_secret_values() -> None:
    fake_google_key = "AIza" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r"
    fake_gh_token = "gho_" + "X" * 36
    fake_pem_header = "-----BEGIN " + "RSA PRIVATE KEY-----"

    google_hits = check_repo_hygiene.scan_text_content("src/example.py", f"KEY='{fake_google_key}'")
    assert len(google_hits) == 1
    assert "google_api_key" in google_hits[0]
    assert fake_google_key not in google_hits[0]

    gh_hits = check_repo_hygiene.scan_text_content("scripts/run.sh", f"TOKEN={fake_gh_token}")
    assert len(gh_hits) == 1
    assert "github_token" in gh_hits[0]
    assert fake_gh_token not in gh_hits[0]

    pem_hits = check_repo_hygiene.scan_text_content("config/cert.txt", fake_pem_header)
    assert len(pem_hits) == 1
    assert "private_key_block" in pem_hits[0]

    env_hits = check_repo_hygiene.scan_text_content(
        ".env.example",
        "POSTGRES_PASSWORD=\nGEMINI_API_KEY=not-empty-placeholder\n",
    )
    assert len(env_hits) == 1
    assert "GEMINI_API_KEY" in env_hits[0]
    assert "not-empty-placeholder" not in env_hits[0]


def test_download_with_retries_recovers_from_transient_503() -> None:
    attempts = {"count": 0}
    sleeps: list[float] = []

    def flaky_opener(url: str, *, timeout: int = 60) -> _FakeHTTPResponse:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise HTTPError(url, 503, "Backend.max_conn reached", Message(), io.BytesIO(b""))
        return _FakeHTTPResponse(b"ocr-model-bytes")

    data = setup_env.download_with_retries(
        "https://example.invalid/ara.traineddata",
        max_attempts=4,
        base_delay=0.5,
        opener=flaky_opener,
        sleep=sleeps.append,
    )
    assert data == b"ocr-model-bytes"
    assert attempts["count"] == 3
    assert sleeps == [0.5, 1.0]


def test_prepare_ocr_rejects_checksum_mismatch_without_leaving_corrupt_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(setup_env, "CHECKSUMS", {"ara": hashlib.sha256(b"expected").hexdigest()})

    def bad_opener(_url: str, *, timeout: int = 60) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(b"tampered-bytes")

    with pytest.raises(RuntimeError, match="Checksum mismatch"):
        setup_env.prepare_ocr(tmp_path, opener=bad_opener, sleep=lambda _s: None)

    assert not (tmp_path / "ara.traineddata").exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_dockerfile_dockerignore_and_compose_security_invariants() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY contracts/ contracts/" in dockerfile
    assert "COPY data/fixtures/ data/fixtures/" in dockerfile
    assert "USER cavt" in dockerfile
    assert "COPY .env" not in dockerfile

    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for required_ignore in (".env", ".local/", ".venv/", ".tools/", ".git/", "*.pdf"):
        assert required_ignore in dockerignore

    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert "127.0.0.1:${API_PORT:-8000}:8000" in compose
    assert "127.0.0.1:${UI_PORT:-8501}:8501" in compose
