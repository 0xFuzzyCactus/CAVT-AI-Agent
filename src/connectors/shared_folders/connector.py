"""Read-only connector for approved shared departmental folder samples."""

from __future__ import annotations

from src.api.schemas import SourceName
from src.connectors.base import FixtureReadOnlyConnector


class SharedFoldersReadOnlyConnector(FixtureReadOnlyConnector):
    """Read-only adapter exposing ``SHARED_FOLDERS`` records without mutation capabilities."""

    @property
    def source_name(self) -> SourceName:
        return "SHARED_FOLDERS"
