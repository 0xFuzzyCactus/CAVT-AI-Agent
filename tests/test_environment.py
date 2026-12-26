from pathlib import Path
from unittest.mock import patch

import httpx
import psycopg
import pytest
from dotenv import dotenv_values
from fastapi import Response
from streamlit.testing.v1 import AppTest

from scripts.setup_env import ROOT, create_env
from src.api import main


def test_local_settings_are_unique_private_and_preserved(tmp_path: Path) -> None:
    template = (ROOT / ".env.example").read_bytes()
    (tmp_path / ".env.example").write_bytes(template)
    create_env(tmp_path)
    path = tmp_path / ".env"
    keys = dotenv_values(path)
    assert keys["POSTGRES_PASSWORD"] and keys["CAVT_DB_PASSWORD"]
    assert keys["POSTGRES_PASSWORD"] != keys["CAVT_DB_PASSWORD"]
    assert path.stat().st_mode & 0o077 == 0
    create_env(tmp_path)
    assert dotenv_values(path) == keys


def test_liveness_does_not_require_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGHOST", raising=False)
    assert main.health() == {"service": "cavt-api", "status": "ok"}
    assert main.vector_ready() is False


def test_readiness_hides_details_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PGHOST", "test.invalid")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    response = Response()
    with patch("psycopg.connect", side_effect=psycopg.Error("private connection details")):
        assert main.ready(response) == {"pgvector": False, "ocr_data": False}
    assert response.status_code == 503


@pytest.mark.parametrize("available", [True, False])
def test_development_console(available: bool) -> None:
    reply = httpx.Response(200, json={"pgvector": True, "ocr_data": True})
    with patch("httpx.get", return_value=reply) as request:
        if not available:
            request.side_effect = httpx.ConnectError("private connection details")
        app = AppTest.from_file(ROOT / "src/ui/app.py").run(timeout=15)
    assert not app.exception
    assert len(app.button) == 1
    assert request.call_args.args[0].endswith("/ready")
    content = "\n".join(str(element.value) for element in app.markdown)
    assert "private connection details" not in content
    assert ("Ready" if available else "Unavailable") in content
