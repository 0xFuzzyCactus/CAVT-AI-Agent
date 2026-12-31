"""Read-only connector for approved DIWAN correspondence samples."""

from __future__ import annotations

from src.api.schemas import SourceName
from src.connectors.base import FixtureReadOnlyConnector


class DiwanReadOnlyConnector(FixtureReadOnlyConnector):
    """Read-only adapter exposing ``DIWAN`` records without mutation capabilities."""

    @property
    def source_name(self) -> SourceName:
        return "DIWAN"
