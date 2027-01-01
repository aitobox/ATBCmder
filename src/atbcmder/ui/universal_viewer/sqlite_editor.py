"""SQL editor of the query console: a code editor with schema-aware completion."""
from __future__ import annotations

import re
from typing import Mapping, Optional, Sequence

from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QCompleter, QWidget

from atbcmder.core.theme_metrics import space

from .code_viewer import CodeViewerWidget
from .sqlite_format import KEYWORDS
from .sqlite_readonly import quote_sqlite_identifier

#: Typed characters before the completion popup opens on its own.
_COMPLETE_AFTER = 2
_FUNCTIONS = (
    "abs", "avg", "changes", "char", "coalesce", "count", "date", "datetime", "dense_rank",
    "first_value", "format", "group_concat", "hex", "ifnull", "iif", "instr", "json", "json_array",
    "json_each", "json_extract", "json_object", "json_tree", "json_type", "json_valid", "julianday",
    "lag", "last_value", "lead", "length", "lower", "ltrim", "max", "min", "ntile", "nullif",
    "printf", "quote", "random", "rank", "replace", "round", "row_number", "rtrim", "strftime",
    "substr", "sum", "time", "total", "trim", "typeof", "unicode", "unixepoch", "upper", "zeroblob",
)
_BARE_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _completion_text(identifier: str) -> str:
    """*identifier* as it must be typed, quoted when it is not a plain word."""
    if _BARE_IDENTIFIER_RE.match(identifier) and identifier.upper() not in KEYWORDS:
        return identifier
    return quote_sqlite_identifier(identifier)


class SqlEditor(CodeViewerWidget):
    """Completes table, view and column names, functions, and keywords while typing.

    Keys are handled in ``keyPressEvent`` because ``QCompleter`` calls the widget directly
    while its popup is open, which bypasses event filters.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._completion_words = QStringListModel(self)
        self.completer = QCompleter(self._completion_words, self)
        self.completer.setWidget(self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer.activated[str].connect(self.insert_completion)
        self.set_schema({})

    def set_schema(self, schema: Mapping[str, Sequence[str]]) -> None:
        """Offer the tables/views in *schema* and their columns as completions."""
        names = dict.fromkeys(_completion_text(name) for name in schema)
        for columns in schema.values():
            names.update(dict.fromkeys(_completion_text(c) for c in columns))
        names.update(dict.fromkeys(_FUNCTIONS))
        names.update(dict.fromkeys(sorted(KEYWORDS)))
        self._completion_words.setStringList(sorted(names, key=lambda w: w.strip('"').casefold()))

    def completion_words(self) -> list[str]:
        return self._completion_words.stringList()

    def _word_cursor(self) -> QTextCursor:
        """Selection of the identifier fragment left of the caret, with an opening quote."""
        cursor = self.textCursor()
        before = cursor.block().text()[:cursor.positionInBlock()]
        match = re.search(r'"?\w*\Z', before)
        length = len(match.group()) if match else 0
        cursor.movePosition(
            QTextCursor.MoveOperation.PreviousCharacter, QTextCursor.MoveMode.KeepAnchor, length)
        return cursor

    def show_completions(self, *, forced: bool = False) -> bool:
        """Open the completion popup for the word at the caret; False when nothing fits."""
        popup = self.completer.popup()
        prefix = self._word_cursor().selectedText()
        if not forced and len(prefix) < _COMPLETE_AFTER:
            popup.hide()
            return False
        self.completer.setCompletionPrefix(prefix)
        only = self.completer.completionCount() == 1 and self.completer.currentCompletion() == prefix
        if not self.completer.completionCount() or only:
            popup.hide()
            return False
        popup.setCurrentIndex(self.completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.translate(self.viewport().pos())
        rect.setWidth(popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + space("lg"))
        self.completer.complete(rect)
        return True

    def insert_completion(self, text: str) -> None:
        cursor = self._word_cursor()
        cursor.insertText(text)
        self.setTextCursor(cursor)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        popup = self.completer.popup()
        popup_open = popup.isVisible()
        key = event.key()
        if popup_open and key in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Escape,
        ):
            event.ignore()  # the popup handles these
            return
        command = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        if command and key == Qt.Key.Key_Space:
            self.show_completions(forced=True)
            event.accept()
            return
        super().keyPressEvent(event)
        typed = event.text()
        if not command and (
            typed.isidentifier() or typed.isdecimal() or (popup_open and key == Qt.Key.Key_Backspace)
        ):
            self.show_completions()
        elif popup_open and typed:
            popup.hide()
