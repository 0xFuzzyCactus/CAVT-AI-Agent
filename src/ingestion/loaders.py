"""Safe fixture and document loaders with path-traversal protection and fail-closed validation."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from src.ingestion.schemas import DocumentRecord, ExpectedQueryCase

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURES_DIR = REPO_ROOT / "data" / "fixtures"


class FixtureValidationError(ValueError):
    """Raised when a fixture file violates security boundaries or schema contracts."""


def resolve_safe_path(base_dir: Path, relative_or_target: str | Path) -> Path:
    """Resolve a path and guarantee it remains strictly inside ``base_dir``.

    Prevents path-traversal attacks (e.g. ``../../etc/passwd``) before any file read.
    """
    allowed_root = base_dir.resolve()
    candidate = Path(relative_or_target)
    resolved = (
        candidate.resolve() if candidate.is_absolute() else (allowed_root / candidate).resolve()
    )
    if not resolved.is_relative_to(allowed_root):
        raise FixtureValidationError(
            f"Path traversal blocked: {relative_or_target!r} escapes {allowed_root}"
        )
    return resolved


def load_document_fixtures(
    filename: str = "initial_samples.json",
    *,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> list[DocumentRecord]:
    """Load and validate synthetic document records from an approved fixtures file."""
    path = resolve_safe_path(fixtures_dir, filename)
    if not path.is_file():
        raise FixtureValidationError(f"Fixture file not found: {path}")

    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FixtureValidationError(f"Failed to read JSON fixture {path.name}: {exc}") from exc

    if not isinstance(raw_data, list) or not raw_data:
        raise FixtureValidationError(f"Fixture {path.name} must contain a non-empty JSON list")

    records: list[DocumentRecord] = []
    seen_ids: set[str] = set()
    seen_refs: set[str] = set()

    for index, item in enumerate(raw_data):
        try:
            record = DocumentRecord.model_validate(item)
        except ValidationError as exc:
            raise FixtureValidationError(
                f"Invalid document record at index {index} in {path.name}: {exc}"
            ) from exc

        if record.id in seen_ids:
            raise FixtureValidationError(f"Duplicate document id {record.id!r} in {path.name}")
        if record.source_ref in seen_refs:
            raise FixtureValidationError(
                f"Duplicate source_ref {record.source_ref!r} in {path.name}"
            )

        seen_ids.add(record.id)
        seen_refs.add(record.source_ref)
        records.append(record)

    return records


def load_expected_qa(
    filename: str = "expected_qa.json",
    *,
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
) -> list[ExpectedQueryCase]:
    """Load and validate ground-truth QA evaluation cases."""
    path = resolve_safe_path(fixtures_dir, filename)
    if not path.is_file():
        raise FixtureValidationError(f"Expected QA file not found: {path}")

    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FixtureValidationError(f"Failed to read QA fixture {path.name}: {exc}") from exc

    if not isinstance(raw_data, list) or not raw_data:
        raise FixtureValidationError(f"QA fixture {path.name} must contain a non-empty JSON list")

    cases: list[ExpectedQueryCase] = []
    seen_case_ids: set[str] = set()
    for index, item in enumerate(raw_data):
        try:
            case = ExpectedQueryCase.model_validate(item)
        except ValidationError as exc:
            raise FixtureValidationError(
                f"Invalid QA case at index {index} in {path.name}: {exc}"
            ) from exc
        if case.case_id in seen_case_ids:
            raise FixtureValidationError(f"Duplicate case_id {case.case_id!r} in {path.name}")
        seen_case_ids.add(case.case_id)
        cases.append(case)

    return cases
