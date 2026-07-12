"""Base class for all options pages — provides load/save helpers."""
from __future__ import annotations

from typing import Any
from PySide6.QtWidgets import QWidget

from atbcmder.core.config import Config


class BaseOptionsPage(QWidget):
    """Base options page with dirty tracking and config load/save."""

    page_title: str = "Unknown"
    page_category: str = "General"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dirty: bool = False
        self._cfg = Config()

    def load_settings(self) -> None:
        """Load values from config into the page widgets. Override in subclass."""
        pass

    def save_settings(self) -> None:
        """Save values from page widgets into config. Override in subclass."""
        pass

    def is_dirty(self) -> bool:
        """Return True if the page has unsaved changes."""
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True

    def mark_clean(self) -> None:
        self._dirty = False

    def reset_defaults(self) -> None:
        """Reset page to default values. Override in subclass."""
        pass
