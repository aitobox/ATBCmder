"""
ViewerSearchBar — Interactive search bar widget for Universal Viewer.

Provides search text input, match counter display (e.g. '3/10'),
Previous/Next navigation, search options (case sensitive, whole word, regex),
and keyboard shortcuts (Enter/F3/⌘G for Next, Shift+Enter/Shift+F3/⇧⌘G for
Prev, Esc to Close).  A query with no matches turns the field red, and an
invalid regular expression is flagged with its error message.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QObject, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLineEdit, QLabel,
    QCheckBox, QToolButton, QSizePolicy
)

from ...core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space

ERROR_STYLE = "QLineEdit#ViewerSearchInput { border: 1px solid #FF3B30; background: rgba(255, 59, 48, 0.12); }"
_ERROR_LABEL_STYLE = "color: #FF3B30;"


def _is_find_again(event: QKeyEvent) -> bool:
    """True for ⌘G / Ctrl+G (with or without Shift)."""
    mods = event.modifiers()
    command = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
    return command and event.key() == Qt.Key.Key_G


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
        self._regex_error: str = ""
        self._no_match: bool = False

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        """Initialize UI layout and child widgets."""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("sm", "xs"))
        layout.setSpacing(space("sm"))

        # Search Input
        self.search_input = QLineEdit(self)
        self.search_input.setObjectName("ViewerSearchInput")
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

        # Navigation Buttons (Previous / Next): compact monochrome icons
        self.prev_button = self._icon_button("chevron-left")
        layout.addWidget(self.prev_button)
        self.next_button = self._icon_button("chevron-right")
        layout.addWidget(self.next_button)

        # Search Option Checkboxes
        self.case_checkbox = QCheckBox(self)
        layout.addWidget(self.case_checkbox)
        self.whole_word_checkbox = QCheckBox(self)
        layout.addWidget(self.whole_word_checkbox)
        self.regex_checkbox = QCheckBox(self)
        layout.addWidget(self.regex_checkbox)

        # Close Button
        self.close_button = self._icon_button("x")
        layout.addWidget(self.close_button)

        self.retranslate_ui()

    def _icon_button(self, icon_name: str) -> QToolButton:
        from ..utils import lucide_icon
        button = QToolButton(self)
        button.setAutoRaise(True)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        icon = lucide_icon(icon_name, 16)
        if icon is not None:
            button.setIcon(icon)
        button.setProperty("lucide_icon", icon_name)
        return button

    def _refresh_icons(self) -> None:
        from ..utils import lucide_icon
        for button in (self.prev_button, self.next_button, self.close_button):
            name = button.property("lucide_icon")
            icon = lucide_icon(name, 16) if isinstance(name, str) else None
            if icon is not None:
                button.setIcon(icon)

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
        if not text:
            self._regex_error = ""
            self._no_match = False
            self._apply_feedback()
        self.search_text_changed.emit(text)

    def _on_option_toggled(self, _: bool) -> None:
        """Emit options_changed whenever any option checkbox toggles."""
        self.options_changed.emit(self.case_sensitive, self.whole_word, self.is_regex)

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------

    def set_options_visible(self, visible: bool) -> None:
        """Show the case / whole-word / regex options only where the panel honours them."""
        for box in (self.case_checkbox, self.whole_word_checkbox, self.regex_checkbox):
            box.setVisible(visible)
            if not visible and box.isChecked():
                box.setChecked(False)

    @property
    def options_visible(self) -> bool:
        return not self.case_checkbox.isHidden()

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

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------

    @property
    def has_no_match(self) -> bool:
        """True while a non-empty query has zero matches (red state)."""
        return self._no_match

    @property
    def regex_error(self) -> str:
        return self._regex_error

    def set_match_info(self, current_idx: int, total_count: int, *, counting: bool = False) -> None:
        """Update match counter display (e.g. '3/10' or '0/0') and the red no-match state.

        While *counting*, more matches may follow: the counter ends in an ellipsis.
        """
        if total_count <= 0 or current_idx <= 0:
            self.match_label.setText("…" if counting else "0/0")
        else:
            self.match_label.setText(f"{current_idx}/{total_count}" + ("…" if counting else ""))
        self._regex_error = ""
        self._no_match = total_count <= 0 and not counting and bool(self.search_input.text())
        self._apply_feedback()

    def set_regex_error(self, message: str) -> None:
        """Flag the query as an invalid regular expression (empty *message* clears it)."""
        self._regex_error = message
        if message:
            self._no_match = False
            self.match_label.setText("!")
        self._apply_feedback()

    def _apply_feedback(self) -> None:
        error = bool(self._regex_error) or self._no_match
        self.search_input.setStyleSheet(ERROR_STYLE if error else "")
        self.match_label.setStyleSheet(_ERROR_LABEL_STYLE if error else "")
        if self._regex_error:
            tip = safe_tr("Invalid regular expression: %s", self._regex_error)
        elif self._no_match:
            tip = tr("No matches")
        else:
            tip = ""
        self.search_input.setToolTip(tip)
        self.match_label.setToolTip(tip)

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
        for button, tip in (
            (self.prev_button, tr("Previous match (Shift+F3)")),
            (self.next_button, tr("Next match (F3)")),
            (self.close_button, tr("Close search bar (Esc)")),
        ):
            button.setToolTip(tip)
            button.setAccessibleName(tip)
        self.case_checkbox.setText(tr("Match Case"))
        self.case_checkbox.setToolTip(tr("Case sensitive search"))
        self.whole_word_checkbox.setText(tr("Whole Word"))
        self.whole_word_checkbox.setToolTip(tr("Match whole words only"))
        self.regex_checkbox.setText(tr("Regex"))
        self.regex_checkbox.setToolTip(tr("Use regular expressions"))
        self._apply_feedback()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._refresh_icons()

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
                shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

                if key == Qt.Key.Key_Escape:
                    self.close_search()
                    return True

                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F3) or _is_find_again(event):
                    if shift:
                        self.find_prev_requested.emit()
                    else:
                        self.find_next_requested.emit()
                    return True

        return super().eventFilter(watched, event)
