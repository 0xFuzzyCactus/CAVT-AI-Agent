import json
from pathlib import Path

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"


def example(name: str) -> dict:
    return json.loads((CONTRACTS / f"{name}.json").read_text(encoding="utf-8"))


def test_query_example_has_no_caller_supplied_permissions() -> None:
    query = example("query")
    assert query.keys() == {"query", "language"}
    assert query["query"].strip() and query["language"] in {"ar", "en"}


def test_citations_resolve_to_the_example_document() -> None:
    document, response = example("document"), example("response")
    assert document["access_roles"]
    assert response.keys() == {"answer", "citations", "warnings", "filing_suggestion"}
    assert response["citations"]
    for citation in response["citations"]:
        assert citation["document_id"] == document["id"]
        for field in ("source", "source_ref", "page", "status"):
            assert citation[field] == document[field]
