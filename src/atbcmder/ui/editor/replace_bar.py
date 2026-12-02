"""
EditorReplaceBar — Find and replace bar widget for CodeEditorWidget.

Provides interactive find and replace inputs, match counting, navigation,
case sensitivity, whole word, regex options, and keyboard shortcuts.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core.i18n import tr
from atbcmder.core.theme_metrics import insets, space


class EditorReplaceBar(QWidget):
    """Interactive Find and Replace bar for code and text editor."""

    SEARCH_DEBOUNCE_MS: int = 130

    search_text_changed = Signal(str)
    search_query_debounced = Signal(str)
    replace_text_changed = Signal(str)
    find_next_requested = Signal()
    find_prev_requested = Signal()
    replace_requested = Signal(str, str)  # (find_text, replace_text)
    replace_all_requested = Signal(str, str)  # (find_text, replace_text)
    options_changed = Signal(bool, bool, bool)  # (case_sensitive, whole_word, regex)
    in_selection_changed = Signal(bool)
    closed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EditorReplaceBar")

        self._from_user_edit: bool = False
        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(self.SEARCH_DEBOUNCE_MS)
        self._search_debounce_timer.timeout.connect(self._on_search_debounce_timeout)

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        """Initialize find and replace layouts and child widgets."""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*insets("sm", "xs"))
        main_layout.setSpacing(space("xs"))

        # -------------------------------------------------------------
        # Row 1: Find Row
        # -------------------------------------------------------------
        find_widget = QWidget(self)
        find_layout = QHBoxLayout(find_widget)
        find_layout.setContentsMargins(0, 0, 0, 0)
        find_layout.setSpacing(space("sm"))

        # Search Input
        self.search_input = QLineEdit(find_widget)
        self.search_input.setPlaceholderText(tr("Find..."))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.installEventFilter(self)
        self.search_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        find_layout.addWidget(self.search_input)

        # Match Count Label
        self.match_label = QLabel("0/0", find_widget)
        self.match_label.setObjectName("MatchCountLabel")
        self.match_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.match_label.setMinimumWidth(50)
        self.match_count_label = self.match_label
        find_layout.addWidget(self.match_label)

        # Navigation Buttons (Previous / Next)
        self.prev_button = QPushButton(tr("◀ Prev"), find_widget)
        self.prev_button.setToolTip(tr("Previous match (Shift+F3)"))
        self.prev_btn = self.prev_button
        find_layout.addWidget(self.prev_button)

        self.next_button = QPushButton(tr("Next ▶"), find_widget)
        self.next_button.setToolTip(tr("Next match (F3)"))
        self.next_btn = self.next_button
        find_layout.addWidget(self.next_button)

        # Search Option Checkboxes
        self.case_checkbox = QCheckBox(tr("Match Case"), find_widget)
        self.case_checkbox.setToolTip(tr("Case sensitive search"))
        self.case_cb = self.case_checkbox
        find_layout.addWidget(self.case_checkbox)

        self.whole_word_checkbox = QCheckBox(tr("Whole Word"), find_widget)
        self.whole_word_checkbox.setToolTip(tr("Match whole words only"))
        self.whole_word_cb = self.whole_word_checkbox
        find_layout.addWidget(self.whole_word_checkbox)

        self.regex_checkbox = QCheckBox(tr("Regex"), find_widget)
        self.regex_checkbox.setToolTip(tr("Use regular expressions"))
        self.regex_cb = self.regex_checkbox
        find_layout.addWidget(self.regex_checkbox)

        self.in_selection_checkbox = QCheckBox(tr("In Selection"), find_widget)
        self.in_selection_checkbox.setToolTip(tr("Search and replace only within the selected text"))
        self.in_selection_cb = self.in_selection_checkbox
        find_layout.addWidget(self.in_selection_checkbox)

        # Close Button
        self.close_button = QToolButton(find_widget)
        self.close_button.setText("✕")
        self.close_button.setToolTip(tr("Close (Esc)"))
        self.close_button.setAutoRaise(True)
        self.close_btn = self.close_button
        find_layout.addWidget(self.close_button)

        main_layout.addWidget(find_widget)

        # -------------------------------------------------------------
        # Row 2: Replace Row (inside collapsible replace_widget)
        # -------------------------------------------------------------
        self.replace_widget = QWidget(self)
        replace_layout = QHBoxLayout(self.replace_widget)
        replace_layout.setContentsMargins(0, 0, 0, 0)
        replace_layout.setSpacing(space("sm"))

        # Replace Input
        self.replace_input = QLineEdit(self.replace_widget)
        self.replace_input.setPlaceholderText(tr("Replace with..."))
        self.replace_input.setClearButtonEnabled(True)
        self.replace_input.installEventFilter(self)
        self.replace_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        replace_layout.addWidget(self.replace_input)

        # Replace Buttons
        self.replace_btn = QPushButton(tr("Replace"), self.replace_widget)
        self.replace_btn.setToolTip(tr("Replace current match"))
        self.replace_button = self.replace_btn
        replace_layout.addWidget(self.replace_btn)

        self.replace_all_btn = QPushButton(tr("Replace All"), self.replace_widget)
        self.replace_all_btn.setToolTip(tr("Replace all matches"))
        self.replace_all_button = self.replace_all_btn
        replace_layout.addWidget(self.replace_all_btn)

        main_layout.addWidget(self.replace_widget)

    def _connect_signals(self) -> None:
        """Connect UI signals to internal handlers and public signals."""
        # textEdited fires right before textChanged only for interactive typing.
        self.search_input.textEdited.connect(self._on_search_text_edited)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.replace_input.textChanged.connect(self._on_replace_text_changed)

        self.prev_button.clicked.connect(self._request_find_prev)
        self.next_button.clicked.connect(self._request_find_next)

        self.case_checkbox.toggled.connect(self._on_option_toggled)
        self.whole_word_checkbox.toggled.connect(self._on_option_toggled)
        self.regex_checkbox.toggled.connect(self._on_option_toggled)
        self.in_selection_checkbox.toggled.connect(self.in_selection_changed.emit)

        self.replace_btn.clicked.connect(self._on_replace_clicked)
        self.replace_all_btn.clicked.connect(self._on_replace_all_clicked)

        self.close_button.clicked.connect(self.close_bar)

    def _on_search_text_edited(self, _text: str) -> None:
        """Mark the upcoming textChanged as coming from interactive user input."""
        self._from_user_edit = True

    def _on_search_text_changed(self, text: str) -> None:
        """Handle search text change, debouncing interactive typing."""
        from_user = self._from_user_edit
        self._from_user_edit = False
        self.search_text_changed.emit(text)
        if from_user and self._search_debounce_timer.interval() > 0:
            self._search_debounce_timer.start()
        else:
            self._search_debounce_timer.stop()
            self.search_query_debounced.emit(text)

    def _on_search_debounce_timeout(self) -> None:
        """Emit debounced search query once typing pauses."""
        self.search_query_debounced.emit(self.search_text)

    def flush_pending_search(self) -> None:
        """Immediately execute any pending debounced search."""
        if self._search_debounce_timer.isActive():
            self._search_debounce_timer.stop()
            self.search_query_debounced.emit(self.search_text)

    def _request_find_next(self) -> None:
        self.flush_pending_search()
        self.find_next_requested.emit()

    def _request_find_prev(self) -> None:
        self.flush_pending_search()
        self.find_prev_requested.emit()

    def _on_replace_text_changed(self, text: str) -> None:
        """Handle replace text change."""
        self.replace_text_changed.emit(text)

    def _on_option_toggled(self, _: bool) -> None:
        """Emit options_changed when any checkbox is toggled."""
        self._search_debounce_timer.stop()
        self.options_changed.emit(self.case_sensitive, self.whole_word, self.is_regex)

    def _on_replace_clicked(self) -> None:
        """Emit replace_requested with search text and replace text."""
        self.flush_pending_search()
        self.replace_requested.emit(self.search_text, self.replace_text)

    def _on_replace_all_clicked(self) -> None:
        """Emit replace_all_requested with search text and replace text."""
        self.flush_pending_search()
        self.replace_all_requested.emit(self.search_text, self.replace_text)

    @property
    def debounce_ms(self) -> int:
        """Return incremental search debounce interval in milliseconds."""
        return self._search_debounce_timer.interval()

    @debounce_ms.setter
    def debounce_ms(self, ms: int) -> None:
        self._search_debounce_timer.setInterval(max(0, int(ms)))

    @property
    def search_text(self) -> str:
        """Return current search string."""
        return self.search_input.text()

    @search_text.setter
    def search_text(self, text: str) -> None:
        """Set current search string."""
        self.search_input.setText(text)

    @property
    def replace_text(self) -> str:
        """Return current replace string."""
        return self.replace_input.text()

    @replace_text.setter
    def replace_text(self, text: str) -> None:
        """Set current replace string."""
        self.replace_input.setText(text)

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

    @property
    def in_selection(self) -> bool:
        """Return whether Find in Selection mode is enabled."""
        return self.in_selection_checkbox.isChecked()

    @in_selection.setter
    def in_selection(self, enabled: bool) -> None:
        """Set whether Find in Selection mode is enabled."""
        self.in_selection_checkbox.setChecked(enabled)

    @property
    def is_replace_visible(self) -> bool:
        """Return whether the replace row is currently visible."""
        return self.replace_widget.isVisible()

    def show_find(self) -> None:
        """Show search bar in Find mode (hiding replace row) and focus search input."""
        self.replace_widget.hide()
        self.show()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def show_replace(self) -> None:
        """Show search bar in Replace mode (showing replace row) and focus appropriate input."""
        self.replace_widget.show()
        self.show()
        if self.search_input.text():
            self.replace_input.setFocus()
            self.replace_input.selectAll()
        else:
            self.search_input.setFocus()
            self.search_input.selectAll()

    def close_bar(self) -> None:
        """Hide search/replace bar and emit closed signal."""
        self._search_debounce_timer.stop()
        self.hide()
        self.closed.emit()

    def close_search(self) -> None:
        """Alias for close_bar."""
        self.close_bar()

    def set_pattern_error(self, message: str) -> None:
        """Flag an invalid regular expression in the match counter; empty *message* clears it."""
        if message:
            self.match_label.setText(tr("Invalid regex"))
            self.match_label.setToolTip(message)
            self.match_label.setStyleSheet("color: #d93025;")
        else:
            self.match_label.setToolTip("")
            self.match_label.setStyleSheet("")

    def set_match_info(self, current_idx: int, total_count: int) -> None:
        """Update match count display (e.g. '3/10' or '0/0')."""
        self.set_pattern_error("")
        if total_count <= 0 or current_idx <= 0:
            self.match_label.setText("0/0")
        else:
            self.match_label.setText(f"{current_idx}/{total_count}")

    def clear(self) -> None:
        """Clear search input, replace input, and reset match info."""
        self.search_input.clear()
        self.replace_input.clear()
        self.set_match_info(0, 0)

    def clear_search(self) -> None:
        """Alias for clear."""
        self.clear()

    def retranslate_ui(self) -> None:
        """Re-apply localized strings and tooltips."""
        self.search_input.setPlaceholderText(tr("Find..."))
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
        self.in_selection_checkbox.setText(tr("In Selection"))
        self.in_selection_checkbox.setToolTip(tr("Search and replace only within the selected text"))
        self.close_button.setToolTip(tr("Close (Esc)"))

        self.replace_input.setPlaceholderText(tr("Replace with..."))
        self.replace_btn.setText(tr("Replace"))
        self.replace_btn.setToolTip(tr("Replace current match"))
        self.replace_all_btn.setText(tr("Replace All"))
        self.replace_all_btn.setToolTip(tr("Replace all matches"))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle escape key to close bar."""
        if event.key() == Qt.Key.Key_Escape:
            self.close_bar()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Intercept key events in search and replace inputs for keyboard shortcuts."""
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            key = event.key()
            modifiers = event.modifiers()

            if key == Qt.Key.Key_Escape:
                self.close_bar()
                return True

            if watched is self.search_input:
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if modifiers & Qt.KeyboardModifier.ShiftModifier:
                        self._request_find_prev()
                    else:
                        self._request_find_next()
                    return True

                if key == Qt.Key.Key_F3:
                    if modifiers & Qt.KeyboardModifier.ShiftModifier:
                        self._request_find_prev()
                    else:
                        self._request_find_next()
                    return True

            elif watched is self.replace_input:
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self._on_replace_clicked()
                    return True

        return super().eventFilter(watched, event)
