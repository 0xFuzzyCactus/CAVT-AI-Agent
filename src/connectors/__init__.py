"""B owns read-only source adapters."""

from src.connectors.base import ConnectorError, FixtureReadOnlyConnector, ReadOnlyConnector
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector

__all__ = [
    "ConnectorError",
    "DiwanReadOnlyConnector",
    "FixtureReadOnlyConnector",
    "ReadOnlyConnector",
    "SharedFoldersReadOnlyConnector",
]
