"""
Abstract base class for DSX search plugins.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator


class BaseDSXPlugin(ABC):
    """Abstract base for DSX (content search) plugins."""

    @abstractmethod
    def name(self) -> str:
        """Return the plugin display name."""
        ...

    @abstractmethod
    def description(self) -> str:
        """Return a description of what this plugin searches."""
        ...

    @abstractmethod
    def can_handle(self, filepath: str) -> bool:
        """Check if this plugin can parse *filepath* (e.g. by extension)."""
        ...

    @abstractmethod
    def extract_content(self, filepath: str) -> Iterator[str]:
        """Yield searchable text chunks from *filepath*."""
        ...

    def get_metadata(self, filepath: str) -> dict[str, str]:
        """Optional: return metadata fields for advanced search."""
        return {}