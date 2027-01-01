"""Integration and security tests for the Task 05 bilingual RTL/LTR query interface."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from src.ui.api_client import submit_query
from src.ui.sanitize import escape_html

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_PATH = REPO_ROOT / "src" / "ui" / "app.py"


def _ready_ok(*_args, **_kwargs) -> httpx.Response:
    return httpx.Response(200, json={"pgvector": True, "ocr_data": True})


@pytest.mark.parametrize(
    ("lang", "query", "expected_dir"),
    [
        ("ar", "ما أحدث إجراء مشتريات معتمد؟", "direction: rtl"),
        ("en", "What is the latest approved procurement procedure?", "direction: ltr"),
    ],
)
def test_bilingual_query_flow_renders_answer_and_citations(
    lang: str, query: str, expected_dir: str
) -> None:
    live_reply = httpx.Response(
        200,
        json={
            "answer": "الإصدار الثالث هو الإجراء المعتمد.",
            "citations": [
                {
                    "document_id": "DOC-001",
                    "source": "DIWAN",
                    "source_ref": "DIWAN-001",
                    "page": 4,
                    "status": "approved",
                }
            ],
            "warnings": [],
            "filing_suggestion": None,
        },
    )

    with (
        patch("httpx.get", side_effect=_ready_ok),
        patch("httpx.post", return_value=live_reply) as post_mock,
    ):
        app = AppTest.from_file(APP_PATH).run(timeout=15)
        assert not app.exception
        app.radio[0].set_value(lang).run(timeout=15)
        app.chat_input[0].set_value(query).run(timeout=15)

    assert not app.exception
    # Verify strict API contract: client NEVER sends user roles.
    sent_payload = post_mock.call_args.kwargs["json"]
    assert sent_payload == {"query": query, "language": lang}
    assert "role" not in sent_payload
    assert "access_roles" not in sent_payload

    rendered = "\n".join(str(el.value) for el in app.markdown)
    assert expected_dir in rendered
    assert "DOC-001" in rendered
    assert "DIWAN-001" in rendered


def test_contract_preview_fallback_when_query_endpoint_not_deployed() -> None:
    not_found = httpx.Response(404, json={"detail": "Not Found"})
    with patch("httpx.post", return_value=not_found):
        outcome = submit_query("ما أحدث إجراء مشتريات معتمد؟", "ar")

    assert outcome.mode == "contract_preview"
    assert outcome.citations
    assert outcome.citations[0].document_id == "DOC-001"
    assert any("contracts/response.json" in w for w in outcome.warnings)


def test_xss_payload_in_answer_and_citation_is_escaped() -> None:
    malicious = '<script>alert("xss")</script>'
    assert "<script>" not in escape_html(malicious)
    assert "&lt;script&gt;" in escape_html(malicious)

    xss_reply = httpx.Response(
        200,
        json={
            "answer": f"Safe text {malicious}",
            "citations": [
                {
                    "document_id": "DOC-XSS",
                    "source": "DIWAN",
                    "source_ref": malicious,
                    "page": 1,
                    "status": "approved",
                }
            ],
            "warnings": [malicious],
            "filing_suggestion": None,
        },
    )
    with (
        patch("httpx.get", side_effect=_ready_ok),
        patch("httpx.post", return_value=xss_reply),
    ):
        app = AppTest.from_file(APP_PATH).run(timeout=15)
        app.chat_input[0].set_value("test xss").run(timeout=15)

    rendered = "\n".join(str(el.value) for el in app.markdown)
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_backend_error_never_leaks_internal_details() -> None:
    with patch("httpx.post", side_effect=httpx.ConnectError("internal-pg-secret:5432")):
        outcome = submit_query("test error", "en")

    assert outcome.mode == "error"
    assert outcome.error_message is not None
    assert "internal-pg-secret" not in outcome.error_message
