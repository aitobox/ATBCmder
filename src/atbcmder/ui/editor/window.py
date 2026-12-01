"""
EditorWindow — Top-level non-modal text and code editor window for ATBCmder.

Features:
- Non-modal, multiple concurrent instances.
- Pygments syntax highlighting, line numbers gutter, and smart indentation.
- Interactive Find and Replace bar with regex and match counting.
- Comprehensive status bar with cursor position, selection stats, dirty badge,
  encoding selector, and EOL switcher.
- Atomic safe file save and Save As.
- Unsaved changes protection on close.
- Full internationalization (i18n).
"""
from __future__ import annotations

import errno
import io
import logging
import os
import re
import stat
import sys
import tempfile
from typing import Any, Optional

import shiboken6
from PySide6.QtCore import QEvent, QEventLoop, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QKeySequence,
    QPalette,
    QShowEvent,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.i18n import on_language_changed, safe_tr, tr
from ...core.theme_manager import ThemeManager
from ...utils.encoding_utils import (
    ENCODING_CODEC_MAP,  # noqa: F401  re-exported for callers of the editor module
    detect_text_encoding,
    format_display_encoding,
    resolve_codec_name,
)
from ...utils.path_utils import real_home
from ...utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..utils import get_app_icon_by_name
from ..overflow_toolbar import OverflowController
from .code_editor import CodeEditorWidget
from .replace_bar import EditorReplaceBar
from .status_bar import EditorStatusBar

_log = logging.getLogger(__name__)

# Files larger than this prompt before being loaded on the GUI thread
MAX_EDIT_FILE_SIZE = 32 * 1024 * 1024


