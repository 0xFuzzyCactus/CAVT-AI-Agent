import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.api.schemas import (
    AuthorizedDocument,
    DocumentRecord,
    ErrorResponse,
    QueryRequest,
    QueryResponse,
    ReviewAuditRecord,
    ReviewDecisionRequest,
    SourceDocumentResponse,
)

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"


def example(name: str) -> dict:
    return json.loads((CONTRACTS / f"{name}.json").read_text(encoding="utf-8"))


def test_query_example_has_no_caller_supplied_permissions() -> None:
    query = example("query")
    assert query.keys() == {"query", "language"}
    parsed = QueryRequest.model_validate(query)
    assert parsed.query and parsed.language in {"ar", "en"}


def test_citations_resolve_to_the_example_document() -> None:
    document = DocumentRecord.model_validate(example("document"))
    response = QueryResponse.model_validate(example("response"))
    assert document.access_roles
    assert response.citations
    for citation in response.citations:
        assert citation.document_id == document.id
        assert citation.source == document.source
        assert citation.source_ref == document.source_ref
        assert citation.page == document.page
        assert citation.status == document.status


def test_filing_response_example_validates() -> None:
    response = QueryResponse.model_validate(example("response_filing"))
    assert response.filing_suggestion is not None
    assert response.filing_suggestion.guide_ref == "GUIDE-TRN-01"
    assert response.filing_suggestion.tags


def test_review_decision_example_validates_and_stays_read_only() -> None:
    payload = example("review_decision")
    req = ReviewDecisionRequest.model_validate(payload["request"])
    audit = ReviewAuditRecord.model_validate(payload["audit_record"])
    assert req.confirmed is True
    assert audit.simulated is True
    assert audit.source_modified is False
    assert audit.action_id == req.action_id
    assert audit.document_id == req.document_id


def test_error_example_validates() -> None:
    error = ErrorResponse.model_validate(example("error"))
    assert error.error_code == "access_denied"
    assert error.message


def test_query_request_rejects_client_supplied_roles() -> None:
    with pytest.raises(ValidationError):
        QueryRequest.model_validate({"query": "test", "language": "en", "role": "admin"})
    with pytest.raises(ValidationError):
        QueryRequest.model_validate(
            {"query": "test", "language": "ar", "access_roles": ["manager"]}
        )


def test_document_record_is_fail_closed_and_strict() -> None:
    base = example("document")

    empty_roles = {**base, "access_roles": []}
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(empty_roles)

    unknown_role = {**base, "access_roles": ["superadmin"]}
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(unknown_role)

    bad_date = {**base, "date": "10-05-2026"}
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(bad_date)

    bad_status = {**base, "status": "final"}
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(bad_status)

    bad_ocr = {**base, "ocr_quality": 1.5}
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(bad_ocr)


def test_authorized_and_source_responses_strip_access_roles() -> None:
    record = DocumentRecord.model_validate(example("document"))
    projected = AuthorizedDocument.from_record(record)
    source_view = SourceDocumentResponse.from_record(record)
    assert "access_roles" not in projected.model_dump()
    assert "access_roles" not in source_view.model_dump()


def test_review_decision_enforces_confirmation_and_rejects_client_actor() -> None:
    with pytest.raises(ValidationError):
        ReviewDecisionRequest.model_validate(
            {
                "action_id": "ACT-1",
                "document_id": "DOC-002",
                "decision": "approve",
                "confirmed": False,
            }
        )

    with pytest.raises(ValidationError):
        ReviewDecisionRequest.model_validate(
            {
                "action_id": "ACT-1",
                "document_id": "DOC-002",
                "decision": "override",
                "confirmed": True,
            }
        )

    with pytest.raises(ValidationError):
        ReviewDecisionRequest.model_validate(
            {
                "action_id": "ACT-1",
                "document_id": "DOC-002",
                "decision": "reject",
                "confirmed": False,
                "actor": "spoofed",
            }
        )

    valid_reject = ReviewDecisionRequest.model_validate(
        {
            "action_id": "ACT-1",
            "document_id": "DOC-002",
            "decision": "reject",
            "confirmed": False,
            "reason": "Incorrect category",
        }
    )
    assert valid_reject.decision == "reject"
