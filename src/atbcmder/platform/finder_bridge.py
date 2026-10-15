"""Interface definition for macOS Finder integration bridge."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication


class FinderBridge:
    """Base interface for platform-specific Finder operations."""

    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        """Return [(path, is_cut), ...] where is_cut is True if copied via Cut."""
        return []

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        """Write file URLs to system clipboard. Add cut marker if cut=True."""
        pass

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        """Get system icon for file, used for drag preview."""
        return None

    def register_services(
        self,
        app: QApplication | None = None,
        on_open_files: Callable[[list[str]], None] | None = None,
    ) -> None:
        """Register macOS Services menu handler."""
        pass
