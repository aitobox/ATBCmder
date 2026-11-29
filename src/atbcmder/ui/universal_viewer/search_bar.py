"""
ViewerSearchBar — Interactive search bar widget for Universal Viewer.

Provides search text input, match counter display (e.g. '3/10'),
Previous/Next navigation, search options (case sensitive, whole word, regex),
and keyboard shortcuts (Enter/F3 for Next, Shift+Enter/Shift+F3 for Prev, Esc to Close).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QObject, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLineEdit, QLabel, QPushButton,
    QCheckBox, QToolButton, QSizePolicy
)

from ...core.i18n import tr
from atbcmder.core.theme_metrics import insets, space


class ViewerSearchBar(QWidget):
    """Bottom/top interactive search bar widget for code and text viewers."""

    search_text_changed = Signal(str)
    find_next_requested = Signal()
    find_prev_requested = Signal()
    options_changed = Signal(bool, bool, bool)  # (case_sensitive, whole_word, regex)
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerSearchBar")

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        """Initialize UI layout and child widgets."""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xs"))
        layout.setSpacing(space("sm"))

        # Search Input
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(tr("Search..."))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.installEventFilter(self)
        self.search_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.search_input)

        # Match Count Label
        self.match_label = QLabel("0/0", self)
        self.match_label.setObjectName("MatchCountLabel")
        self.match_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.match_label.setMinimumWidth(50)
        layout.addWidget(self.match_label)

        # Navigation Buttons (Previous / Next)
        self.prev_button = QPushButton(tr("◀ Prev"), self)
        self.prev_button.setToolTip(tr("Previous match (Shift+F3)"))
        layout.addWidget(self.prev_button)

        self.next_button = QPushButton(tr("Next ▶"), self)
        self.next_button.setToolTip(tr("Next match (F3)"))
        layout.addWidget(self.next_button)

        # Search Option Checkboxes
        self.case_checkbox = QCheckBox(tr("Match Case"), self)
        self.case_checkbox.setToolTip(tr("Case sensitive search"))
        layout.addWidget(self.case_checkbox)

        self.whole_word_checkbox = QCheckBox(tr("Whole Word"), self)
        self.whole_word_checkbox.setToolTip(tr("Match whole words only"))
        layout.addWidget(self.whole_word_checkbox)

        self.regex_checkbox = QCheckBox(tr("Regex"), self)
        self.regex_checkbox.setToolTip(tr("Use regular expressions"))
        layout.addWidget(self.regex_checkbox)

        # Close Button
        self.close_button = QToolButton(self)
        self.close_button.setText("✕")
        self.close_button.setToolTip(tr("Close search bar (Esc)"))
        self.close_button.setAutoRaise(True)
        layout.addWidget(self.close_button)

    def _connect_signals(self) -> None:
        """Connect widget signals to internal handlers and public signals."""
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.prev_button.clicked.connect(self.find_prev_requested.emit)
        self.next_button.clicked.connect(self.find_next_requested.emit)

        self.case_checkbox.toggled.connect(self._on_option_toggled)
        self.whole_word_checkbox.toggled.connect(self._on_option_toggled)
        self.regex_checkbox.toggled.connect(self._on_option_toggled)

        self.close_button.clicked.connect(self.close_search)

    def _on_search_text_changed(self, text: str) -> None:
        """Handle search input text modifications."""
        self.search_text_changed.emit(text)

    def _on_option_toggled(self, _: bool) -> None:
        """Emit options_changed whenever any option checkbox toggles."""
        self.options_changed.emit(self.case_sensitive, self.whole_word, self.is_regex)

    @property
    def search_text(self) -> str:
        """Return the current search query text."""
        return self.search_input.text()

    @search_text.setter
    def search_text(self, text: str) -> None:
        """Set the current search query text."""
        self.search_input.setText(text)

    @property
    def case_sensitive(self) -> bool:
        """Return whether case sensitive matching is enabled."""
        return self.case_checkbox.isChecked()

    @case_sensitive.setter
    def case_sensitive(self, enabled: bool) -> None:
        """Set whether case sensitive matching is enabled."""
        self.case_checkbox.setChecked(enabled)

    @property
    def whole_word(self) -> bool:
        """Return whether whole word matching is enabled."""
        return self.whole_word_checkbox.isChecked()

    @whole_word.setter
    def whole_word(self, enabled: bool) -> None:
        """Set whether whole word matching is enabled."""
        self.whole_word_checkbox.setChecked(enabled)

    @property
    def is_regex(self) -> bool:
        """Return whether regular expression mode is enabled."""
        return self.regex_checkbox.isChecked()

    @is_regex.setter
    def is_regex(self, enabled: bool) -> None:
        """Set whether regular expression mode is enabled."""
        self.regex_checkbox.setChecked(enabled)

    def set_match_info(self, current_idx: int, total_count: int) -> None:
        """Update match counter display (e.g. '3/10' or '0/0')."""
        if total_count <= 0 or current_idx <= 0:
            self.match_label.setText("0/0")
        else:
            self.match_label.setText(f"{current_idx}/{total_count}")

    def show_and_focus(self) -> None:
        """Display search bar, focus search input, and select all text."""
        self.show()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def clear_search(self) -> None:
        """Clear search input text and reset match counter."""
        self.search_input.clear()
        self.set_match_info(0, 0)

    def close_search(self) -> None:
        """Hide search bar and emit closed signal."""
        self.hide()
        self.closed.emit()

    def retranslate_ui(self) -> None:
        """Re-apply localized strings and tooltips."""
        self.search_input.setPlaceholderText(tr("Search..."))
        self.prev_button.setText(tr("◀ Prev"))
        self.prev_button.setToolTip(tr("Previous match (Shift+F3)"))
        self.next_button.setText(tr("Next ▶"))
        self.next_button.setToolTip(tr("Next match (F3)"))
        self.case_checkbox.setText(tr("Match Case"))
        self.case_checkbox.setToolTip(tr("Case sensitive search"))
        self.whole_word_checkbox.setText(tr("Whole Word"))
        self.whole_word_checkbox.setToolTip(tr("Match whole words only"))
        self.regex_checkbox.setText(tr("Regex"))
        self.regex_checkbox.setToolTip(tr("Use regular expressions"))
        self.close_button.setToolTip(tr("Close search bar (Esc)"))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle escape key to close search bar."""
        if event.key() == Qt.Key.Key_Escape:
            self.close_search()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Intercept key events in search_input for navigation and dismissal."""
        if watched is self.search_input and event.type() == QEvent.Type.KeyPress:
            if isinstance(event, QKeyEvent):
                key = event.key()
                modifiers = event.modifiers()

                if key == Qt.Key.Key_Escape:
                    self.close_search()
                    return True

                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if modifiers & Qt.KeyboardModifier.ShiftModifier:
                        self.find_prev_requested.emit()
                    else:
                        self.find_next_requested.emit()
                    return True

                if key == Qt.Key.Key_F3:
                    if modifiers & Qt.KeyboardModifier.ShiftModifier:
                        self.find_prev_requested.emit()
                    else:
                        self.find_next_requested.emit()
                    return True

        return super().eventFilter(watched, event)
