from __future__ import annotations
import logging
import os
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QStackedWidget, QMessageBox, QLabel
from .base_panel import BaseViewerPanel
from .text_panel import TextPanel
from .media_panel import MediaPanel
from .document_panel import DocumentPanel
from .data_panel import DataPanel
from .pdf_panel import PdfPanel
from .image_panel import ImagePanel
from atbcmder.core.i18n import tr

_log = logging.getLogger(__name__)


class UniversalViewerDialog(QMainWindow):
    """Non-modal, multi-instance file viewer window.

    Replaces the old QDialog-based modal viewer.  Multiple instances can be
    open at the same time.  Pass ``parent`` so Qt keeps a proper object-tree
    reference; the window uses ``Qt.Window`` flags so it appears as an
    independent top-level window, not a child sheet.
    """

    def __init__(self, filepath: str, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.filepath = filepath
        self.setWindowTitle(tr("View - %s") % os.path.basename(filepath))
        self.resize(800, 600)

        # Central widget + layout
        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(central)
        layout.addWidget(self.stack)

        self._load_file()

        from atbcmder.core.i18n import on_language_changed
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def retranslate_ui(self, lang: str = None) -> None:
        """Re-apply translations."""
        self.setWindowTitle(tr("View - %s") % os.path.basename(self.filepath))
        current = self.stack.currentWidget()
        if hasattr(current, "retranslate_ui"):
            current.retranslate_ui()

    def _load_file(self):
        ext = Path(self.filepath).suffix.lower()
        panel = self._detect_panel(ext)
        self.stack.addWidget(panel)
        self.stack.setCurrentWidget(panel)

    def showEvent(self, event):
        super().showEvent(event)
        panel = self.stack.currentWidget()
        if isinstance(panel, BaseViewerPanel) and not panel.is_loaded:
            try:
                panel.load(self.filepath)
            except Exception:
                _log.exception(
                    "Panel %s failed to load %r — falling back to TextPanel",
                    type(panel).__name__,
                    self.filepath,
                )
                fallback = TextPanel(self)
                self.stack.addWidget(fallback)
                self.stack.setCurrentWidget(fallback)
                fallback.load(self.filepath)

    def _detect_panel(self, ext: str) -> BaseViewerPanel:
        if ext in ImagePanel.SUPPORTED_EXTENSIONS:
            return ImagePanel(self)
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                return PdfPanel(self)
            except ImportError:
                pass
        from .epub_panel import EpubPanel
        if ext in EpubPanel.SUPPORTED_EXTENSIONS:
            return EpubPanel(self)
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            return MediaPanel(self)
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            try:
                import docx  # noqa: F401
                return DocumentPanel(self)
            except ImportError:
                pass
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return DataPanel(self)
        return TextPanel(self)

    def closeEvent(self, event):
        if hasattr(self, '_unsubscribe_i18n'):
            self._unsubscribe_i18n()

        for i in range(self.stack.count()):
            widget = self.stack.widget(i)
            if isinstance(widget, BaseViewerPanel):
                widget.cleanup()
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            current = self.stack.currentWidget()
            if hasattr(current, 'toggle_fullscreen'):
                current.toggle_fullscreen()
            else:
                self.showNormal()
            event.accept()
        elif event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
        else:
            super().keyPressEvent(event)
