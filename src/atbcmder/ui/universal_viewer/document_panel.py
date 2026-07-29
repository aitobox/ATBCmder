from __future__ import annotations
from PySide6.QtWidgets import QVBoxLayout, QTextBrowser
from .base_panel import BaseViewerPanel

class DocumentPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".docx"})
    REQUIRED_PACKAGES = ["python-docx"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.browser = QTextBrowser(self)
        self.layout.addWidget(self.browser)

    def load(self, filepath: str) -> None:
        self._is_loaded = True
        import docx
        doc = docx.Document(filepath)
        html = "<html><body>"
        for p in doc.paragraphs:
            html += f"<p>{p.text}</p>"
        html += "</body></html>"
        self.browser.setHtml(html)
