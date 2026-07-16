"""Keyboard-driven completion popup for semantic command templates."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from ..core.semantic_templates import CompletionCandidate


class SemanticCompletionPopup(QFrame):
    def __init__(self, command_edit: QLineEdit) -> None:
        super().__init__(command_edit.window(), Qt.WindowType.ToolTip)
        self._command_edit = command_edit
        self._candidates: list[CompletionCandidate] = []
        self.setObjectName("semanticCompletionPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        self._list = QListWidget(self)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self._list)
        self.setStyleSheet(
            "#semanticCompletionPopup { background: palette(base); border: 1px solid palette(mid); }"
            "QListWidget { border: 0; outline: 0; }"
            "QListWidget::item { padding: 5px 8px; }"
        )

    @property
    def candidates(self) -> tuple[CompletionCandidate, ...]:
        return tuple(self._candidates)

    def set_candidates(self, candidates: list[CompletionCandidate]) -> None:
        self._candidates = list(candidates)
        self._list.clear()
        for candidate in self._candidates:
            item = QListWidgetItem(f"{candidate.completion}\n{candidate.summary}", self._list)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if not self._candidates:
            self.hide()
            return
        self._list.setCurrentRow(0)
        self._reposition()
        self.show()
        self.raise_()

    def current_candidate(self) -> CompletionCandidate | None:
        row = self._list.currentRow()
        if 0 <= row < len(self._candidates):
            return self._candidates[row]
        return None

    def move_selection(self, offset: int) -> None:
        if not self._candidates:
            return
        row = (self._list.currentRow() + offset) % len(self._candidates)
        self._list.setCurrentRow(row)

    def accept_current(self) -> CompletionCandidate | None:
        candidate = self.current_candidate()
        if candidate is None:
            return None
        self._command_edit.setText(candidate.completion)
        self._command_edit.setCursorPosition(len(candidate.completion))
        return candidate

    def close_popup(self) -> bool:
        if not self.isVisible():
            return False
        self.hide()
        self._candidates.clear()
        self._list.clear()
        return True

    def _reposition(self) -> None:
        width = max(self._command_edit.width(), 420)
        row_height = max(self._list.sizeHintForRow(0), 44)
        height = min(len(self._candidates), 8) * row_height + 4
        self.resize(width, height)
        below = self._command_edit.mapToGlobal(self._command_edit.rect().bottomLeft())
        screen = QGuiApplication.screenAt(below)
        if screen is not None and below.y() + height > screen.availableGeometry().bottom():
            below.setY(
                self._command_edit.mapToGlobal(self._command_edit.rect().topLeft()).y() - height
            )
        self.move(below)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        self._list.setCurrentItem(item)
        self.accept_current()
        self._command_edit.setFocus()
