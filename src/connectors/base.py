"""Read-only source connector contracts and fixture-backed base adapter."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import ValidationError

from src.api.schemas import DocumentRecord, SourceName
from src.ingestion.loaders import DEFAULT_FIXTURES_DIR, resolve_safe_path


class ConnectorError(ValueError):
    """Raised when a read-only source connector encounters invalid data or unsafe paths."""


class ReadOnlyConnector(ABC):
    """Read-only boundary for an authoritative document source.

    Connectors never expose write, move, approve, or delete operations.
    """

    @property
    @abstractmethod
    def source_name(self) -> SourceName:
        """Canonical source identifier (``DIWAN`` or ``SHARED_FOLDERS``)."""

    @property
    def read_only(self) -> bool:
        """All CAVT connectors are strictly read-only."""
        return True

    @abstractmethod
    def list_records(self) -> tuple[DocumentRecord, ...]:
        """Return an immutable snapshot of validated records belonging to this source."""

    def get_record(self, document_id: str) -> DocumentRecord | None:
        """Look up a single record by stable ``id`` within this source."""
        for record in self.list_records():
            if record.id == document_id:
                return record
        return None


class FixtureReadOnlyConnector(ReadOnlyConnector):
    """Read-only adapter backed by an approved synthetic JSON fixture file.

    Validates every record with fail-closed ``DocumentRecord`` rules and
    filters strictly to ``source_name``.
    """

    def __init__(
        self,
        *,
        filename: str = "initial_samples.json",
        fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    ) -> None:
        self._path = resolve_safe_path(fixtures_dir, filename)

    def _load_source_records(self) -> tuple[DocumentRecord, ...]:
        if not self._path.is_file():
            raise ConnectorError(f"Source fixture file not found: {self._path.name}")

        try:
            raw_items = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConnectorError(f"Failed to read source fixture {self._path.name}") from exc

        if not isinstance(raw_items, list):
            raise ConnectorError(f"Source fixture {self._path.name} must contain a JSON list")

        records: list[DocumentRecord] = []
        seen_ids: set[str] = set()
        seen_refs: set[str] = set()

        for index, item in enumerate(raw_items):
            if not isinstance(item, dict):
                raise ConnectorError(f"Record at index {index} must be a JSON object")
            if item.get("source") != self.source_name:
                continue
            try:
                record = DocumentRecord.model_validate(item)
            except ValidationError as exc:
                raise ConnectorError(
                    f"Invalid {self.source_name} record at index {index}: {exc}"
                ) from exc

            if record.id in seen_ids:
                raise ConnectorError(f"Duplicate document id {record.id!r}")
            if record.source_ref in seen_refs:
                raise ConnectorError(f"Duplicate source_ref {record.source_ref!r}")

            seen_ids.add(record.id)
            seen_refs.add(record.source_ref)
            records.append(record)

        return tuple(records)

    def list_records(self) -> tuple[DocumentRecord, ...]:
        return self._load_source_records()
