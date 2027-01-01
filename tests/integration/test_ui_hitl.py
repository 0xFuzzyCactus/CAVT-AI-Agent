"""Integration and security tests for Task 11 (#12) bilingual HITL demo UI."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from src.api.access import AuthorizedRepository
from src.api.auth import create_default_demo_sessions
from src.api.main import create_app
from src.api.reviews import ReviewService
from src.ui.api_client import (
    fetch_audit_log,
    open_authorized_document,
    submit_query,
    submit_review_decision,
)
from src.ui.sanitize import escape_html

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_PATH = REPO_ROOT / "src" / "ui" / "app.py"


def _ready_ok(*_args, **_kwargs) -> httpx.Response:
    return httpx.Response(200, json={"pgvector": True, "ocr_data": True})


def _sample_override(folder: str = "/Shared/Training/Reports/2026/Q2") -> dict[str, object]:
    return {
        "category": "Training Reports",
        "owner_department": "Training & Quality",
        "folder": folder,
        "tags": ["training", "report", "q2"],
        "guide_ref": "GUIDE-SEC-3.2",
        "rationale": "Reviewer updated target subfolder to Q2.",
    }


@pytest.mark.parametrize("decision", ["approve", "override"])
def test_hitl_blocks_unconfirmed_approve_or_override_before_network(decision: str) -> None:
    with patch("httpx.post") as post_mock:
        outcome = submit_review_decision(
            action_id="ACT-2026-0001",
            document_id="DOC-008",
            decision=decision,  # type: ignore[arg-type]
            confirmed=False,
            override=_sample_override() if decision == "override" else None,
            reason="Missing confirmation check",
            language="ar",
            session_token="fake-token",
        )

    assert outcome.record is None
    assert outcome.error_message is not None
    post_mock.assert_not_called()


def test_hitl_override_sends_strict_contract_without_actor_or_role() -> None:
    audit_reply = httpx.Response(
        200,
        json={
            "audit_id": "AUD-1234ABCD",
            "action_id": "ACT-2026-0002",
            "document_id": "DOC-008",
            "actor": "manager.demo",
            "decision": "override",
            "decided_at": "2026-05-10T10:15:00Z",
            "simulated": True,
            "source_modified": False,
            "applied_filing": _sample_override(),
        },
    )

    with patch("httpx.post", return_value=audit_reply) as post_mock:
        outcome = submit_review_decision(
            action_id="ACT-2026-0002",
            document_id="DOC-008",
            decision="override",
            confirmed=True,
            override=_sample_override(),
            reason="Updated subfolder to Q2",
            language="en",
            session_token="secret-demo-token",
        )

    assert outcome.error_message is None
    assert outcome.record is not None
    assert outcome.record.simulated is True
    assert outcome.record.source_modified is False
    assert outcome.record.actor == "manager.demo"

    sent_payload = post_mock.call_args.kwargs["json"]
    sent_headers = post_mock.call_args.kwargs["headers"]
    assert sent_headers == {"Authorization": "Bearer secret-demo-token"}
    assert "actor" not in sent_payload
    assert "role" not in sent_payload
    assert sent_payload["confirmed"] is True
    assert sent_payload["decision"] == "override"


def test_hitl_duplicate_replay_409_returns_safe_localized_error() -> None:
    conflict = httpx.Response(
        409,
        json={"error_code": "invalid_request", "message": "Review action already recorded."},
    )
    with patch("httpx.post", return_value=conflict):
        outcome = submit_review_decision(
            action_id="ACT-DUP-01",
            document_id="DOC-008",
            decision="reject",
            confirmed=False,
            override=None,
            reason="Duplicate test",
            language="ar",
            session_token="tok",
        )

    assert outcome.record is None
    assert outcome.error_message is not None
    assert "Action ID" in outcome.error_message


def test_ui_client_end_to_end_against_live_fastapi_rbac_and_reviews() -> None:
    """Wire src/ui/api_client.py directly to Member B's live FastAPI app via TestClient."""
    store, tokens = create_default_demo_sessions()
    app = create_app(
        session_store=store,
        repository=AuthorizedRepository(),
        review_service=ReviewService(),
    )
    test_client = TestClient(app)

    def _route_post(url: str, **kwargs):
        kwargs.pop("trust_env", None)
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        return test_client.post(path, **kwargs)

    def _route_get(url: str, **kwargs):
        kwargs.pop("trust_env", None)
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        return test_client.get(path, **kwargs)

    with (
        patch("httpx.post", side_effect=_route_post),
        patch("httpx.get", side_effect=_route_get),
    ):
        # 1. Staff queries approved procurement procedure -> gets DOC-001
        q_out = submit_query(
            "ما أحدث إجراء مشتريات معتمد؟",
            "ar",
            api_url="http://testserver",
            session_token=tokens["staff"],
        )
        assert q_out.mode == "live"
        assert any(c.document_id == "DOC-001" for c in q_out.citations)

        # 2. Staff tries direct source open on restricted DOC-005 -> existence-masked error!
        denied = open_authorized_document(
            "DOC-005",
            "ar",
            api_url="http://testserver",
            session_token=tokens["staff"],
        )
        assert denied.document is None
        assert denied.error_message is not None
        assert "FALCON-900" not in denied.error_message

        # 3. Manager opens DOC-005 -> allowed!
        allowed = open_authorized_document(
            "DOC-005",
            "ar",
            api_url="http://testserver",
            session_token=tokens["manager"],
        )
        assert allowed.document is not None
        assert allowed.document.id == "DOC-005"

        # 4. Staff tries to submit HITL review -> rejected (403)
        staff_review = submit_review_decision(
            action_id="ACT-STAFF-DENY",
            document_id="DOC-008",
            decision="reject",
            confirmed=False,
            override=None,
            reason="Unauthorized role test",
            language="en",
            api_url="http://testserver",
            session_token=tokens["staff"],
        )
        assert staff_review.record is None
        assert staff_review.error_message is not None

        # 5. Manager submits confirmed override -> recorded as simulated, source_modified=False!
        mgr_review = submit_review_decision(
            action_id="ACT-MGR-OVERRIDE",
            document_id="DOC-008",
            decision="override",
            confirmed=True,
            override=_sample_override(),
            reason="Approved Q2 placement",
            language="en",
            api_url="http://testserver",
            session_token=tokens["manager"],
        )
        assert mgr_review.error_message is None
        assert mgr_review.record is not None
        assert mgr_review.record.simulated is True
        assert mgr_review.record.source_modified is False
        assert mgr_review.record.actor == "manager.demo"

        # 6. Manager fetches GET /reviews/audit -> sees recorded decision!
        audit_list = fetch_audit_log(
            "en",
            api_url="http://testserver",
            session_token=tokens["manager"],
        )
        assert audit_list.error_message is None
        assert any(r.action_id == "ACT-MGR-OVERRIDE" for r in audit_list.records)


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_complete_bilingual_demo_ui_renders_views_and_preserves_env_contract(lang: str) -> None:
    with patch("httpx.get", side_effect=_ready_ok):
        app = AppTest.from_file(APP_PATH).run(timeout=15)
        # Default Search view must preserve single readiness st.button for test_environment.py.
        assert len(app.button) == 1

        app.radio[0].set_value(lang).run(timeout=15)
        assert not app.exception
        rendered_search = "\n".join(str(el.value) for el in app.markdown)
        assert ("direction: rtl" if lang == "ar" else "direction: ltr") in rendered_search

        # Switch to Filing Review (HITL) view and verify guide-backed suggestion renders.
        app.session_state["active_view"] = "filing"
        app.run(timeout=15)
        assert not app.exception
        rendered_filing = "\n".join(str(el.value) for el in app.markdown)
        assert "GUIDE-TRN-01" in rendered_filing

        # Switch to Audit Trail view cleanly.
        app.session_state["active_view"] = "audit"
        app.run(timeout=15)
        assert not app.exception


