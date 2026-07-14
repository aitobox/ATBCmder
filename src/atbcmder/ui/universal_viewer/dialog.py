from __future__ import annotations
import os
from pathlib import Path
from PySide6.QtWidgets import QDialog, QVBoxLayout, QStackedWidget, QMessageBox, QLabel
from .base_panel import BaseViewerPanel
from .text_panel import TextPanel
from .media_panel import MediaPanel
from .document_panel import DocumentPanel
from .data_panel import DataPanel
from .pdf_panel import PdfPanel
from atbcmder.core.i18n import tr

class UniversalViewerDialog(QDialog):
    def __init__(self, filepath: str, parent=None):
        super().__init__(parent)
        self.filepath = filepath
        self.setWindowTitle(tr("View - %s") % os.path.basename(filepath))
        self.resize(800, 600)

        self.layout = QVBoxLayout(self)
        
        self.stack = QStackedWidget(self)
        self.layout.addWidget(self.stack)

        self._load_file()
        
        from atbcmder.core.i18n import on_language_changed
        on_language_changed.connect(self.retranslate_ui)

    def retranslate_ui(self) -> None:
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
        try:
            panel.load(self.filepath)
        except Exception as e:
            fallback = TextPanel(self)
            self.stack.addWidget(fallback)
            self.stack.setCurrentWidget(fallback)
            fallback.load(self.filepath)

    def _detect_panel(self, ext: str) -> BaseViewerPanel:
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView
                return PdfPanel(self)
            except ImportError:
                pass
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            return MediaPanel(self)
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            try:
                import docx
                return DocumentPanel(self)
            except ImportError:
                pass
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return DataPanel(self)
        return TextPanel(self)

    def closeEvent(self, event):
        from atbcmder.core.i18n import on_language_changed
        try:
            on_language_changed.disconnect(self.retranslate_ui)
        except (RuntimeError, TypeError):
            pass
            
        for i in range(self.stack.count()):
            widget = self.stack.widget(i)
            if isinstance(widget, BaseViewerPanel):
                widget.cleanup()
        super().closeEvent(event)
        
    def keyPressEvent(self, event):
        from PySide6.QtCore import Qt
        if event.key() == Qt.Key.Key_Escape and self.isFullScreen():
            current = self.stack.currentWidget()
            if hasattr(current, 'toggle_fullscreen'):
                current.toggle_fullscreen()
            else:
                self.showNormal()
            event.accept()
        else:
            super().keyPressEvent(event)
