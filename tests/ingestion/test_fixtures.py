"""Validation and security tests for Task 02 initial document fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.ingestion.loaders import (
    DEFAULT_FIXTURES_DIR,
    FixtureValidationError,
    load_document_fixtures,
    load_expected_qa,
    resolve_safe_path,
)
from src.ingestion.schemas import DocumentRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_DOC = REPO_ROOT / "contracts" / "document.json"


def test_initial_fixtures_match_contract_fields() -> None:
    contract_fields = set(json.loads(CONTRACT_DOC.read_text(encoding="utf-8")).keys())
    records = load_document_fixtures()
    assert len(records) >= 8
    for record in records:
        assert set(record.model_dump().keys()) == contract_fields


def test_initial_fixtures_cover_task_02_acceptance_criteria() -> None:
    records = load_document_fixtures()
    sources = {r.source for r in records}
    languages = {r.language for r in records}
    statuses = {r.status for r in records}

    assert sources == {"DIWAN", "SHARED_FOLDERS"}
    assert languages == {"ar", "en"}
    assert {"approved", "draft", "superseded", "unknown"}.issubset(statuses)

    # Verify PROC-001 version lineage: superseded v2 < approved v3 < competing draft v4
    proc_family = [r for r in records if r.family_id == "PROC-001"]
    approved_versions = [r.version for r in proc_family if r.status == "approved"]
    draft_versions = [r.version for r in proc_family if r.status == "draft"]
    superseded_versions = [r.version for r in proc_family if r.status == "superseded"]

    assert approved_versions and draft_versions and superseded_versions
    assert max(draft_versions) > max(approved_versions) > min(superseded_versions)

    # Verify restricted records exist that exclude standard staff
    restricted_from_staff = [r for r in records if "staff" not in r.access_roles]
    assert len(restricted_from_staff) >= 2
    assert any("manager" in r.access_roles for r in restricted_from_staff)
    assert any(r.access_roles == ["admin"] for r in restricted_from_staff)


def test_expected_qa_references_valid_fixture_ids() -> None:
    records = {r.id: r for r in load_document_fixtures("mvp_corpus.json")}
    qa_cases = load_expected_qa()
    assert len(qa_cases) >= 4

    for case in qa_cases:
        for doc_id in case.expected_document_ids:
            assert doc_id in records
            assert case.role in records[doc_id].access_roles
        for doc_id in case.forbidden_document_ids:
            assert doc_id in records
            assert case.role not in records[doc_id].access_roles


@pytest.mark.parametrize("bad_roles", [[], ["public"], ["staff", "superuser"]])
def test_fail_closed_rejects_missing_or_invalid_access_roles(bad_roles: list[str]) -> None:
    payload = json.loads(CONTRACT_DOC.read_text(encoding="utf-8"))
    payload["access_roles"] = bad_roles
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(payload)


def test_fail_closed_rejects_omitted_access_roles_key() -> None:
    payload = json.loads(CONTRACT_DOC.read_text(encoding="utf-8"))
    payload.pop("access_roles")
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(payload)


def test_bidi_override_characters_are_sanitized() -> None:
    payload = json.loads(CONTRACT_DOC.read_text(encoding="utf-8"))
    payload["text"] = "نص طبيعي \u202eمخفي\u200b للاختبار"
    record = DocumentRecord.model_validate(payload)
    assert "\u202e" not in record.text
    assert "\u200b" not in record.text


def test_invalid_iso_date_is_rejected() -> None:
    payload = json.loads(CONTRACT_DOC.read_text(encoding="utf-8"))
    payload["date"] = "10-05-2026"
    with pytest.raises(ValidationError):
        DocumentRecord.model_validate(payload)


def test_path_traversal_is_blocked() -> None:
    with pytest.raises(FixtureValidationError, match="Path traversal blocked"):
        resolve_safe_path(DEFAULT_FIXTURES_DIR, "../../etc/passwd")