class EditorWindow(QMainWindow):
    """Non-modal, top-level text and code editor window for ATBCmder (F4)."""

    file_saved = Signal(str)
    saved = file_saved
    closed = Signal()

    def __init__(self, filepath: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.filepath: str = os.path.abspath(filepath) if filepath else ""
        self._is_dirty: bool = False
        self._is_loading: bool = False
        self._current_encoding: str = "UTF-8"
        self._eol_format: str = "LF"
        # True when the file had bytes the chosen codec could not decode; the buffer is
        # then read-only and saving is refused, so the replacement characters never
        # overwrite the original bytes.
        self._lossy_decode: bool = False
        # True for a temp copy of an archive member: edits cannot be written back.
        self._archive_read_only: bool = False

        # Search state
        self._search_matches: list[tuple[int, int]] = []
        self._search_match_objs: list[re.Match[str]] = []
        self._current_match_index: int = -1
        self._search_matches_stale: bool = False
        self._edited_since_last_find: bool = False
        self._in_replace: bool = False

        # Modal event loop reference for backward-compatible exec()
        self._modal_loop: Optional[QEventLoop] = None
        self._theme_connected: bool = False
        self._theme_manager: Optional[ThemeManager] = None

        self.resize(800, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._setup_ui()
        self._build_menus()
        self._build_toolbar()
        self._connect_signals()
        self._sync_read_only_actions()

        # Keep the instance we connected to: the singleton can be replaced later.
        self._theme_manager = ThemeManager.instance()
        self.code_editor.set_theme(self._theme_manager.is_dark())
        self._theme_manager.theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

        if self.filepath:
            self.load_file(self.filepath)
        else:
            self._update_title()

        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def is_dirty(self) -> bool:
        """Return whether the document has unsaved modifications."""
        return self._is_dirty

    @property
    def encoding(self) -> str:
        """Return the current character encoding name."""
        if hasattr(self, "status_bar"):
            return self.status_bar.current_encoding
        return self._current_encoding

    @encoding.setter
    def encoding(self, enc: str) -> None:
        self._current_encoding = enc
        if hasattr(self, "status_bar"):
            self.status_bar.update_encoding(enc)

    @property
    def eol_format(self) -> str:
        """Return the current EOL format ('LF', 'CRLF', 'CR')."""
        if hasattr(self, "status_bar"):
            return self.status_bar.eol_format
        return self._eol_format

    @eol_format.setter
    def eol_format(self, eol: str) -> None:
        self._eol_format = eol
        if hasattr(self, "status_bar"):
            self.status_bar.update_eol_format(eol)

    # ------------------------------------------------------------------
    # UI Setup
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        """Initialize central widget, code editor, replace bar, and status bar."""
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 0. Notice banner (e.g. read-only archive member), hidden by default
        self._notice_label = QLabel(central_widget)
        self._notice_label.setObjectName("EditorNoticeBanner")
        self._notice_label.setWordWrap(True)
        self._notice_label.setAutoFillBackground(True)
        self._notice_label.setBackgroundRole(QPalette.ColorRole.ToolTipBase)
        self._notice_label.setForegroundRole(QPalette.ColorRole.ToolTipText)
        self._notice_label.setContentsMargins(10, 6, 10, 6)
        self._notice_label.hide()
        layout.addWidget(self._notice_label)

        # 1. Code Editor Widget
        self.code_editor = CodeEditorWidget(self)
        self.code_editor.apply_editor_settings()
        self.text_edit = self.code_editor  # Compatibility alias
        layout.addWidget(self.code_editor, stretch=1)

        # 2. Replace Bar (collapsible / docked below editor)
        self.replace_bar = EditorReplaceBar(self)
        self.replace_bar.hide()
        layout.addWidget(self.replace_bar)

        # 3. Status Bar
        self.status_bar = EditorStatusBar(self)
        layout.addWidget(self.status_bar)

    def _build_menus(self) -> None:
        """Build File, Edit, Search, View, and Help menu bar."""
        menubar = self.menuBar()

        # --- File Menu ---
        self._menu_file = menubar.addMenu(tr("File"))

        self._action_save = QAction(tr("&Save"), self)
        self._action_save.setShortcut(QKeySequence.StandardKey.Save)
        self._action_save.triggered.connect(lambda: self.save_file())
        self._menu_file.addAction(self._action_save)

        self._action_save_as = QAction(tr("Save &As..."), self)
        self._action_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self._action_save_as.triggered.connect(self.save_file_as)
        self._menu_file.addAction(self._action_save_as)

        self._action_reload = QAction(tr("&Reload / Revert"), self)
        self._action_reload.setShortcut(QKeySequence.StandardKey.Refresh)
        self._action_reload.triggered.connect(lambda: self.reload_file())
        self._menu_file.addAction(self._action_reload)

        self._menu_file.addSeparator()

        self._action_close = QAction(tr("&Close"), self)
        self._action_close.setShortcut(QKeySequence.StandardKey.Close)
        self._action_close.triggered.connect(self.close)
        self._menu_file.addAction(self._action_close)

        # --- Edit Menu ---
        self._menu_edit = menubar.addMenu(tr("Edit"))

        self._action_undo = QAction(tr("&Undo"), self)
        self._action_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self._action_undo.triggered.connect(self.code_editor.undo)
        self._menu_edit.addAction(self._action_undo)

        self._action_redo = QAction(tr("&Redo"), self)
        self._action_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self._action_redo.triggered.connect(self.code_editor.redo)
        self._menu_edit.addAction(self._action_redo)

        self._menu_edit.addSeparator()

        self._action_cut = QAction(tr("Cu&t"), self)
        self._action_cut.setShortcut(QKeySequence.StandardKey.Cut)
        self._action_cut.triggered.connect(self.code_editor.cut)
        self._menu_edit.addAction(self._action_cut)

        self._action_copy = QAction(tr("&Copy"), self)
        self._action_copy.setShortcut(QKeySequence.StandardKey.Copy)
        self._action_copy.triggered.connect(self.code_editor.copy)
        self._menu_edit.addAction(self._action_copy)

        self._action_paste = QAction(tr("&Paste"), self)
        self._action_paste.setShortcut(QKeySequence.StandardKey.Paste)
        self._action_paste.triggered.connect(self.code_editor.paste)
        self._menu_edit.addAction(self._action_paste)

        self._action_select_all = QAction(tr("Select &All"), self)
        self._action_select_all.setShortcut(QKeySequence.StandardKey.SelectAll)
        self._action_select_all.triggered.connect(self.code_editor.selectAll)
        self._menu_edit.addAction(self._action_select_all)

        self._menu_edit.addSeparator()

        self._action_indent = QAction(tr("Indent Selection"), self)
        self._action_indent.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        self._action_indent.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._action_indent.triggered.connect(self.indent_selection)
        self._menu_edit.addAction(self._action_indent)
        self.code_editor.addAction(self._action_indent)

        self._action_unindent = QAction(tr("Unindent Selection"), self)
        self._action_unindent.setShortcut(QKeySequence(Qt.Key.Key_Backtab))
        self._action_unindent.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self._action_unindent.triggered.connect(self.unindent_selection)
        self._menu_edit.addAction(self._action_unindent)
        self.code_editor.addAction(self._action_unindent)

        # --- Search Menu ---
        self._menu_search = menubar.addMenu(tr("Search"))

        self._action_find = QAction(tr("&Find..."), self)
        self._action_find.setShortcut(QKeySequence.StandardKey.Find)
        self._action_find.triggered.connect(self.show_find)
        self._menu_search.addAction(self._action_find)

        self._action_replace = QAction(tr("&Replace..."), self)
        self._action_replace.setShortcut(QKeySequence.StandardKey.Replace)
        self._action_replace.triggered.connect(self.show_replace)
        self._menu_search.addAction(self._action_replace)

        self._action_find_next = QAction(tr("Find &Next"), self)
        self._action_find_next.setShortcut(QKeySequence.StandardKey.FindNext)
        self._action_find_next.triggered.connect(lambda: self.perform_find(True))
        self._menu_search.addAction(self._action_find_next)

        self._action_find_prev = QAction(tr("Find &Previous"), self)
        self._action_find_prev.setShortcut(QKeySequence.StandardKey.FindPrevious)
        self._action_find_prev.triggered.connect(lambda: self.perform_find(False))
        self._menu_search.addAction(self._action_find_prev)

        self._menu_search.addSeparator()

        self._action_goto_line = QAction(tr("&Go to Line..."), self)
        self._action_goto_line.setShortcut(QKeySequence("Ctrl+G"))
        self._action_goto_line.triggered.connect(lambda: self.goto_line())
        self._menu_search.addAction(self._action_goto_line)

        # --- View Menu ---
        self._menu_view = menubar.addMenu(tr("View"))

        self._action_wrap = QAction(tr("&Word Wrap"), self)
        self._action_wrap.setCheckable(True)
        self._action_wrap.setChecked(self.code_editor.is_word_wrap_enabled)
        self._action_wrap.setShortcut(QKeySequence("Alt+W"))
        self._action_wrap.triggered.connect(self.toggle_word_wrap)
        self._menu_view.addAction(self._action_wrap)

        self._action_line_nums = QAction(tr("&Line Numbers"), self)
        self._action_line_nums.setCheckable(True)
        self._action_line_nums.setChecked(True)
        self._action_line_nums.setShortcut(QKeySequence("Alt+L"))
        self._action_line_nums.triggered.connect(self.toggle_line_numbers)
        self._menu_view.addAction(self._action_line_nums)

        self._menu_view.addSeparator()

        self._action_zoom_in = QAction(tr("Zoom &In"), self)
        self._action_zoom_in.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self._action_zoom_in.triggered.connect(self.zoom_in)
        self._menu_view.addAction(self._action_zoom_in)

        self._action_zoom_out = QAction(tr("Zoom &Out"), self)
        self._action_zoom_out.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self._action_zoom_out.triggered.connect(self.zoom_out)
        self._menu_view.addAction(self._action_zoom_out)

        self._action_zoom_reset = QAction(tr("&Reset Zoom"), self)
        self._action_zoom_reset.setShortcut(QKeySequence("Ctrl+0"))
        self._action_zoom_reset.triggered.connect(self.zoom_reset)
        self._menu_view.addAction(self._action_zoom_reset)

        # --- Help Menu ---
        self._menu_help = menubar.addMenu(tr("Help"))

        self._action_about = QAction(tr("&About Editor"), self)
        self._action_about.triggered.connect(self._show_about_dialog)
        self._menu_help.addAction(self._action_about)

    def _build_toolbar(self) -> None:
        """Build top quick-action toolbar with squircle icons and dual-shortcut tooltips."""
        self.toolbar = self.addToolBar(tr("Editor"))
        self.toolbar.setObjectName("EditorToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))

        # 1. File actions
        save_text = tr("Save (⌘S)") if sys.platform == "darwin" else tr("Save (Ctrl+S)")
        save_tip = tr("Save file (⌘S)") if sys.platform == "darwin" else tr("Save file (Ctrl+S)")
        self._tb_action_save = QAction(get_app_icon_by_name("document-save", 20), save_text, self)
        self._tb_action_save.setToolTip(enhance_tooltip_with_dual_shortcuts(save_tip))
        self._tb_action_save.triggered.connect(lambda: self.save_file())
        self.toolbar.addAction(self._tb_action_save)

        save_as_text = tr("Save As (⇧⌘S)") if sys.platform == "darwin" else tr("Save As (Ctrl+Shift+S)")
        save_as_tip = tr("Save file as (⇧⌘S)") if sys.platform == "darwin" else tr("Save file as (Ctrl+Shift+S)")
        self._tb_action_save_as = QAction(get_app_icon_by_name("document-save-as", 20), save_as_text, self)
        self._tb_action_save_as.setToolTip(enhance_tooltip_with_dual_shortcuts(save_as_tip))
        self._tb_action_save_as.triggered.connect(self.save_file_as)
        self.toolbar.addAction(self._tb_action_save_as)

        reload_text = tr("Reload (⌘R)") if sys.platform == "darwin" else tr("Reload (Ctrl+R)")
        reload_tip = tr("Reload / revert from disk (⌘R)") if sys.platform == "darwin" else tr("Reload / revert from disk (Ctrl+R)")
        self._tb_action_reload = QAction(get_app_icon_by_name("view-refresh", 20), reload_text, self)
        self._tb_action_reload.setToolTip(enhance_tooltip_with_dual_shortcuts(reload_tip))
        self._tb_action_reload.triggered.connect(lambda: self.reload_file())
        self.toolbar.addAction(self._tb_action_reload)

        self.toolbar.addSeparator()

        # 2. Edit actions
        undo_text = tr("Undo (⌘Z)") if sys.platform == "darwin" else tr("Undo (Ctrl+Z)")
        undo_tip = tr("Undo last edit (⌘Z)") if sys.platform == "darwin" else tr("Undo last edit (Ctrl+Z)")
        self._tb_action_undo = QAction(get_app_icon_by_name("edit-undo", 20), undo_text, self)
        self._tb_action_undo.setToolTip(enhance_tooltip_with_dual_shortcuts(undo_tip))
        self._tb_action_undo.triggered.connect(self.code_editor.undo)
        self.toolbar.addAction(self._tb_action_undo)

        redo_text = tr("Redo (⇧⌘Z)") if sys.platform == "darwin" else tr("Redo (Ctrl+Y)")
        redo_tip = tr("Redo last edit (⇧⌘Z)") if sys.platform == "darwin" else tr("Redo last edit (Ctrl+Y)")
        self._tb_action_redo = QAction(get_app_icon_by_name("edit-redo", 20), redo_text, self)
        self._tb_action_redo.setToolTip(enhance_tooltip_with_dual_shortcuts(redo_tip))
        self._tb_action_redo.triggered.connect(self.code_editor.redo)
        self.toolbar.addAction(self._tb_action_redo)

        self.toolbar.addSeparator()

        # 3. Search actions
        find_text = tr("Find (⌘F)") if sys.platform == "darwin" else tr("Find (Ctrl+F)")
        find_tip = tr("Find text (⌘F)") if sys.platform == "darwin" else tr("Find text (Ctrl+F)")
        self._tb_action_find = QAction(get_app_icon_by_name("edit-find", 20), find_text, self)
        self._tb_action_find.setToolTip(enhance_tooltip_with_dual_shortcuts(find_tip))
        self._tb_action_find.triggered.connect(self.show_find)
        self.toolbar.addAction(self._tb_action_find)

        replace_text = tr("Replace (⌥⌘F)") if sys.platform == "darwin" else tr("Replace (Ctrl+H)")
        replace_tip = tr("Find and replace text (⌥⌘F)") if sys.platform == "darwin" else tr("Find and replace text (Ctrl+H)")
        self._tb_action_replace = QAction(get_app_icon_by_name("editor-replace", 20), replace_text, self)
        self._tb_action_replace.setToolTip(enhance_tooltip_with_dual_shortcuts(replace_tip))
        self._tb_action_replace.triggered.connect(self.show_replace)
        self.toolbar.addAction(self._tb_action_replace)

        self.toolbar.addSeparator()

        # 4. View actions
        wrap_text = tr("Wrap (⌥W)") if sys.platform == "darwin" else tr("Wrap (Alt+W)")
        wrap_tip = tr("Toggle Word Wrap (⌥W)") if sys.platform == "darwin" else tr("Toggle Word Wrap (Alt+W)")
        self._tb_action_wrap = QAction(get_app_icon_by_name("viewer-wrap", 20), wrap_text, self)
        self._tb_action_wrap.setToolTip(enhance_tooltip_with_dual_shortcuts(wrap_tip))
        self._tb_action_wrap.setCheckable(True)
        self._tb_action_wrap.setChecked(self.code_editor.is_word_wrap_enabled)
        self._tb_action_wrap.triggered.connect(self.toggle_word_wrap)
        self.toolbar.addAction(self._tb_action_wrap)

        line_nums_text = tr("Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Line Numbers (Alt+L)")
        line_nums_tip = tr("Toggle Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Toggle Line Numbers (Alt+L)")
        self._tb_action_line_nums = QAction(get_app_icon_by_name("viewer-linenums", 20), line_nums_text, self)
        self._tb_action_line_nums.setToolTip(enhance_tooltip_with_dual_shortcuts(line_nums_tip))
        self._tb_action_line_nums.setCheckable(True)
        self._tb_action_line_nums.setChecked(self.code_editor.line_numbers_visible)
        self._tb_action_line_nums.triggered.connect(self.toggle_line_numbers)
        self.toolbar.addAction(self._tb_action_line_nums)

        self.toolbar.addSeparator()

        # 5. Zoom actions
        zoom_in_text = tr("Zoom In (⌘+)") if sys.platform == "darwin" else tr("Zoom In (Ctrl++)")
        zoom_in_tip = tr("Increase font size (⌘+)") if sys.platform == "darwin" else tr("Increase font size (Ctrl++)")
        self._tb_action_zoom_in = QAction(get_app_icon_by_name("viewer-zoom-in", 20), zoom_in_text, self)
        self._tb_action_zoom_in.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_in_tip))
        self._tb_action_zoom_in.triggered.connect(self.zoom_in)
        self.toolbar.addAction(self._tb_action_zoom_in)

        zoom_out_text = tr("Zoom Out (⌘-)") if sys.platform == "darwin" else tr("Zoom Out (Ctrl+-)")
        zoom_out_tip = tr("Decrease font size (⌘-)") if sys.platform == "darwin" else tr("Decrease font size (Ctrl+-)")
        self._tb_action_zoom_out = QAction(get_app_icon_by_name("viewer-zoom-out", 20), zoom_out_text, self)
        self._tb_action_zoom_out.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_out_tip))
        self._tb_action_zoom_out.triggered.connect(self.zoom_out)
        self.toolbar.addAction(self._tb_action_zoom_out)

        zoom_reset_text = tr("Reset Zoom (⌘0)") if sys.platform == "darwin" else tr("Reset Zoom (Ctrl+0)")
        zoom_reset_tip = tr("Reset font size to default (⌘0)") if sys.platform == "darwin" else tr("Reset font size to default (Ctrl+0)")
        self._tb_action_zoom_reset = QAction(get_app_icon_by_name("editor-zoom-reset", 20), zoom_reset_text, self)
        self._tb_action_zoom_reset.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_reset_tip))
        self._tb_action_zoom_reset.triggered.connect(self.zoom_reset)
        self.toolbar.addAction(self._tb_action_zoom_reset)

        # Hidden buttons collapse into a rightmost dropdown on narrow windows.
        self._toolbar_overflow = OverflowController(self.toolbar)

    def _connect_signals(self) -> None:
        """Connect child widget signals to internal handlers."""
        # Code editor signals
        self.code_editor.cursorPositionChanged.connect(self._on_cursor_position_changed)
        self.code_editor.textChanged.connect(self._on_text_changed)
        self.code_editor.read_only_changed.connect(self._sync_read_only_actions)

        # Replace bar signals
        self.replace_bar.search_text_changed.connect(self._on_search_query_changed)
        self.replace_bar.find_next_requested.connect(lambda: self.perform_find(True))
        self.replace_bar.find_prev_requested.connect(lambda: self.perform_find(False))
        self.replace_bar.replace_requested.connect(self._on_replace_requested)
        self.replace_bar.replace_all_requested.connect(self._on_replace_all_requested)
        self.replace_bar.options_changed.connect(self._on_search_options_changed)
        self.replace_bar.closed.connect(self._on_search_closed)

        # Status bar signals
        self.status_bar.reload_encoding_changed.connect(self._on_reload_encoding_selected)
        self.status_bar.save_encoding_changed.connect(self._on_save_encoding_selected)
        self.status_bar.eol_format_changed.connect(self._on_eol_format_selected)

    # ------------------------------------------------------------------
    # File Operations
    # ------------------------------------------------------------------

    def load_file(self, filepath: str, encoding: str | None = None) -> bool:
        """Load file from disk into the editor buffer with encoding & EOL detection.

        Args:
            filepath: Path to the target file.
            encoding: Optional specific encoding to decode with (e.g. 'UTF-8', 'GBK').

        Returns:
            True if loaded successfully, False otherwise.
        """
        self._is_loading = True
        try:
            abs_path = os.path.abspath(filepath)
            try:
                st = os.stat(abs_path)
            except FileNotFoundError:
                if not os.path.lexists(abs_path):
                    # New non-existent file: start with empty buffer
                    self.filepath = abs_path
                    self.code_editor.setPlainText("")
                    self._current_encoding = "UTF-8"
                    self._eol_format = "LF"
                    self.code_editor.set_language(abs_path)
                    self.status_bar.update_encoding(self._current_encoding)
                    self.status_bar.update_eol_format(self._eol_format)
                    self.status_bar.update_file_size(0)
                    self._set_lossy(False)
                    self._set_dirty(False)
                    self._update_title()
                    return True
                QMessageBox.critical(
                    self,
                    tr("Error"),
                    safe_tr("Could not read file:\n%s", abs_path),
                )
                return False
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    tr("Error"),
                    safe_tr("Could not read file:\n%s", str(exc)),
                )
                return False

            if not stat.S_ISREG(st.st_mode):
                QMessageBox.critical(
                    self,
                    tr("Error"),
                    safe_tr("Skipped special file '%s': not a regular file", abs_path),
                )
                return False

            size = st.st_size
            if size > MAX_EDIT_FILE_SIZE and not self._confirm_large_file(abs_path, size):
                return False

            try:
                if open is io.open and hasattr(os, "O_NONBLOCK"):
                    fd = os.open(abs_path, os.O_RDONLY | os.O_NONBLOCK)
                    try:
                        fst = os.fstat(fd)
                        if not stat.S_ISREG(fst.st_mode):
                            raise OSError(errno.EINVAL, "Not a regular file", abs_path)
                    except BaseException:
                        os.close(fd)
                        raise
                    with os.fdopen(fd, "rb") as fh:
                        raw = fh.read()
                else:
                    with open(abs_path, "rb") as fh:
                        raw = fh.read()
            except OSError as exc:
                QMessageBox.critical(
                    self,
                    tr("Error"),
                    safe_tr("Could not read file:\n%s", str(exc)),
                )
                return False

            # Encoding detection
            enc_name = "UTF-8"
            codec_name = "utf-8"

            if encoding and encoding != "Auto-detect":
                enc_name = format_display_encoding(encoding, preserve_bom=True)
                codec_name = resolve_codec_name(encoding)
            else:
                codec_name, enc_name = detect_text_encoding(raw)

            # Decode the whole file strictly; detection only samples the head
            lossy = False
            try:
                content = raw.decode(codec_name)
            except UnicodeDecodeError:
                content = raw.decode(codec_name, errors="replace")
                lossy = True
            except LookupError as exc:
                QMessageBox.critical(
                    self,
                    tr("Encoding Error"),
                    safe_tr(
                        "Unsupported encoding '%(encoding)s': %(error)s",
                        {"encoding": enc_name, "error": str(exc)},
                    ),
                )
                return False

            # Detect EOL format
            eol = "LF"
            if b"\r\n" in raw:
                eol = "CRLF"
            elif b"\n" in raw:
                eol = "LF"
            elif b"\r" in raw:
                eol = "CR"

            self.filepath = abs_path
            self._current_encoding = enc_name
            self._eol_format = eol

            self.code_editor.setPlainText(content)
            self.code_editor.set_language(abs_path)
            self.status_bar.update_encoding(enc_name)
            self.status_bar.update_eol_format(eol)
            self.status_bar.update_file_size(len(raw))
            self._set_lossy(lossy)
            self._set_dirty(False)
            self._update_title()
            return True
        finally:
            self._is_loading = False

    def save_file(self, filepath: str | None = None) -> bool:
        """Atomically save the current document to disk with selected EOL and encoding.

        Args:
            filepath: Target file path. If None, saves to self.filepath.

        Returns:
            True if saved successfully, False otherwise.
        """
        if self._archive_read_only and (filepath is None or os.path.abspath(filepath) == self.filepath):
            QMessageBox.information(self, tr("Read-Only File"), self._archive_notice_text())
            return False
        if self._lossy_decode:
            QMessageBox.warning(
                self,
                tr("Save Blocked"),
                safe_tr(
                    "'%(name)s' contains bytes that cannot be decoded as %(encoding)s, so saving would "
                    "replace them with '\ufffd' and damage the file.\n\n"
                    "Use Reopen with Encoding to open it with the correct encoding.",
                    {"name": os.path.basename(self.filepath), "encoding": self._current_encoding},
                ),
            )
            return False

        target_path = os.path.abspath(filepath) if filepath else self.filepath
        if not target_path:
            return self.save_file_as()

        # 1. Normalize line endings
        text = self.code_editor.toPlainText()
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")

        cur_eol = self.eol_format
        if cur_eol == "CRLF":
            encoded_text = normalized.replace("\n", "\r\n")
        elif cur_eol == "CR":
            encoded_text = normalized.replace("\n", "\r")
        else:
            encoded_text = normalized

        # 2. Encode to target character set
        cur_enc = self.encoding
        codec_name = resolve_codec_name(cur_enc)
        try:
            raw_data = encoded_text.encode(codec_name)
        except UnicodeEncodeError as exc:
            QMessageBox.critical(
                self,
                tr("Encoding Error"),
                safe_tr(
                    "The document contains characters that cannot be encoded in %(encoding)s:\n%(error)s\n\n"
                    "Please choose a different encoding (such as UTF-8) before saving.",
                    {"encoding": cur_enc, "error": str(exc)},
                ),
            )
            return False
        except LookupError as exc:
            QMessageBox.critical(
                self,
                tr("Encoding Error"),
                safe_tr(
                    "Unsupported encoding '%(encoding)s': %(error)s",
                    {"encoding": self._current_encoding, "error": str(exc)},
                ),
            )
            return False

        # 3. Atomic safe write via tempfile in same directory
        # If target_path is a symlink, write to the real canonical target to preserve the symlink
        actual_target = os.path.realpath(target_path) if os.path.islink(target_path) else target_path
        target_dir = os.path.dirname(actual_target) or "."

        orig_mode: int | None = None
        try:
            if os.path.exists(actual_target):
                orig_mode = os.stat(actual_target).st_mode & 0o777
        except OSError:  # Mode is optional; the saved file keeps default permissions.
            pass

        tmp_path: str | None = None
        try:
            os.makedirs(target_dir, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=target_dir,
                delete=False,
                prefix=".tmp_atb_edit_",
                mode="wb",
            ) as tmp:
                tmp_path = tmp.name
                tmp.write(raw_data)
                tmp.flush()
                os.fsync(tmp.fileno())

            # Preserve original permissions (e.g. +x for executables/scripts)
            if orig_mode is not None:
                try:
                    os.chmod(tmp_path, orig_mode)
                except OSError:  # metadata/preallocation is best-effort; the data itself was written
                    pass
            else:
                try:
                    current_umask = os.umask(0)
                    os.umask(current_umask)
                    os.chmod(tmp_path, 0o666 & ~current_umask)
                except OSError:  # metadata/preallocation is best-effort; the data itself was written
                    pass

            os.replace(tmp_path, actual_target)
        except BaseException as exc:
            # Clean up temp file if present, whatever the failure was
            if tmp_path is not None and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            if not isinstance(exc, OSError):
                raise
            QMessageBox.critical(
                self,
                tr("Save Error"),
                safe_tr(
                    "Could not save file '%(path)s':\n%(error)s",
                    {"path": target_path, "error": str(exc)},
                ),
            )
            return False

        # 4. Update window and status bar states
        self.filepath = target_path
        self.code_editor.set_language(target_path)
        self._set_dirty(False)
        self.status_bar.update_file_size(len(raw_data))
        self._update_title()
        self.file_saved.emit(target_path)
        return True

    def save_file_as(self) -> bool:
        """Prompt user for a new file destination, then perform atomic save.

        Returns:
            True if saved, False if cancelled or failed.
        """
        initial_dir = os.path.dirname(self.filepath) if self.filepath else real_home()
        new_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save As"),
            initial_dir,
            tr("All Files (*)"),
        )
        if not new_path:
            return False

        return self.save_file(new_path)

    def reload_file(self, encoding: str | None = None) -> bool:
        """Reload file from disk, prompting if there are unsaved modifications.

        Args:
            encoding: Optional encoding to reload with.

        Returns:
            True if reloaded, False if cancelled or failed.
        """
        previous = self._current_encoding
        if self._is_dirty:
            res = QMessageBox.question(
                self,
                tr("Reload File"),
                tr("Discard unsaved changes and reload file from disk?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                self.status_bar.update_encoding(previous)
                return False

        if self.load_file(self.filepath, encoding=encoding):
            return True
        # The buffer still holds the old text, so keep saving it with the old encoding
        self._current_encoding = previous
        self.status_bar.update_encoding(previous)
        return False

    def _confirm_large_file(self, path: str, size: int) -> bool:
        """Ask before loading a file above MAX_EDIT_FILE_SIZE on the GUI thread."""
        res = QMessageBox.question(
            self,
            tr("Large File"),
            safe_tr(
                "'%(name)s' is %(size).1f MB. Opening it in the editor may take a long time "
                "and use a lot of memory.\n\nOpen it anyway?",
                {"name": os.path.basename(path), "size": size / (1024 * 1024)},
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return res == QMessageBox.StandardButton.Yes

    def _set_lossy(self, lossy: bool) -> None:
        """Lock the buffer read-only while it holds a lossy decode of the file."""
        self._lossy_decode = lossy
        read_only = lossy or self._archive_read_only
        self.code_editor.setReadOnly(read_only)
        self._sync_read_only_actions(read_only)

    def set_archive_read_only(self) -> None:
        """Show a temp copy of an archive member read-only, with a banner saying how to edit it."""
        self._archive_read_only = True
        self.code_editor.setReadOnly(True)
        self._sync_read_only_actions(True)
        self._notice_label.setText(self._archive_notice_text())
        self._notice_label.show()

    @staticmethod
    def _archive_notice_text() -> str:
        return tr(
            "This file is inside an archive and opens read-only. "
            "To edit it, extract it to a folder first (Alt+F9)."
        )

    def _sync_read_only_actions(self, read_only: bool | None = None) -> None:
        """Enable/disable edit and replace actions according to read-only state."""
        is_ro = self.code_editor.isReadOnly() if read_only is None else bool(read_only)
        editable = not is_ro
        for attr in (
            "_action_undo",
            "_action_redo",
            "_action_cut",
            "_action_paste",
            "_action_indent",
            "_action_unindent",
            "_action_replace",
            "_tb_action_undo",
            "_tb_action_redo",
            "_tb_action_replace",
        ):
            action = getattr(self, attr, None)
            if action is not None:
                action.setEnabled(editable)

        if hasattr(self, "replace_bar"):
            self.replace_bar.replace_btn.setEnabled(editable)
            self.replace_bar.replace_all_btn.setEnabled(editable)
            self.replace_bar.replace_input.setEnabled(editable)
            if not editable and self.replace_bar.is_replace_visible:
                self.replace_bar.replace_widget.hide()

    def indent_selection(self) -> None:
        """Indent selected lines if the editor is writable."""
        if self.code_editor.isReadOnly():
            return
        self.code_editor.indent_selection()

    def unindent_selection(self) -> None:
        """Unindent selected lines if the editor is writable."""
        if self.code_editor.isReadOnly():
            return
        self.code_editor.unindent_selection()

    # ------------------------------------------------------------------
    # Search, Replace & Navigation
    # ------------------------------------------------------------------

    def _populate_search_from_cursor(self) -> None:
        """If find_word_at_cursor is enabled, populate search input with current word or selection."""
        if not getattr(self.code_editor, "_find_word_at_cursor", True):
            return
        cursor = self.code_editor.textCursor()
        if cursor.hasSelection():
            text = cursor.selectedText().replace("\u2029", " ").strip()
        else:
            c = QTextCursor(cursor)
            c.select(QTextCursor.SelectionType.WordUnderCursor)
            text = c.selectedText().strip()
        if text:
            self.replace_bar.search_input.setText(text)
            self.replace_bar.search_input.selectAll()

    def show_find(self) -> None:
        """Open the search bar in Find mode."""
        self._populate_search_from_cursor()
        self.replace_bar.show_find()
        self._update_search_matches()

    def show_replace(self) -> None:
        """Open the search bar in Replace mode (falls back to Find when read-only)."""
        if self.code_editor.isReadOnly():
            self.show_find()
            return
        self._populate_search_from_cursor()
        self.replace_bar.show_replace()
        self._update_search_matches()

    def _on_search_query_changed(self, text: str) -> None:
        """Handle search input text change."""
        self._update_search_matches()

    def _on_search_options_changed(
        self,
        case_sensitive: bool,
        whole_word: bool,
        is_regex: bool,
    ) -> None:
        """Handle toggle of case sensitivity, whole word, or regex options."""
        self._update_search_matches()

    def _update_search_matches(self, move_cursor: bool = True) -> None:
        """Re-scan the document for all occurrences matching search options."""
        self._search_matches_stale = False
        if move_cursor:
            self._edited_since_last_find = False
        query = self.replace_bar.search_text
        if not query:
            self._search_matches.clear()
            self._search_match_objs.clear()
            self._current_match_index = -1
            self.replace_bar.set_match_info(0, 0)
            self._update_extra_selections()
            return

        doc_text = self.code_editor.toPlainText()
        case_sensitive = self.replace_bar.case_sensitive
        whole_word = self.replace_bar.whole_word
        is_regex = self.replace_bar.is_regex

        matches: list[tuple[int, int]] = []
        raw_matches: list[re.Match[str]] = []
        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            if is_regex:
                pattern = r"\b(?:" + query + r")\b" if whole_word else query
            else:
                escaped = re.escape(query)
                pattern = r"\b" + escaped + r"\b" if whole_word else escaped

            regex = re.compile(pattern, flags)
            raw_matches = list(regex.finditer(doc_text))
            if raw_matches:
                if any(ord(c) > 0xFFFF for c in doc_text):
                    mapping = [0] * (len(doc_text) + 1)
                    u16 = 0
                    for i, ch in enumerate(doc_text):
                        mapping[i] = u16
                        u16 += 2 if ord(ch) > 0xFFFF else 1
                    mapping[len(doc_text)] = u16
                    matches = [(mapping[m.start()], mapping[m.end()] - mapping[m.start()]) for m in raw_matches]
                else:
                    matches = [(m.start(), m.end() - m.start()) for m in raw_matches]
        except re.error:
            matches = []
            raw_matches = []

        self._search_matches = matches
        self._search_match_objs = raw_matches
        total_count = len(matches)

        if total_count == 0:
            self._current_match_index = -1
            self.replace_bar.set_match_info(0, 0)
        else:
            # Pick match closest to or at current cursor position
            current_pos = self.code_editor.textCursor().selectionStart()
            idx = 0
            for i, (start, _length) in enumerate(matches):
                if start >= current_pos:
                    idx = i
                    break
            self._current_match_index = idx
            self.replace_bar.set_match_info(self._current_match_index + 1, total_count)
            if move_cursor:
                self._highlight_and_scroll_to_current_match()

        self._update_extra_selections()

    def perform_find(self, forward: bool = True) -> bool:
        """Navigate to the next or previous search match.

        Args:
            forward: True for next match, False for previous match.

        Returns:
            True if a match was selected, False otherwise.
        """
        edited = self._edited_since_last_find
        if not self._search_matches or self._search_matches_stale or edited:
            current_pos = self.code_editor.textCursor().selectionStart()
            self._update_search_matches(move_cursor=False)
            self._edited_since_last_find = False
            total = len(self._search_matches)
            if total == 0:
                return False
            if edited:
                if forward:
                    idx = 0
                    for i, (start, _length) in enumerate(self._search_matches):
                        if start >= current_pos:
                            idx = i
                            break
                    self._current_match_index = idx
                else:
                    idx = total - 1
                    for i in range(total - 1, -1, -1):
                        if self._search_matches[i][0] <= current_pos:
                            idx = i
                            break
                    self._current_match_index = idx
                self.replace_bar.set_match_info(self._current_match_index + 1, total)
                self._highlight_and_scroll_to_current_match()
                self._update_extra_selections()
                return True

        total = len(self._search_matches)
        if total == 0:
            return False

        if forward:
            self._current_match_index = (self._current_match_index + 1) % total
        else:
            self._current_match_index = (self._current_match_index - 1 + total) % total

        self.replace_bar.set_match_info(self._current_match_index + 1, total)
        self._highlight_and_scroll_to_current_match()
        self._update_extra_selections()
        return True

    def _does_text_match_query(self, candidate: str, match_index: int | None = None) -> bool:
        query = self.replace_bar.search_text
        if not query:
            return False
        if (
            match_index is not None
            and 0 <= match_index < len(self._search_match_objs)
            and not self._search_matches_stale
        ):
            m_obj = self._search_match_objs[match_index]
            if m_obj.string == self.code_editor.toPlainText() and m_obj.group(0) == candidate:
                return True
            return False
        if self.replace_bar.is_regex:
            try:
                flags = 0 if self.replace_bar.case_sensitive else re.IGNORECASE
                pattern = r"\b(?:" + query + r")\b" if self.replace_bar.whole_word else query
                return re.fullmatch(pattern, candidate, flags) is not None
            except re.error:
                return False
        if self.replace_bar.case_sensitive:
            return candidate == query
        return candidate.lower() == query.lower()

    def perform_replace(self) -> bool:
        """Replace the current match and advance to the next match.

        Returns:
            True if replaced, False otherwise.
        """
        if self.code_editor.isReadOnly():
            return False
        if self._search_matches_stale:
            self._update_search_matches(move_cursor=False)

        if not self._search_matches or self._current_match_index < 0:
            if not self.perform_find(True):
                return False

        if not (0 <= self._current_match_index < len(self._search_matches)):
            return False

        start, length = self._search_matches[self._current_match_index]
        cursor = self.code_editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        matched_str = cursor.selectedText().replace("\u2029", "\n")

        if not self._does_text_match_query(matched_str, match_index=self._current_match_index):
            self._update_search_matches(move_cursor=True)
            if not (0 <= self._current_match_index < len(self._search_matches)):
                return False
            start, length = self._search_matches[self._current_match_index]
            cursor = self.code_editor.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            matched_str = cursor.selectedText().replace("\u2029", "\n")
            if not self._does_text_match_query(matched_str, match_index=self._current_match_index):
                return False

        replace_text = self.replace_bar.replace_text

        if self.replace_bar.is_regex:
            m_obj = (
                self._search_match_objs[self._current_match_index]
                if 0 <= self._current_match_index < len(self._search_match_objs)
                else None
            )
            try:
                if m_obj is not None and m_obj.group(0) == matched_str:
                    replacement = m_obj.expand(replace_text)
                else:
                    flags = 0 if self.replace_bar.case_sensitive else re.IGNORECASE
                    pattern = self.replace_bar.search_text
                    if self.replace_bar.whole_word:
                        pattern = r"\b(?:" + pattern + r")\b"
                    regex = re.compile(pattern, flags)
                    m = regex.match(matched_str)
                    replacement = m.expand(replace_text) if m else replace_text
            except re.error:
                replacement = replace_text
        else:
            replacement = replace_text

        self._in_replace = True
        cursor.beginEditBlock()
        try:
            cursor.insertText(replacement)
        finally:
            cursor.endEditBlock()
            self._in_replace = False

        self.code_editor.setTextCursor(cursor)
        self._update_search_matches()
        return True

    def perform_replace_all(self) -> int:
        """Replace all search occurrences across the document in a single undo block.

        Returns:
            Number of occurrences replaced.
        """
        if self.code_editor.isReadOnly():
            return 0
        query = self.replace_bar.search_text
        if not query:
            return 0

        doc_text = self.code_editor.toPlainText()
        case_sensitive = self.replace_bar.case_sensitive
        whole_word = self.replace_bar.whole_word
        is_regex = self.replace_bar.is_regex
        replace_text = self.replace_bar.replace_text

        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            if is_regex:
                pattern = r"\b(?:" + query + r")\b" if whole_word else query
            else:
                escaped = re.escape(query)
                pattern = r"\b" + escaped + r"\b" if whole_word else escaped
            regex = re.compile(pattern, flags)
            matches = list(regex.finditer(doc_text))
        except re.error:
            return 0

        if not matches:
            return 0

        self._in_replace = True
        cursor = QTextCursor(self.code_editor.document())
        cursor.beginEditBlock()
        count = 0
        try:
            if any(ord(c) > 0xFFFF for c in doc_text):
                mapping = [0] * (len(doc_text) + 1)
                u16 = 0
                for i, ch in enumerate(doc_text):
                    mapping[i] = u16
                    u16 += 2 if ord(ch) > 0xFFFF else 1
                mapping[len(doc_text)] = u16
                utf16_matches = [(mapping[m.start()], mapping[m.end()], m) for m in matches]
            else:
                utf16_matches = [(m.start(), m.end(), m) for m in matches]

            # Replace from last match to first to maintain offset validity
            for u16_start, u16_end, m in reversed(utf16_matches):
                cursor.setPosition(u16_start)
                cursor.setPosition(u16_end, QTextCursor.MoveMode.KeepAnchor)
                if is_regex:
                    try:
                        repl = m.expand(replace_text)
                    except re.error:
                        repl = replace_text
                else:
                    repl = replace_text
                cursor.insertText(repl)
                count += 1
        finally:
            cursor.endEditBlock()
            self._in_replace = False

        self._update_search_matches()
        return count

    def _on_replace_requested(self, search_text: str, replace_text: str) -> None:
        """Slot for replace request from replace bar."""
        self.perform_replace()

    def _on_replace_all_requested(self, search_text: str, replace_text: str) -> None:
        """Slot for replace-all request from replace bar."""
        self.perform_replace_all()

    def _highlight_and_scroll_to_current_match(self) -> None:
        """Move cursor to current search match and center viewport."""
        if 0 <= self._current_match_index < len(self._search_matches):
            start, length = self._search_matches[self._current_match_index]
            cursor = self.code_editor.textCursor()
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            self.code_editor.setTextCursor(cursor)
            self.code_editor.centerCursor()

    def _update_extra_selections(self) -> None:
        """Update editor extra selections with line highlight and search match markers."""
        extra_selections: list[QTextEdit.ExtraSelection] = []
        palette = self.code_editor.palette()
        base_bg = palette.color(self.code_editor.backgroundRole())
        is_dark = self.code_editor.highlighter.is_dark or ThemeManager.instance().is_dark() or base_bg.lightness() < 128

        # 1. Current line highlight
        current_line_sel = QTextEdit.ExtraSelection()
        line_color = QColor(48, 56, 70) if is_dark else QColor(235, 243, 255)
        current_line_sel.format.setBackground(line_color)
        current_line_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        current_line_sel.cursor = self.code_editor.textCursor()
        current_line_sel.cursor.clearSelection()
        extra_selections.append(current_line_sel)

        # 2. Search match highlights
        if self._search_matches:
            match_color = QColor(180, 140, 20, 140) if is_dark else QColor(255, 235, 59, 150)
            active_color = QColor(255, 179, 0, 220) if is_dark else QColor(255, 152, 0, 200)

            for i, (start, length) in enumerate(self._search_matches):
                sel = QTextEdit.ExtraSelection()
                sel.format.setBackground(
                    active_color if i == self._current_match_index else match_color
                )
                c = self.code_editor.textCursor()
                c.setPosition(start)
                c.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
                sel.cursor = c
                extra_selections.append(sel)

        self.code_editor.setExtraSelections(extra_selections)

    def _on_search_closed(self) -> None:
        """Handle search bar close event."""
        self._search_matches.clear()
        self._current_match_index = -1
        self._update_extra_selections()
        self.code_editor.setFocus()

    # ------------------------------------------------------------------
    # View & Navigation Actions
    # ------------------------------------------------------------------

    def toggle_word_wrap(self) -> None:
        """Toggle word wrap on the code editor."""
        self.code_editor.toggle_word_wrap(not self.code_editor.is_word_wrap_enabled)
        self._action_wrap.setChecked(self.code_editor.is_word_wrap_enabled)
        if hasattr(self, "_tb_action_wrap"):
            self._tb_action_wrap.setChecked(self.code_editor.is_word_wrap_enabled)

    def toggle_line_numbers(self, enabled: bool | None = None) -> None:
        """Toggle line numbers gutter on the code editor."""
        if enabled is None:
            visible = not self.code_editor.line_numbers_visible
        else:
            visible = enabled
        self.code_editor.toggle_line_numbers(visible)
        self._action_line_nums.setChecked(visible)
        if hasattr(self, "_tb_action_line_nums"):
            self._tb_action_line_nums.setChecked(visible)

    def zoom_in(self) -> None:
        """Increase editor font size."""
        self.code_editor.zoom_in()

    def zoom_out(self) -> None:
        """Decrease editor font size."""
        self.code_editor.zoom_out()

    def zoom_reset(self) -> None:
        """Reset editor font size to default."""
        self.code_editor.zoom_reset()

    def goto_line(self, line_num: int | None = None) -> None:
        """Move cursor to specified line number, prompting with dialog if not provided."""
        total_lines = max(1, self.code_editor.document().blockCount())
        current_line = self.code_editor.textCursor().blockNumber() + 1

        if line_num is None:
            val, ok = QInputDialog.getInt(
                self,
                tr("Go to Line"),
                safe_tr("Line number (1-%d):", total_lines),
                current_line,
                1,
                total_lines,
            )
            if not ok:
                return
            line_num = val

        block = self.code_editor.document().findBlockByLineNumber(line_num - 1)
        if block.isValid():
            cursor = self.code_editor.textCursor()
            cursor.setPosition(block.position())
            self.code_editor.setTextCursor(cursor)
            self.code_editor.centerCursor()

    # ------------------------------------------------------------------
    # Status & Event Handlers
    # ------------------------------------------------------------------

    def mark_unsaved(self) -> None:
        """Keep the document marked unsaved (e.g. its upload back to a network VFS failed)."""
        self._set_dirty(True)

    def _set_dirty(self, is_dirty: bool) -> None:
        """Update dirty modification flag and UI indicators."""
        self._is_dirty = is_dirty
        self.status_bar.set_dirty(is_dirty)
        self._update_title()

    def _update_title(self) -> None:
        """Update window title based on file basename and dirty state."""
        base = os.path.basename(self.filepath) if self.filepath else tr("Untitled")
        star = "*" if self._is_dirty else ""
        title = safe_tr("Edit - %s%s", base, star)
        if self._lossy_decode:
            title = safe_tr("%s [read-only: undecodable bytes]", title)
        self.setWindowTitle(title)

    def _on_text_changed(self) -> None:
        """Handle text modifications in the editor buffer."""
        if self._is_loading:
            return
        if not self._is_dirty:
            self._set_dirty(True)
        if not getattr(self, "_in_replace", False):
            self._search_matches_stale = True
            self._edited_since_last_find = True
            if (
                self.replace_bar.isVisible()
                and self.replace_bar.search_text
                and self.code_editor.document().characterCount() <= 20000
            ):
                self._update_search_matches(move_cursor=False)

    def _on_cursor_position_changed(self) -> None:
        """Update cursor position, selection stats, and line highlights in status bar."""
        cursor = self.code_editor.textCursor()
        line = cursor.blockNumber() + 1
        col = cursor.positionInBlock() + 1
        total_lines = self.code_editor.document().blockCount()
        self.status_bar.update_position(line, col, total_lines)

        char_count = abs(cursor.selectionEnd() - cursor.selectionStart())
        byte_count = len(cursor.selectedText().encode("utf-8", errors="replace")) if char_count > 0 else 0
        self.status_bar.update_selection(char_count, byte_count)

        self._update_extra_selections()

    def _on_reload_encoding_selected(self, encoding_name: str) -> None:
        """Handle user selection of reopen encoding from status bar menu."""
        self.reload_file(encoding=encoding_name)

    def _on_save_encoding_selected(self, encoding_name: str) -> None:
        """Handle user selection of save encoding from status bar menu."""
        changed = encoding_name != self._current_encoding
        self._current_encoding = encoding_name
        if changed and not self._is_loading:
            self._set_dirty(True)

    def _on_eol_format_selected(self, eol_code: str) -> None:
        """Handle user selection of EOL format from status bar menu."""
        changed = eol_code != self._eol_format
        self._eol_format = eol_code
        if changed and not self._is_loading:
            self._set_dirty(True)

    def _show_about_dialog(self) -> None:
        """Show about editor dialog information."""
        QMessageBox.information(
            self,
            tr("About Editor"),
            tr("ATBCmder Text & Code Editor (F4)\nBuilt with PySide6 & Pygments syntax engine."),
        )

    # ------------------------------------------------------------------
    # Modal Compatibility & Lifecycle
    # ------------------------------------------------------------------

    def exec(self) -> int:
        """Compatibility method for modal execution.

        Runs a local QEventLoop so callers expecting modal QDialog behavior
        block until this window closes.
        """
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.show()
        loop = QEventLoop(self)
        self._modal_loop = loop
        loop.exec()
        return 1

    def showEvent(self, event: QShowEvent) -> None:
        """Ensure code editor acquires focus and blinking cursor upon window display."""
        super().showEvent(event)
        self.code_editor.setFocus()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Intercept window close to protect against losing unsaved changes."""
        if self._is_dirty:
            base = os.path.basename(self.filepath) if self.filepath else tr("Untitled")
            res = QMessageBox.warning(
                self,
                tr("Unsaved Changes"),
                safe_tr("File '%s' has unsaved changes.\nDo you want to save them before closing?", base),
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if res == QMessageBox.StandardButton.Save:
                if not self.save_file():
                    event.ignore()
                    return
                event.accept()
            elif res == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
                return
        else:
            event.accept()

        if event.isAccepted():
            self._disconnect_listeners()
            if self._modal_loop and self._modal_loop.isRunning():
                self._modal_loop.quit()
            if hasattr(self, "code_editor") and self.code_editor is not None:
                self.code_editor.blockSignals(True)
                self.code_editor.clear()
            self.closed.emit()
            self.deleteLater()

    def _on_theme_changed(self, _theme: str | None = None) -> None:
        """Update code editor syntax highlighting and selection colors for the active theme."""
        if hasattr(self, "code_editor") and self.code_editor is not None:
            self.code_editor.set_theme(ThemeManager.instance().is_dark())
            self._update_extra_selections()

    def _disconnect_listeners(self) -> None:
        """Unsubscribe i18n and theme listeners idempotently."""
        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            try:
                self._unsubscribe_i18n()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                _log.debug("Failed to unsubscribe i18n listener: %s", exc)
            self._unsubscribe_i18n = None
        manager = getattr(self, "_theme_manager", None)
        if getattr(self, "_theme_connected", False) and manager is not None:
            if shiboken6.isValid(manager):
                try:
                    manager.theme_changed.disconnect(self._on_theme_changed)
                except (RuntimeError, TypeError) as exc:
                    _log.debug("Failed to disconnect theme listener: %s", exc)
            self._theme_connected = False
            self._theme_manager = None

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._on_theme_changed()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self._disconnect_listeners()
        return super().event(event)

    def keyPressEvent(self, event: Any) -> None:
        """Dispatch window key events (Esc to close search bar or window)."""
        if event.key() == Qt.Key.Key_Escape:
            if self.replace_bar.isVisible():
                self.replace_bar.close_bar()
                event.accept()
                return
            self.close()
            event.accept()
            return

        super().keyPressEvent(event)

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Update all user-facing strings across menus, toolbar, replace bar, and status bar."""
        if getattr(self, "_toolbar_overflow", None) is not None:
            self._toolbar_overflow.retranslate_ui()
        self._update_title()
        if self._archive_read_only:
            self._notice_label.setText(self._archive_notice_text())

        # Menus
        self._menu_file.setTitle(tr("File"))
        self._action_save.setText(tr("&Save"))
        self._action_save_as.setText(tr("Save &As..."))
        self._action_reload.setText(tr("&Reload / Revert"))
        self._action_close.setText(tr("&Close"))

        self._menu_edit.setTitle(tr("Edit"))
        self._action_undo.setText(tr("&Undo"))
        self._action_redo.setText(tr("&Redo"))
        self._action_cut.setText(tr("Cu&t"))
        self._action_copy.setText(tr("&Copy"))
        self._action_paste.setText(tr("&Paste"))
        self._action_select_all.setText(tr("Select &All"))
        self._action_indent.setText(tr("Indent Selection"))
        self._action_unindent.setText(tr("Unindent Selection"))

        self._menu_search.setTitle(tr("Search"))
        self._action_find.setText(tr("&Find..."))
        self._action_replace.setText(tr("&Replace..."))
        self._action_find_next.setText(tr("Find &Next"))
        self._action_find_prev.setText(tr("Find &Previous"))
        self._action_goto_line.setText(tr("&Go to Line..."))

        self._menu_view.setTitle(tr("View"))
        self._action_wrap.setText(tr("&Word Wrap"))
        self._action_line_nums.setText(tr("&Line Numbers"))
        self._action_zoom_in.setText(tr("Zoom &In"))
        self._action_zoom_out.setText(tr("Zoom &Out"))
        self._action_zoom_reset.setText(tr("&Reset Zoom"))

        self._menu_help.setTitle(tr("Help"))
        self._action_about.setText(tr("&About Editor"))

        # Toolbar
        self.toolbar.setWindowTitle(tr("Editor"))
        if hasattr(self, "_tb_action_save"):
            save_text = tr("Save (⌘S)") if sys.platform == "darwin" else tr("Save (Ctrl+S)")
            save_tip = tr("Save file (⌘S)") if sys.platform == "darwin" else tr("Save file (Ctrl+S)")
            self._tb_action_save.setText(save_text)
            self._tb_action_save.setIcon(get_app_icon_by_name("document-save", 20))
            self._tb_action_save.setToolTip(enhance_tooltip_with_dual_shortcuts(save_tip))

            save_as_text = tr("Save As (⇧⌘S)") if sys.platform == "darwin" else tr("Save As (Ctrl+Shift+S)")
            save_as_tip = tr("Save file as (⇧⌘S)") if sys.platform == "darwin" else tr("Save file as (Ctrl+Shift+S)")
            self._tb_action_save_as.setText(save_as_text)
            self._tb_action_save_as.setIcon(get_app_icon_by_name("document-save-as", 20))
            self._tb_action_save_as.setToolTip(enhance_tooltip_with_dual_shortcuts(save_as_tip))

            reload_text = tr("Reload (⌘R)") if sys.platform == "darwin" else tr("Reload (Ctrl+R)")
            reload_tip = tr("Reload / revert from disk (⌘R)") if sys.platform == "darwin" else tr("Reload / revert from disk (Ctrl+R)")
            self._tb_action_reload.setText(reload_text)
            self._tb_action_reload.setIcon(get_app_icon_by_name("view-refresh", 20))
            self._tb_action_reload.setToolTip(enhance_tooltip_with_dual_shortcuts(reload_tip))

            undo_text = tr("Undo (⌘Z)") if sys.platform == "darwin" else tr("Undo (Ctrl+Z)")
            undo_tip = tr("Undo last edit (⌘Z)") if sys.platform == "darwin" else tr("Undo last edit (Ctrl+Z)")
            self._tb_action_undo.setText(undo_text)
            self._tb_action_undo.setIcon(get_app_icon_by_name("edit-undo", 20))
            self._tb_action_undo.setToolTip(enhance_tooltip_with_dual_shortcuts(undo_tip))

            redo_text = tr("Redo (⇧⌘Z)") if sys.platform == "darwin" else tr("Redo (Ctrl+Y)")
            redo_tip = tr("Redo last edit (⇧⌘Z)") if sys.platform == "darwin" else tr("Redo last edit (Ctrl+Y)")
            self._tb_action_redo.setText(redo_text)
            self._tb_action_redo.setIcon(get_app_icon_by_name("edit-redo", 20))
            self._tb_action_redo.setToolTip(enhance_tooltip_with_dual_shortcuts(redo_tip))

            find_text = tr("Find (⌘F)") if sys.platform == "darwin" else tr("Find (Ctrl+F)")
            find_tip = tr("Find text (⌘F)") if sys.platform == "darwin" else tr("Find text (Ctrl+F)")
            self._tb_action_find.setText(find_text)
            self._tb_action_find.setIcon(get_app_icon_by_name("edit-find", 20))
            self._tb_action_find.setToolTip(enhance_tooltip_with_dual_shortcuts(find_tip))

            replace_text = tr("Replace (⌥⌘F)") if sys.platform == "darwin" else tr("Replace (Ctrl+H)")
            replace_tip = tr("Find and replace text (⌥⌘F)") if sys.platform == "darwin" else tr("Find and replace text (Ctrl+H)")
            self._tb_action_replace.setText(replace_text)
            self._tb_action_replace.setIcon(get_app_icon_by_name("editor-replace", 20))
            self._tb_action_replace.setToolTip(enhance_tooltip_with_dual_shortcuts(replace_tip))

            wrap_text = tr("Wrap (⌥W)") if sys.platform == "darwin" else tr("Wrap (Alt+W)")
            wrap_tip = tr("Toggle Word Wrap (⌥W)") if sys.platform == "darwin" else tr("Toggle Word Wrap (Alt+W)")
            self._tb_action_wrap.setText(wrap_text)
            self._tb_action_wrap.setIcon(get_app_icon_by_name("viewer-wrap", 20))
            self._tb_action_wrap.setToolTip(enhance_tooltip_with_dual_shortcuts(wrap_tip))

            line_nums_text = tr("Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Line Numbers (Alt+L)")
            line_nums_tip = tr("Toggle Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Toggle Line Numbers (Alt+L)")
            self._tb_action_line_nums.setText(line_nums_text)
            self._tb_action_line_nums.setIcon(get_app_icon_by_name("viewer-linenums", 20))
            self._tb_action_line_nums.setToolTip(enhance_tooltip_with_dual_shortcuts(line_nums_tip))

            zoom_in_text = tr("Zoom In (⌘+)") if sys.platform == "darwin" else tr("Zoom In (Ctrl++)")
            zoom_in_tip = tr("Increase font size (⌘+)") if sys.platform == "darwin" else tr("Increase font size (Ctrl++)")
            self._tb_action_zoom_in.setText(zoom_in_text)
            self._tb_action_zoom_in.setIcon(get_app_icon_by_name("viewer-zoom-in", 20))
            self._tb_action_zoom_in.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_in_tip))

            zoom_out_text = tr("Zoom Out (⌘-)") if sys.platform == "darwin" else tr("Zoom Out (Ctrl+-)")
            zoom_out_tip = tr("Decrease font size (⌘-)") if sys.platform == "darwin" else tr("Decrease font size (Ctrl+-)")
            self._tb_action_zoom_out.setText(zoom_out_text)
            self._tb_action_zoom_out.setIcon(get_app_icon_by_name("viewer-zoom-out", 20))
            self._tb_action_zoom_out.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_out_tip))

            zoom_reset_text = tr("Reset Zoom (⌘0)") if sys.platform == "darwin" else tr("Reset Zoom (Ctrl+0)")
            zoom_reset_tip = tr("Reset font size to default (⌘0)") if sys.platform == "darwin" else tr("Reset font size to default (Ctrl+0)")
            self._tb_action_zoom_reset.setText(zoom_reset_text)
            self._tb_action_zoom_reset.setIcon(get_app_icon_by_name("editor-zoom-reset", 20))
            self._tb_action_zoom_reset.setToolTip(enhance_tooltip_with_dual_shortcuts(zoom_reset_tip))

        # Child components
        self.replace_bar.retranslate_ui()
        self.status_bar.retranslate_ui()
