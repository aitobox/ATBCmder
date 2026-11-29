"""
EditorStatusBar — Status bar widget for CodeEditorWidget.

Displays cursor line/column position, selection statistics, modified (dirty) badge,
reopen/save character encoding dropdown menu, end-of-line (EOL) format switcher,
and file size.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QWidget,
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

SAVE_ENCODINGS: list[str] = [
    "UTF-8",
    "UTF-8 with BOM",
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
]

EOL_FORMATS: list[tuple[str, str]] = [
    ("LF", "LF (Unix / macOS)"),
    ("CRLF", "CRLF (Windows)"),
    ("CR", "CR (Classic Mac)"),
]


class EditorStatusBar(QWidget):
    """Bottom status bar widget for CodeEditorWidget and EditorDialog."""

    reload_encoding_changed = Signal(str)
    save_encoding_changed = Signal(str)
    eol_format_changed = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EditorStatusBar")

        self._current_line: int = 1
        self._current_col: int = 1
        self._total_lines: int = 1
        self._char_count: int = 0
        self._byte_count: int = 0
        self._is_dirty: bool = False
        self._current_encoding: str = "UTF-8"
        self._eol_format: str = "LF"
        self._file_size: int = 0
        self._updating_theme: bool = False
        self._applied_style_dark: Optional[bool] = None

        self._setup_ui()
        self._build_menus()
        self._apply_styles()
        self.retranslate_ui()

    def _setup_ui(self) -> None:
        """Initialize child widgets and status layout."""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("md", "xxs"))
        layout.setSpacing(space("lg"))

        # Left side: Position, Selection info, and Dirty badge
        self.pos_label = QLabel(self)
        self.pos_label.setObjectName("PosLabel")
        layout.addWidget(self.pos_label)

        self.sel_label = QLabel(self)
        self.sel_label.setObjectName("SelLabel")
        self.sel_label.hide()
        layout.addWidget(self.sel_label)

        self.dirty_label = QLabel(self)
        self.dirty_label.setObjectName("DirtyLabel")
        self.dirty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dirty_label.hide()
        layout.addWidget(self.dirty_label)

        # Spacer to push action buttons and file size to the right
        layout.addStretch(1)

        # Right side: EOL switcher, Encoding dropdown, File Size
        self.eol_btn = QPushButton(self)
        self.eol_btn.setObjectName("EolButton")
        self.eol_btn.setFlat(True)
        self.eol_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.eol_btn)

        self.encoding_btn = QPushButton(self)
        self.encoding_btn.setObjectName("EncodingButton")
        self.encoding_btn.setFlat(True)
        self.encoding_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.encoding_btn)

        self.size_label = QLabel(self)
        self.size_label.setObjectName("SizeLabel")
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.size_label)

    def _build_menus(self) -> None:
        """Create popup QMenus for Encoding and EOL format."""
        # --- Encoding Menu ---
        self._encoding_menu = QMenu(self)

        # Reopen with Encoding submenu
        self._reload_menu = self._encoding_menu.addMenu(tr("Reopen with Encoding"))
        self._reload_action_group = QActionGroup(self)
        self._reload_action_group.setExclusive(True)

        for enc in STANDARD_ENCODINGS:
            if enc == "Auto-detect":
                self._reload_menu.addSeparator()
                action_text = tr("Auto-detect")
            else:
                action_text = enc

            action = QAction(action_text, self._reload_menu)
            action.setData(enc)
            action.setCheckable(True)
            if enc == self._current_encoding:
                action.setChecked(True)
            action.triggered.connect(
                lambda checked=False, e=enc: self._on_reload_encoding_triggered(e)
            )
            self._reload_action_group.addAction(action)
            self._reload_menu.addAction(action)

        # Save with Encoding submenu
        self._save_menu = self._encoding_menu.addMenu(tr("Save with Encoding"))
        self._save_action_group = QActionGroup(self)
        self._save_action_group.setExclusive(True)

        for enc in SAVE_ENCODINGS:
            action = QAction(enc, self._save_menu)
            action.setCheckable(True)
            if enc == self._current_encoding:
                action.setChecked(True)
            action.triggered.connect(
                lambda checked=False, e=enc: self._on_save_encoding_triggered(e)
            )
            self._save_action_group.addAction(action)
            self._save_menu.addAction(action)

        self.encoding_btn.setMenu(self._encoding_menu)

        # --- EOL Menu ---
        self._eol_menu = QMenu(self)
        self._eol_action_group = QActionGroup(self)
        self._eol_action_group.setExclusive(True)

        self._eol_actions: list[tuple[QAction, str, str]] = []
        for eol_code, eol_label in EOL_FORMATS:
            action = QAction(eol_label, self._eol_menu)
            action.setCheckable(True)
            if eol_code == self._eol_format:
                action.setChecked(True)
            action.triggered.connect(
                lambda checked=False, code=eol_code: self._on_eol_action_triggered(code)
            )
            self._eol_action_group.addAction(action)
            self._eol_menu.addAction(action)
            self._eol_actions.append((action, eol_code, eol_label))

        self.eol_btn.setMenu(self._eol_menu)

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
        """Apply styling for status items."""
        dark = self._is_dark_mode()
        if self._applied_style_dark == dark:
            return
        self._applied_style_dark = dark
        dirty_fg = "#f87171" if dark else "#d32f2f"
        dirty_bg = "rgba(248, 113, 113, 0.18)" if dark else "rgba(211, 47, 47, 0.12)"
        dirty_border = "rgba(248, 113, 113, 0.45)" if dark else "rgba(211, 47, 47, 0.3)"
        self._updating_theme = True
        try:
            self.setStyleSheet(f"""
                EditorStatusBar {{
                    border-top: 1px solid palette(midlight);
                    font-size: {font_px('caption')}px;
                }}
                QLabel {{
                    padding: 0 4px;
                }}
                #DirtyLabel {{
                    color: {dirty_fg};
                    font-weight: bold;
                    padding: 1px 6px;
                    background-color: {dirty_bg};
                    border: 1px solid {dirty_border};
                    border-radius: 3px;
                }}
                #EncodingButton, #EolButton {{
                    padding: 1px 6px;
                    border: 1px solid transparent;
                    border-radius: 3px;
                    font-size: {font_px('caption')}px;
                }}
                #EncodingButton:hover, #EolButton:hover {{
                    border-color: palette(mid);
                    background-color: palette(midlight);
                }}
                #EncodingButton::menu-indicator, #EolButton::menu-indicator {{
                    image: none;
                    width: 0;
                }}
            """)
        finally:
            self._updating_theme = False

    @property
    def encoding_menu(self) -> QMenu:
        """Return the main encoding QMenu."""
        return self._encoding_menu

    @property
    def reload_encoding_menu(self) -> QMenu:
        """Return the 'Reopen with Encoding' submenu."""
        return self._reload_menu

    @property
    def save_encoding_menu(self) -> QMenu:
        """Return the 'Save with Encoding' submenu."""
        return self._save_menu

    @property
    def eol_menu(self) -> QMenu:
        """Return the EOL QMenu."""
        return self._eol_menu

    @property
    def current_encoding(self) -> str:
        """Return the currently selected encoding name."""
        return self._current_encoding

    @property
    def eol_format(self) -> str:
        """Return the currently selected EOL format."""
        return self._eol_format

    @property
    def is_dirty(self) -> bool:
        """Return whether the editor is marked as modified."""
        return self._is_dirty

    def _on_reload_encoding_triggered(self, encoding_name: str) -> None:
        """Handle encoding selection from Reopen submenu.

        The label is not switched here: the window applies the encoding only after the
        reload succeeds and restores the previous one when it is cancelled or fails.
        """
        self.reload_encoding_changed.emit(encoding_name)

    def _on_save_encoding_triggered(self, encoding_name: str) -> None:
        """Handle encoding selection from Save submenu."""
        self.update_encoding(encoding_name)
        self.save_encoding_changed.emit(encoding_name)

    def _on_eol_action_triggered(self, eol_code: str) -> None:
        """Handle EOL format selection from EOL menu."""
        self.update_eol_format(eol_code)
        self.eol_format_changed.emit(eol_code)

    def update_position(self, line: int, col: int, total_lines: int = 0) -> None:
        """Update cursor line, column, and total line count display."""
        self._current_line = max(1, line)
        self._current_col = max(1, col)
        self._total_lines = max(0, total_lines)

        if self._total_lines > 0:
            self.pos_label.setText(safe_tr("Ln %d/%d, Col %d", self._current_line, self._total_lines, self._current_col))
        else:
            self.pos_label.setText(safe_tr("Ln %d, Col %d", self._current_line, self._current_col))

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

    def set_dirty(self, is_dirty: bool) -> None:
        """Set and display the modified status badge."""
        self._is_dirty = is_dirty
        if is_dirty:
            self.dirty_label.setText(tr("● Modified"))
            self.dirty_label.show()
        else:
            self.dirty_label.setText("")
            self.dirty_label.hide()

    def update_encoding(self, encoding_name: str) -> None:
        """Update the displayed encoding and sync menu action check states."""
        clean_name = encoding_name.replace(" ▾", "").strip()
        self._current_encoding = clean_name
        self.encoding_btn.setText(f"{clean_name} ▾")

        # Sync reload menu
        for action in self._reload_action_group.actions():
            data_enc = action.data() or action.text()
            if str(data_enc).lower() == clean_name.lower():
                action.setChecked(True)
                break
        else:
            checked = self._reload_action_group.checkedAction()
            if checked:
                checked.setChecked(False)

        # Sync save menu
        for action in self._save_action_group.actions():
            if action.text().lower() == clean_name.lower():
                action.setChecked(True)
                break
        else:
            checked = self._save_action_group.checkedAction()
            if checked:
                checked.setChecked(False)

    def update_eol_format(self, eol_str: str) -> None:
        """Update the displayed EOL format (e.g. LF, CRLF, CR)."""
        clean_eol = eol_str.replace(" ▾", "").strip()
        self._eol_format = clean_eol
        self.eol_btn.setText(f"{clean_eol} ▾")

        # Sync EOL menu
        for action, code, _ in self._eol_actions:
            if code.upper() == clean_eol.upper():
                action.setChecked(True)
                break
        else:
            checked = self._eol_action_group.checkedAction()
            if checked:
                checked.setChecked(False)

    def update_file_size(self, size_bytes: int) -> None:
        """Update file size display."""
        self._file_size = max(0, size_bytes)
        self.size_label.setText(_format_size(self._file_size))

    def retranslate_ui(self) -> None:
        """Re-apply localized strings and tooltips."""
        self.pos_label.setToolTip(tr("Cursor line and column position"))
        self.sel_label.setToolTip(tr("Selected characters and byte size"))
        self.dirty_label.setToolTip(tr("File has unsaved changes"))
        self.eol_btn.setToolTip(tr("Line ending format (Click to change)"))
        self.encoding_btn.setToolTip(tr("Character encoding (Click to reopen or save with encoding)"))
        self.size_label.setToolTip(tr("File size"))

        self._reload_menu.setTitle(tr("Reopen with Encoding"))
        self._save_menu.setTitle(tr("Save with Encoding"))

        for action in self._reload_action_group.actions():
            enc_key = action.data() or action.text()
            if enc_key == "Auto-detect":
                action.setText(tr("Auto-detect"))

        for action, code, _label in self._eol_actions:
            if code == "LF":
                action.setText(tr("LF (Unix / macOS)"))
            elif code == "CRLF":
                action.setText(tr("CRLF (Windows)"))
            elif code == "CR":
                action.setText(tr("CR (Classic Mac)"))

        self.update_position(self._current_line, self._current_col, self._total_lines)
        self.update_selection(self._char_count, self._byte_count)
        self.set_dirty(self._is_dirty)
        self.update_encoding(self._current_encoding)
        self.update_eol_format(self._eol_format)
        self.update_file_size(self._file_size)
