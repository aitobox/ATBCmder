"""CodePane — a read-only code view with its search bar and syntax highlighting."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QVBoxLayout, QWidget

from .code_viewer import CodeViewerWidget
from .document_search import DocumentSearch
from .highlighter_pygments import PygmentsHighlighter
from .search_bar import ViewerSearchBar
from .viewer_palette import ViewerPalette

#: Longer texts are shown without colours, which would take longer than reading them.
MAX_HIGHLIGHT_CHARS = 2_000_000


class CodePane(QWidget):
    """Shows generated or extracted text; ``set_text`` replaces it."""

    def __init__(self, parent: Optional[QWidget] = None, *, viewer: Optional[CodeViewerWidget] = None) -> None:
        super().__init__(parent)
        self.viewer = viewer if viewer is not None else CodeViewerWidget(self)
        self.viewer.setReadOnly(True)
        self.search_bar = ViewerSearchBar(self)
        self.search_bar.hide()
        self._search = DocumentSearch(self.search_bar, lambda: self.viewer)
        self._highlighter: Optional[PygmentsHighlighter] = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.viewer, 1)
        layout.addWidget(self.search_bar)
        self.setFocusProxy(self.viewer)

    def set_text(self, text: str, language: str = "") -> None:
        """Show *text*; *language* is a file extension such as ``.json``, or empty for none."""
        self._search.clear()
        if language and len(text) <= MAX_HIGHLIGHT_CHARS:
            if self._highlighter is None:
                self._highlighter = PygmentsHighlighter(self.viewer.document())
            self._highlighter.set_language(language)
        elif self._highlighter is not None:
            self._highlighter.set_language("")
        self.viewer.setPlainText(text)

    def text(self) -> str:
        return self.viewer.toPlainText()

    def apply_palette(self, pal: ViewerPalette) -> None:
        self.viewer.setStyleSheet(f"QPlainTextEdit {{ background: {pal.canvas_bg}; color: {pal.body_fg}; border: none; }}")
        if self._highlighter is not None:
            self._highlighter.set_theme(pal.dark)

    def cleanup(self) -> None:
        self._search.cleanup()

    def retranslate_ui(self) -> None:
        self.search_bar.retranslate_ui()
