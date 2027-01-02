"""
ViewerStatusBar — Compact status bar widget for Universal Viewer.

Displays cursor line/column position, selection statistics, dynamic encoding
switcher menu, end-of-line (EOL) format indicator, file size with progress,
and log tailing status indicator.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QPalette
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton, QMenu
)

from ...core.file_ops import _format_size
from ...core.i18n import safe_tr, tr
from ...core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import font_px, insets, space


STANDARD_ENCODINGS: list[str] = [
    "UTF-8",
    "GB18030",
    "GBK",
    "Big5",
    "Shift-JIS",
    "EUC-JP",
    "EUC-KR",
    "Windows-1252",
    "ISO-8859-1",
    "ASCII",
    "UTF-16 LE",
    "UTF-16 BE",
    "Auto-detect",
]

SYNTAX_LANGUAGES: list[tuple[str, str]] = [
    ("python", "Python"),
    ("javascript", "JavaScript"),
    ("typescript", "TypeScript"),
    ("json", "JSON"),
    ("yaml", "YAML"),
    ("toml", "TOML"),
    ("xml", "XML"),
    ("html", "HTML"),
    ("css", "CSS"),
    ("markdown", "Markdown"),
    ("bash", "Shell / Bash"),
    ("c", "C"),
    ("cpp", "C++"),
    ("go", "Go"),
    ("rust", "Rust"),
    ("java", "Java"),
    ("swift", "Swift"),
    ("sql", "SQL"),
    ("pascal", "Pascal"),
    ("ini", "INI / Config"),
    ("properties", "Properties"),
    ("diff", "Diff"),
    ("dockerfile", "Dockerfile"),
    ("makefile", "Makefile"),
]

_LANGUAGE_ALIAS_MAP: dict[str, str] = {
    "py": "python",
    "python3": "python",
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "yml": "yaml",
    "htm": "html",
    "md": "markdown",
    "sh": "bash",
    "zsh": "bash",
    "shell": "bash",
    "c++": "cpp",
    "cxx": "cpp",
    "golang": "go",
    "rs": "rust",
    "pas": "pascal",
    "delphi": "pascal",
    "cfg": "ini",
    "conf": "ini",
    "dosini": "ini",
    "jproperties": "properties",
    "docker": "dockerfile",
    "make": "makefile",
    "txt": "text",
    "plain": "text",
    "": "text",
}


def _normalize_language_key(lang_key: str) -> str:
    raw = (lang_key or "").strip().lower()
    if raw == "auto":
        return "auto"
    return _LANGUAGE_ALIAS_MAP.get(raw, raw)


class ViewerStatusBar(QWidget):
    """Bottom status bar widget for Universal Viewer and CodeViewerWidget."""

    encoding_changed = Signal(str)
    language_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ViewerStatusBar")
        # Without this a QWidget subclass ignores its stylesheet background.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._current_line: int = 1
        self._current_col: int = 1
        self._total_lines: int = 1
        self._char_count: int = 0
        self._byte_count: int = 0
        self._current_encoding: str = "UTF-8"
        self._current_language: str = "text"
        self._language_is_auto: bool = True
        self._eol_format: str = "LF"
        self._file_size: int = 0
        self._progress_pct: float = 100.0
        self._is_tail_active: bool = False
        self._updating_theme: bool = False
        self._applied_style_dark: bool | None = None

        self._setup_ui()
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self.clear_message)
        self._build_encoding_menu()
        self._build_language_menu()
        self._apply_styles()
        self.retranslate_ui()

    def _setup_ui(self) -> None:
        """Initialize child widgets and status layout."""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("md", "xxs"))
        layout.setSpacing(space("lg"))

        # Left side: Position and Selection info
        self.pos_label = QLabel(self)
        self.pos_label.setObjectName("PosLabel")
        layout.addWidget(self.pos_label)

        self.sel_label = QLabel(self)
        self.sel_label.setObjectName("SelLabel")
        self.sel_label.hide()
        layout.addWidget(self.sel_label)

        self.message_label = QLabel(self)
        self.message_label.setObjectName("StatusMessageLabel")
        self.message_label.hide()
        layout.addWidget(self.message_label)

        # Spacer to push indicators to the right
        layout.addStretch(1)

        # Right side: Tail status, Syntax Language, EOL format, Encoding dropdown, File Size / Progress
        self.tail_label = QLabel(self)
        self.tail_label.setObjectName("TailLabel")
        self.tail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tail_label.hide()
        layout.addWidget(self.tail_label)

        self.language_btn = QPushButton(self)
        self.language_btn.setObjectName("LanguageButton")
        self.language_btn.setFlat(True)
        self.language_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.language_btn)

        self.eol_label = QLabel(self)
        self.eol_label.setObjectName("EolLabel")
        self.eol_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.eol_label)

        self.encoding_btn = QPushButton(self)
        self.encoding_btn.setObjectName("EncodingButton")
        self.encoding_btn.setFlat(True)
        self.encoding_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.encoding_btn)

        self.size_label = QLabel(self)
        self.size_label.setObjectName("SizeLabel")
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.size_label)

    def _build_encoding_menu(self) -> None:
        """Create the popup QMenu for character encodings."""
        self._encoding_menu = QMenu(self)
        self._encoding_action_group = QActionGroup(self)
        self._encoding_action_group.setExclusive(True)

        for enc in STANDARD_ENCODINGS:
            if enc == "Auto-detect":
                self._encoding_menu.addSeparator()
                action_text = tr("Auto-detect")
            else:
                action_text = enc

            action = QAction(action_text, self._encoding_menu)
            action.setData(enc)
            action.setCheckable(True)
            if enc == self._current_encoding:
                action.setChecked(True)
            action.triggered.connect(lambda checked=False, e=enc: self._on_encoding_action_triggered(e))
            self._encoding_action_group.addAction(action)
            self._encoding_menu.addAction(action)

        self.encoding_btn.setMenu(self._encoding_menu)

    def _build_language_menu(self) -> None:
        """Create the popup QMenu for syntax highlighting language override."""
        self._language_menu = QMenu(self)
        self._language_action_group = QActionGroup(self)
        self._language_action_group.setExclusive(True)

        self._lang_auto_action = QAction(tr("Auto"), self._language_menu)
        self._lang_auto_action.setData("auto")
        self._lang_auto_action.setCheckable(True)
        self._lang_auto_action.setChecked(True)
        self._lang_auto_action.triggered.connect(
            lambda checked=False: self._on_language_action_triggered("auto")
        )
        self._language_action_group.addAction(self._lang_auto_action)
        self._language_menu.addAction(self._lang_auto_action)

        self._lang_plain_action = QAction(tr("Plain Text"), self._language_menu)
        self._lang_plain_action.setData("text")
        self._lang_plain_action.setCheckable(True)
        self._lang_plain_action.triggered.connect(
            lambda checked=False: self._on_language_action_triggered("text")
        )
        self._language_action_group.addAction(self._lang_plain_action)
        self._language_menu.addAction(self._lang_plain_action)
        self._language_menu.addSeparator()

        for lang_key, lang_label in SYNTAX_LANGUAGES:
            action = QAction(lang_label, self._language_menu)
            action.setData(lang_key)
            action.setCheckable(True)
            action.triggered.connect(
                lambda checked=False, key=lang_key: self._on_language_action_triggered(key)
            )
            self._language_action_group.addAction(action)
            self._language_menu.addAction(action)

        self.language_btn.setMenu(self._language_menu)

    def _is_dark_mode(self) -> bool:
        try:
            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:
            _ = exc
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if not getattr(self, "_updating_theme", False) and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_styles()

    def _apply_styles(self) -> None:
        """Apply subtle, clean styling for status items."""
        dark = self._is_dark_mode()
        if self._applied_style_dark == dark:
            return
        self._applied_style_dark = dark
        tail_fg = "#4ade80" if dark else "#2e7d32"
        tail_bg = "rgba(74, 222, 128, 0.18)" if dark else "rgba(76, 175, 80, 0.15)"
        tail_border = "rgba(74, 222, 128, 0.4)" if dark else "rgba(76, 175, 80, 0.3)"
        self._updating_theme = True
        try:
            self.setStyleSheet(f"""
                ViewerStatusBar {{
                    border-top: 1px solid palette(midlight);
                    font-size: {font_px('caption')}px;
                }}
                QLabel {{
                    padding: 0 4px;
                }}
                #StatusMessageLabel {{
                    color: palette(placeholder-text);
                    font-style: italic;
                    padding: 0 6px;
                }}
                #TailLabel {{
                    color: {tail_fg};
                    font-weight: bold;
                    padding: 1px 6px;
                    background-color: {tail_bg};
                    border: 1px solid {tail_border};
                    border-radius: 3px;
                }}
                #EncodingButton, #LanguageButton {{
                    padding: 1px 6px;
                    border: 1px solid transparent;
                    border-radius: 3px;
                    font-size: {font_px('caption')}px;
                }}
                #EncodingButton:hover, #LanguageButton:hover {{
                    border-color: palette(mid);
                    background-color: palette(midlight);
                }}
                #EncodingButton::menu-indicator, #LanguageButton::menu-indicator {{
                    image: none;
                    width: 0;
                }}
            """)
        finally:
            self._updating_theme = False

    @property
    def encoding_menu(self) -> QMenu:
        """Return the encoding QMenu instance."""
        return self._encoding_menu

    @property
    def language_menu(self) -> QMenu:
        """Return the syntax language QMenu instance."""
        return self._language_menu

    @property
    def current_encoding(self) -> str:
        """Return the currently selected encoding name."""
        return self._current_encoding

    @property
    def current_language(self) -> str:
        """Return the currently active syntax language key."""
        return self._current_language

    def _on_encoding_action_triggered(self, encoding_name: str) -> None:
        """Handle user selection from the encoding dropdown menu."""
        self.update_encoding(encoding_name)
        self.encoding_changed.emit(encoding_name)

    def _on_language_action_triggered(self, lang_key: str) -> None:
        """Handle user selection from the syntax language dropdown menu."""
        if lang_key == "auto":
            self._language_is_auto = True
        else:
            self.update_language(lang_key, is_auto=False)
        self.language_changed.emit(lang_key)

    def _format_language_display(self, lang_key: str) -> str:
        norm = _normalize_language_key(lang_key)
        if norm in ("text", "plain", ""):
            return tr("Plain Text")
        for key, label in SYNTAX_LANGUAGES:
            if key == norm:
                return label
        return norm.upper() if len(norm) <= 3 else norm.capitalize()

    def update_language(self, lang_key: str, *, is_auto: bool = False) -> None:
        """Update displayed syntax language and sync dropdown checkmarks."""
        norm = _normalize_language_key(lang_key)
        if norm == "auto":
            self._language_is_auto = True
            norm = self._current_language or "text"
        else:
            self._current_language = norm
            self._language_is_auto = is_auto

        display = self._format_language_display(self._current_language)
        self.language_btn.setText(f"{display} ▾")

        target_data = "auto" if self._language_is_auto else self._current_language
        matched = False
        for action in self._language_action_group.actions():
            if str(action.data() or "").lower() == target_data.lower():
                action.setChecked(True)
                matched = True
                break
        if not matched:
            checked = self._language_action_group.checkedAction()
            if checked is not None:
                checked.setChecked(False)

    def set_language_visible(self, visible: bool) -> None:
        """Show or hide the syntax language selector button."""
        self.language_btn.setVisible(visible)

    def update_position(self, line: int, col: int, total_lines: int = 0) -> None:
        """Update cursor line, column, and total line count display."""
        self._current_line = max(1, line)
        self._current_col = max(1, col)
        self._total_lines = max(0, total_lines)

        if self._total_lines > 0:
            self.pos_label.setText(safe_tr("Ln %d/%d, Col %d", self._current_line, self._total_lines, self._current_col))
        else:
            self.pos_label.setText(safe_tr("Ln %d, Col %d", self._current_line, self._current_col))

    def update_hex_position(self, offset: int, selected_bytes: int = 0) -> None:
        """Show the byte offset of the cursor and the number of selected bytes."""
        self.pos_label.setText(f"0x{offset:08X} ({offset:,})")
        self.sel_label.setText(_format_size(selected_bytes) if selected_bytes else "")
        self.sel_label.setVisible(selected_bytes > 0)

    def update_selection(self, char_count: int, byte_count: int = 0) -> None:
        """Update selection statistics (character count and byte size)."""
        self._char_count = max(0, char_count)
        self._byte_count = max(0, byte_count)

        if self._char_count > 0 or self._byte_count > 0:
            if self._byte_count > 0:
                self.sel_label.setText(
                    safe_tr("Sel: %d chars (%s)", self._char_count, _format_size(self._byte_count))
                )
            else:
                self.sel_label.setText(safe_tr("Sel: %d chars", self._char_count))
            self.sel_label.show()
        else:
            self.sel_label.setText("")
            self.sel_label.hide()

    def update_encoding(self, encoding_name: str) -> None:
        """Update the displayed encoding and sync menu action check state."""
        clean_name = encoding_name.replace(" ▾", "").strip()
        self._current_encoding = clean_name
        self.encoding_btn.setText(f"{clean_name} ▾")

        # Sync checked action in menu
        for action in self._encoding_action_group.actions():
            data_enc = action.data() or action.text()
            if str(data_enc).lower() == clean_name.lower():
                action.setChecked(True)
                break
        else:
            # Uncheck all if non-standard encoding
            checked = self._encoding_action_group.checkedAction()
            if checked:
                checked.setChecked(False)

    def update_eol_format(self, eol_str: str) -> None:
        """Update the displayed end-of-line (EOL) format (e.g. LF, CRLF, CR)."""
        self._eol_format = eol_str or ""
        self.eol_label.setText(self._eol_format)

    def update_file_info(self, file_size: int, progress_pct: float = -1.0) -> None:
        """Update file size and viewing progress display."""
        self._file_size = max(0, file_size)
        self._progress_pct = progress_pct

        formatted_size = _format_size(self._file_size)
        if 0.0 <= progress_pct <= 100.0:
            pct_str = f"{progress_pct:.0f}%" if progress_pct.is_integer() else f"{progress_pct:.1f}%"
            self.size_label.setText(f"{formatted_size} ({pct_str})")
        else:
            self.size_label.setText(formatted_size)

    def set_tail_status(self, active: bool) -> None:
        """Toggle follow / tail status badge."""
        self._is_tail_active = active
        if active:
            self.tail_label.setText(tr("TAIL"))
            self.tail_label.show()
        else:
            self.tail_label.setText("")
            self.tail_label.hide()

    def show_message(self, text: str, timeout_ms: int = 3000) -> None:
        """Display a transient status message, auto-clearing after *timeout_ms* if > 0."""
        if not text:
            self.clear_message()
            return
        self.message_label.setText(text)
        self.message_label.show()
        if timeout_ms > 0:
            self._message_timer.start(timeout_ms)
        else:
            self._message_timer.stop()

    def clear_message(self) -> None:
        """Clear and hide any active status message."""
        self._message_timer.stop()
        self.message_label.clear()
        self.message_label.hide()

    def retranslate_ui(self) -> None:
        """Re-apply localized strings and tooltips."""
        self.pos_label.setToolTip(tr("Cursor line and column position"))
        self.sel_label.setToolTip(tr("Selected characters and byte size"))
        self.tail_label.setToolTip(tr("Tail mode active (auto-refresh)"))
        self.language_btn.setToolTip(tr("Syntax highlighting language (Click to change)"))
        self.eol_label.setToolTip(tr("Line ending format (LF / CRLF / CR)"))
        self.encoding_btn.setToolTip(tr("File character encoding (Click to change)"))
        self.size_label.setToolTip(tr("File size and viewing progress"))

        self._lang_auto_action.setText(tr("Auto"))
        self._lang_plain_action.setText(tr("Plain Text"))

        for action in self._encoding_action_group.actions():
            enc_key = action.data() or action.text()
            if enc_key == "Auto-detect":
                action.setText(tr("Auto-detect"))

        self.update_position(self._current_line, self._current_col, self._total_lines)
        self.update_selection(self._char_count, self._byte_count)
        self.update_language(self._current_language, is_auto=self._language_is_auto)
        self.update_encoding(self._current_encoding)
        self.update_eol_format(self._eol_format)
        self.update_file_info(self._file_size, self._progress_pct)
        self.set_tail_status(self._is_tail_active)
