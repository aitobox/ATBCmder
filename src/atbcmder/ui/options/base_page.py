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

    def apply_visual_metrics(self) -> None:
        apply_page_metrics(self)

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


def apply_page_metrics(page: QWidget) -> None:
    """Constrain prose forms while leaving data editors free to fill the viewport."""
    from PySide6.QtWidgets import QFormLayout, QTableView, QTreeView
    from ..typography import configure_form
    data_page = bool(page.findChildren(QTableView) or page.findChildren(QTreeView))
    page.setMaximumWidth(16777215 if data_page else 720)
    for form in page.findChildren(QFormLayout):
        configure_form(form)
