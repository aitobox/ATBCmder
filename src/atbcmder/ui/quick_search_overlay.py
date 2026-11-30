"""Double Commander-style quick search and filter control bar."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QSizePolicy, QToolButton, QWidget

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr
from atbcmder.core.quick_search import QuickSearchOptions
from atbcmder.core.theme_metrics import insets, space


class QuickSearchOverlay(QWidget):
    navigate_match = Signal(int)
    accept_match = Signal()
    cancel_search = Signal()
    focus_lost = Signal()
    leave_requested = Signal()
    search_text_changed = Signal(str)
    mode_changed = Signal(str)
    options_changed = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cfg = Config()
        self.mode = "search"
        self.implicit_mode = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("xxs"))
        layout.setSpacing(space("xxs"))

        self.edit = QLineEdit(self)
        self.edit.setToolTip(tr("Enter text to filter the current panel.\n\nType letters to quickly jump to matching files."))
        self.edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.edit, 1)

        self.filter_button = self._make_button(tr("Filter"), tr("Toggle between search or filter"), 58)
        self.filter_button.setCheckable(True)
        layout.addWidget(self.filter_button)

        self.match_beginning_button = self._make_button("{", tr("Match Beginning"), 30)
        self.match_ending_button = self._make_button("}", tr("Match Ending"), 30)
        self.case_sensitive_button = self._make_button("Aa", tr("Case Sensitive"), 38)
        self.files_button = self._make_button("F", tr("Files"), 30)
        self.directories_button = self._make_button("D", tr("Directories"), 30)
        self.option_buttons = (
            self.match_beginning_button,
            self.match_ending_button,
            self.case_sensitive_button,
            self.files_button,
            self.directories_button,
        )
        for button in self.option_buttons:
            button.setCheckable(True)
            layout.addWidget(button)

        self.close_button = self._make_button("X", tr("Close filter panel"), 34)
        layout.addWidget(self.close_button)

        self.setObjectName("QuickSearchOverlay")

        self.edit.textChanged.connect(self._on_text_changed)
        self.edit.installEventFilter(self)
        self.filter_button.toggled.connect(self._on_filter_toggled)
        self.close_button.clicked.connect(self.cancel_search.emit)
        for button in self.option_buttons:
            button.toggled.connect(self._on_options_toggled)

        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.cancel_search.emit)

        self.focus_timer = QTimer(self)
        self.focus_timer.setSingleShot(True)
        self.focus_timer.timeout.connect(self.focus_lost.emit)

        self.load_options()

    def _make_button(self, text: str, tooltip: str, width: int) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tooltip)
        button.setFixedSize(width, 28)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def load_options(self) -> None:
        options = QuickSearchOptions.from_config(self._cfg)
        for button in self.option_buttons:
            blocker = QSignalBlocker(button)
            if button is self.match_beginning_button:
                button.setChecked(options.match_beginning)
            elif button is self.match_ending_button:
                button.setChecked(options.match_ending)
            elif button is self.case_sensitive_button:
                button.setChecked(options.case_sensitive)
            elif button is self.files_button:
                button.setChecked(options.items in ("files", "files_and_directories"))
            else:
                button.setChecked(options.items in ("directories", "files_and_directories"))
            del blocker
        self.options_changed.emit(options)

    def current_options(self) -> QuickSearchOptions:
        if self.files_button.isChecked() and self.directories_button.isChecked():
            items = "files_and_directories"
        elif self.files_button.isChecked():
            items = "files"
        else:
            items = "directories"
        return QuickSearchOptions(
            match_beginning=self.match_beginning_button.isChecked(),
            match_ending=self.match_ending_button.isChecked(),
            case_sensitive=self.case_sensitive_button.isChecked(),
            items=items,
            diacritics=self._cfg.get("quick_search", "diacritics", default=True),
            pinyin_search=bool(self._cfg.get("quick_search", "pinyin_search", default=True)),
        )

    def show_for_mode(self, mode: str, text: str | None = None, *, implicit: bool = False) -> None:
        self.set_mode(mode)
        self.implicit_mode = implicit
        if text is not None:
            if self.isVisible() and self.edit.hasFocus():
                self.edit.insert(text)
            else:
                self.edit.setText(text)
        if implicit:
            self.hide()
            self.timer.start()
            return
        self.timer.stop()
        self.show()
        self.edit.setFocus()
        if text is None:
            self.edit.selectAll()

    def show_mode(self, implicit: bool) -> None:
        self.show_for_mode("search", implicit=implicit)

    def set_mode(self, mode: str) -> None:
        mode = "filter" if mode == "filter" else "search"
        blocker = QSignalBlocker(self.filter_button)
        self.filter_button.setChecked(mode == "filter")
        del blocker
        if self.mode != mode:
            self.mode = mode
            self.mode_changed.emit(mode)

    def _on_text_changed(self, text: str) -> None:
        if self.implicit_mode:
            self.timer.start()
        self.search_text_changed.emit(text)

    def _on_filter_toggled(self, checked: bool) -> None:
        self.mode = "filter" if checked else "search"
        self.mode_changed.emit(self.mode)

    def _on_options_toggled(self, _checked: bool) -> None:
        sender = self.sender()
        if sender in (self.files_button, self.directories_button):
            if not self.files_button.isChecked() and not self.directories_button.isChecked():
                blocker = QSignalBlocker(sender)
                sender.setChecked(True)
                del blocker

        options = self.current_options()
        if self._cfg.get("quick_filter", "save_session", default=False):
            self._cfg.set("quick_search", "match_beginning", options.match_beginning)
            self._cfg.set("quick_search", "match_ending", options.match_ending)
            self._cfg.set("quick_search", "case_sensitive", options.case_sensitive)
            self._cfg.set("quick_search", "items", options.items)
            self._cfg.save()
        self.options_changed.emit(options)

    def eventFilter(self, obj: object, event: QEvent) -> bool:
        if obj != self.edit:
            return super().eventFilter(obj, event)
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            modifiers = event.modifiers()
            if key == Qt.Key.Key_Up:
                self.navigate_match.emit(-1)
                return True
            if key == Qt.Key.Key_Down:
                self.navigate_match.emit(1)
                return True
            if key == Qt.Key.Key_Home and modifiers & Qt.KeyboardModifier.ControlModifier:
                self.navigate_match.emit(2)
                return True
            if key == Qt.Key.Key_End and modifiers & Qt.KeyboardModifier.ControlModifier:
                self.navigate_match.emit(-2)
                return True
            if key in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                self.accept_match.emit()
                return True
            if key == Qt.Key.Key_Tab:
                self.leave_requested.emit()
                return True
            if key == Qt.Key.Key_Escape:
                self.cancel_search.emit()
                return True
        elif event.type() == QEvent.Type.FocusOut:
            self.focus_timer.start(0)
        return super().eventFilter(obj, event)

    def retranslate_ui(self, lang: str | None = None) -> None:
        """Update all text and tooltips dynamically when language changes."""
        self.edit.setToolTip(tr("Enter text to filter the current panel.\n\nType letters to quickly jump to matching files."))
        self.filter_button.setText(tr("Filter"))
        self.filter_button.setToolTip(tr("Toggle between search or filter"))
        self.match_beginning_button.setToolTip(tr("Match Beginning"))
        self.match_ending_button.setToolTip(tr("Match Ending"))
        self.case_sensitive_button.setToolTip(tr("Case Sensitive"))
        self.files_button.setToolTip(tr("Files"))
        self.directories_button.setToolTip(tr("Directories"))
        self.close_button.setToolTip(tr("Close filter panel"))