def test_xss_in_opened_source_document_and_low_ocr_warning() -> None:
    malicious = "<img src=x onerror=alert(1)>"
    assert "<img" not in escape_html(malicious)

    live_query = httpx.Response(
        200,
        json={
            "answer": "Scanned record found.",
            "citations": [
                {
                    "document_id": "DOC-016",
                    "source": "DIWAN",
                    "source_ref": "DIWAN-2026-SCAN-LOW-016",
                    "page": 1,
                    "status": "unknown",
                }
            ],
            "warnings": [],
            "filing_suggestion": None,
        },
    )
    doc_reply = httpx.Response(
        200,
        json={
            "id": "DOC-016",
            "title": f"Low OCR Doc {malicious}",
            "source": "DIWAN",
            "source_ref": "DIWAN-2026-SCAN-LOW-016",
            "language": "ar",
            "department": "Facilities",
            "status": "unknown",
            "version": 1,
            "family_id": "FAC-SCAN-2025",
            "date": "2025-12-11",
            "page": 1,
            "text": f"Noisy OCR text {malicious}",
            "ocr_quality": 0.46,
        },
    )

    def _get_router(url: str, **_kwargs) -> httpx.Response:
        if url.endswith("/ready"):
            return _ready_ok()
        return doc_reply

    with (
        patch("httpx.get", side_effect=_get_router),
        patch("httpx.post", return_value=live_query),
    ):
        app = AppTest.from_file(APP_PATH).run(timeout=15)
        app.chat_input[0].set_value("صيانة قاعات التدريب").run(timeout=15)
        inspect_submit = next(b for b in app.button if "فتح" in b.label)
        inspect_submit.click().run(timeout=15)

    assert not app.exception
    rendered = "\n".join(str(el.value) for el in app.markdown)
    assert "<img" not in rendered
    assert "&lt;img" in rendered
    assert "46%" in rendered
