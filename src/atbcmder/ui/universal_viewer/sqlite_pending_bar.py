"""Unsaved-change controls of the SQLite viewer: pending bar, SQL preview, and close prompt."""
from __future__ import annotations

from enum import Enum
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space

from .highlighter_pygments import PygmentsHighlighter


class UnsavedChoice(Enum):
    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"


def ask_unsaved_changes(parent: QWidget, table: str, count: int) -> UnsavedChoice:
    """Ask what to do with *count* staged cells before leaving *table*."""
    buttons = QMessageBox.StandardButton
    reply = QMessageBox.question(
        parent,
        tr("Unsaved Changes"),
        safe_tr("Save %d changed cells in \"%s\"?", count, table),
        buttons.Save | buttons.Discard | buttons.Cancel,
        buttons.Save,
    )
    if reply == buttons.Save:
        return UnsavedChoice.SAVE
    return UnsavedChoice.DISCARD if reply == buttons.Discard else UnsavedChoice.CANCEL


def confirm_export_without_changes(parent: QWidget) -> bool:
    """Exports read the saved database, so warn that staged cells are left out."""
    buttons = QMessageBox.StandardButton
    return QMessageBox.question(
        parent,
        tr("Unsaved Changes"),
        tr("Unsaved changes are not part of the export. Export the saved data anyway?"),
        buttons.Yes | buttons.Cancel,
        buttons.Cancel,
    ) == buttons.Yes


class SqlPreviewDialog(QDialog):
    """Read-only view of the UPDATE statements for the staged edits."""

    def __init__(self, sql: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Preview SQL"))
        self.resize(620, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))
        note = QLabel(tr("Saving also checks that no other program changed these cells."), self)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.editor = QPlainTextEdit(sql, self)
        self.editor.setReadOnly(True)
        self.editor.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self._highlighter = PygmentsHighlighter(self.editor.document())
        self._highlighter.set_theme(ThemeManager.instance().is_dark())
        self._highlighter.set_language("sql")
        layout.addWidget(self.editor, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class PendingChangesBar(QFrame):
    """Shown while cells are staged."""

    preview_requested = Signal()
    undo_requested = Signal()
    discard_requested = Signal()
    save_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SqlitePendingChangesBar")
        self._count = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("md", "xs"))
        layout.setSpacing(space("sm"))
        self.label = QLabel(self)
        layout.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
        self.btn_preview = QPushButton(self)
        self.btn_undo = QPushButton(self)
        self.btn_discard = QPushButton(self)
        self.btn_save = QPushButton(self)
        for button, signal in (
            (self.btn_preview, self.preview_requested), (self.btn_undo, self.undo_requested),
            (self.btn_discard, self.discard_requested), (self.btn_save, self.save_requested),
        ):
            button.clicked.connect(signal)
            layout.addWidget(button)
        self.retranslate_ui()
        self.apply_theme()
        self.hide()

    def set_state(self, count: int, can_undo: bool) -> None:
        """Show the bar for *count* staged cells; it stays while an undone step can matter."""
        self._count = count
        self.btn_undo.setEnabled(can_undo)
        for button in (self.btn_preview, self.btn_discard, self.btn_save):
            button.setEnabled(count > 0)
        self.label.setText(safe_tr("Unsaved changes: %d", count))
        self.setVisible(count > 0 or can_undo)

    def apply_theme(self) -> None:
        tokens = ThemeManager.instance().tokens()
        self.setStyleSheet(
            f"QFrame#SqlitePendingChangesBar {{ background: {tokens.marked};"
            f" border-top: 1px solid {tokens.marked_border}; }}"
            f"QFrame#SqlitePendingChangesBar > QLabel {{ color: {tokens.marked_text}; background: transparent; }}")

    def retranslate_ui(self) -> None:
        self.label.setText(safe_tr("Unsaved changes: %d", self._count))
        self.btn_preview.setText(tr("Preview SQL"))
        self.btn_undo.setText(tr("Undo"))
        self.btn_discard.setText(tr("Discard All"))
        self.btn_save.setText(tr("Save Changes"))
