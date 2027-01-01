"""What the F3 Office viewer and the F4 Office editor share around the embedded engine."""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.office_bridge import OfficeEmbedProtocol
from atbcmder.core.theme_metrics import insets, space

from .pdf_password_dialog import PdfPasswordDialog

_PAGE_RE = re.compile(r"Page (\d+) / (\d+)")
#: Fields with a standard, already localized context menu of their own.
_TEXT_FIELDS = (QLineEdit, QTextEdit, QPlainTextEdit)


def localized_place(place: str) -> str:
    """The engine's page text in the user's language; sheet names and slide numbers as they are."""
    match = _PAGE_RE.fullmatch(place)
    return safe_tr("Page %d / %d", int(match[1]), int(match[2])) if match else place


class PasswordPrompt:
    """``password_provider`` of one ``load_file()`` call; remembers whether it was asked."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self.asked = False

    def __call__(self, name: str) -> str | None:
        dialog = PdfPasswordDialog(name, self._parent)
        dialog.remember_chk.hide()  # Office passwords are never kept
        if self.asked:
            dialog.show_error()
        self.asked = True
        try:
            return dialog.get_password() if dialog.exec() == QDialog.DialogCode.Accepted else None
        finally:
            dialog.deleteLater()


class DocumentPlaceholder(QWidget):
    """Explains why no document is shown, with a button to try again or to unlock it."""

    retry_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.locked = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("lg"))
        self.message_label = QLabel(self)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.retry_button = QPushButton(self)
        self.retry_button.clicked.connect(self.retry_requested)
        layout.addStretch(1)
        layout.addWidget(self.message_label)
        layout.addWidget(self.retry_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)
        self.retranslate_ui()

    def explain(self, message: str, *, locked: bool = False, can_retry: bool = True) -> None:
        self.locked = locked
        self.message_label.setText(message)
        self.retry_button.setVisible(can_retry)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.retry_button.setText(tr("Unlock…") if self.locked else tr("Retry"))


def focused_text_field(embed: QWidget) -> QLineEdit | QTextEdit | QPlainTextEdit | None:
    """The formula bar or in-cell field being typed into, which clipboard commands act on."""
    focus = QApplication.focusWidget()
    if isinstance(focus, _TEXT_FIELDS) and embed.isAncestorOf(focus):
        return focus
    return None


def copy_from(embed: OfficeEmbedProtocol) -> None:
    """Copy the selected text of a focused field, otherwise the selection of the document."""
    field = focused_text_field(cast(QWidget, embed))
    if field is not None:
        field.copy()
    else:
        embed.copy_selection()


class HostContextMenu(QObject):
    """Shows the host's context menu in place of the engine's own ones.

    The engine's menus are untranslated in an embedded build and lead to dialogs that
    the build leaves out.
    """

    def __init__(self, embed: QWidget, fill: Callable[[QMenu], None]) -> None:
        super().__init__(embed)
        self._embed = embed
        self._fill = fill
        for child in embed.findChildren(QWidget):
            self._hand_over(child)
        embed.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        embed.customContextMenuRequested.connect(self._show)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.focusChanged.connect(self._on_focus_changed)  # editors created later

    @staticmethod
    def _hand_over(widget: QWidget) -> None:
        if not isinstance(widget, (*_TEXT_FIELDS, QComboBox, QAbstractSpinBox)):
            widget.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)  # the parent gets the event

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        # Focus also moves while the document view is being destroyed.
        if new is not None and isValid(self._embed) and isValid(new) and self._embed.isAncestorOf(new):
            self._hand_over(new)

    def _show(self, pos: QPoint) -> None:
        menu = QMenu(self._embed)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._fill(menu)
        menu.popup(self._embed.mapToGlobal(pos))
