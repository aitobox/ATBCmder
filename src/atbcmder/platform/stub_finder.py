"""Fallback/Stub implementation of FinderBridge protocol."""

import os
from typing import Callable
from PySide6.QtCore import QUrl, QMimeData
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from atbcmder.platform.finder_bridge import FinderBridge


class StubFinder(FinderBridge):
    """Stub implementation of FinderBridge when native macOS Finder integration is unavailable."""

    def read_clipboard_files(self) -> list[tuple[str, bool]]:
        cb = QApplication.clipboard()
        if cb is None:
            return []
        mime = cb.mimeData()
        if not mime or not mime.hasUrls():
            return []

        results = []
        for url in mime.urls():
            if url.isLocalFile():
                results.append((url.toLocalFile(), False))
        return results

    def write_clipboard_files(self, paths: list[str], cut: bool = False) -> None:
        cb = QApplication.clipboard()
        if cb is None:
            return
        mime = QMimeData()
        urls = [QUrl.fromLocalFile(p) for p in paths if os.path.exists(p)]
        mime.setUrls(urls)
        cb.setMimeData(mime)

    def get_file_icon_pixmap(self, path: str, size: int = 32) -> QPixmap | None:
        return None

    def register_services(
        self,
        app: QApplication | None = None,
        on_open_files: Callable[[list[str]], None] | None = None,
    ) -> None:
        pass
