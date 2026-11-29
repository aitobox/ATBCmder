"""
Syntax Highlighter for the editor and viewer (mimics SynEdit highlighters).
Implements QSyntaxHighlighter with rules for Python, JSON, XML, YAML, and Pascal.
"""
from __future__ import annotations

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QSyntaxHighlighter, QTextCharFormat, QColor, QFont

# Token colours per appearance: (keyword, class, comment, string, number).
# Light follows the IntelliJ light scheme; dark keeps the same hues at readable lightness.
LIGHT_COLORS = {
    "keyword": "#0033B3",
    "class": "#008080",
    "comment": "#808080",
    "string": "#067D17",
    "number": "#1750EB",
}
DARK_COLORS = {
    "keyword": "#CF8E6D",
    "class": "#56C1D6",
    "comment": "#8C8C8C",
    "string": "#6AAB73",
    "number": "#2AACB8",
}


def highlight_colors(dark: bool) -> dict[str, str]:
    """Return the token colour set for the light or dark appearance."""
    return DARK_COLORS if dark else LIGHT_COLORS


class CodeHighlighter(QSyntaxHighlighter):
    """
    A lightweight, multi-language syntax highlighter using QRegularExpression.
    Its colours follow the light/dark appearance and update live.
    """
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.highlighting_rules = []

        # Color formats (colours are set by _apply_colors)
        keyword_format = QTextCharFormat()
        keyword_format.setFontWeight(QFont.Weight.Bold)

        class_format = QTextCharFormat()
        class_format.setFontWeight(QFont.Weight.Bold)

        comment_format = QTextCharFormat()
        comment_format.setFontItalic(True)

        string_format = QTextCharFormat()
        number_format = QTextCharFormat()
        self._formats = {
            "keyword": keyword_format,
            "class": class_format,
            "comment": comment_format,
            "string": string_format,
            "number": number_format,
        }

        # Keywords (Python, Pascal, C++, JavaScript basics)
        keywords = [
            r"\bclass\b", r"\bdef\b", r"\bif\b", r"\belse\b", r"\belif\b",
            r"\bfor\b", r"\bwhile\b", r"\breturn\b", r"\bimport\b", r"\bfrom\b",
            r"\btry\b", r"\bexcept\b", r"\bfinally\b", r"\bwith\b", r"\bas\b",
            r"\band\b", r"\bor\b", r"\bnot\b", r"\bis\b", r"\bin\b",
            # Pascal keywords
            r"\bbegin\b", r"\bend\b", r"\bprogram\b", r"\bprocedure\b",
            r"\bfunction\b", r"\bvar\b", r"\btype\b", r"\bconst\b", r"\binitialization\b",
            r"\buses\b", r"\binterface\b", r"\bimplementation\b", r"\bunit\b"
        ]

        for word in keywords:
            rule = (QRegularExpression(word), keyword_format)
            self.highlighting_rules.append(rule)

        # Classes and Titles
        self.highlighting_rules.append((QRegularExpression(r"\b[A-Za-z_][A-Za-z0-9_]*Type\b"), class_format))
        self.highlighting_rules.append((QRegularExpression(r"\b[A-Z][A-Za-z0-9_]*\b"), class_format))

        # Numbers
        self.highlighting_rules.append((QRegularExpression(r"\b[0-9]+(?:\.[0-9]+)?\b"), number_format))

        # Single line comments (# or //)
        self.highlighting_rules.append((QRegularExpression(r"#[^\n]*"), comment_format))
        self.highlighting_rules.append((QRegularExpression(r"//[^\n]*"), comment_format))

        # Multi-line/Block comments like /* ... */
        self.comment_start_expression = QRegularExpression(r"/\*")
        self.comment_end_expression = QRegularExpression(r"\*/")
        self.comment_format = comment_format

        # Strings
        self.highlighting_rules.append((QRegularExpression(r'"[^"\\]*(?:\\.[^"\\]*)*"'), string_format))
        self.highlighting_rules.append((QRegularExpression(r"'[^'\\]*(?:\\.[^'\\]*)*'"), string_format))

        from .theme_binding import bind_theme
        bind_theme(self, self._apply_colors)

    def _apply_colors(self) -> None:
        """Colour the token formats for the current appearance and re-highlight."""
        from ..core.theme_manager import ThemeManager

        colors = highlight_colors(ThemeManager.instance().is_dark())
        for role, fmt in self._formats.items():
            fmt.setForeground(QColor(colors[role]))
        if self.document() is not None:
            self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        # Apply standard highlighting rules
        for pattern, format in self.highlighting_rules:
            match_iterator = pattern.globalMatch(text)
            while match_iterator.hasNext():
                match = match_iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), format)

        # Multi-line comment block highlighting
        self.setCurrentBlockState(0)
        start_index = 0
        if self.previousBlockState() != 1:
            match = self.comment_start_expression.match(text)
            start_index = match.capturedStart()
        
        while start_index >= 0:
            match = self.comment_end_expression.match(text, start_index)
            end_index = match.capturedStart()
            comment_length = 0
            if end_index == -1:
                self.setCurrentBlockState(1)
                comment_length = len(text) - start_index
            else:
                comment_length = end_index - start_index + match.capturedLength()
                
            self.setFormat(start_index, comment_length, self.comment_format)
            start_index = self.comment_start_expression.match(text, start_index + comment_length).capturedStart()
