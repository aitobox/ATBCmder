from __future__ import annotations
import os
from PySide6.QtWidgets import QVBoxLayout, QLabel
from PySide6.QtCore import QUrl
from .base_panel import BaseViewerPanel

class PdfPanel(BaseViewerPanel):
    """Viewer panel for PDF files using QtWebEngine."""

    SUPPORTED_EXTENSIONS = frozenset({".pdf"})
    REQUIRED_PACKAGES = ["PySide6-WebEngine"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        
        self.webview = None
        self._filepath = ""
        
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEngineSettings
            self.webview = QWebEngineView(self)
            self.webview.settings().setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
            self.webview.settings().setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)
            self.webview.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
            self.layout.addWidget(self.webview)
        except ImportError:
            self.webview = None
            lbl = QLabel("PySide6-WebEngine not found. Cannot render PDF visually.")
            self.layout.addWidget(lbl)

    def load(self, filepath: str) -> None:
        """Load the PDF file into the web engine."""
        self._filepath = filepath
        if self.webview:
            # We must use QUrl.fromLocalFile to correctly format file:// URLs
            self.webview.setUrl(QUrl.fromLocalFile(filepath))

    def cleanup(self) -> None:
        """Release webview resources."""
        if self.webview:
            self.webview.setUrl(QUrl("about:blank"))
        self._filepath = ""
