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

import codecs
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
from PySide6.QtCore import QEvent, QEventLoop, QSize, Qt, QTimer, Signal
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

from ...core.differ import TextDiffer
from ...core.i18n import on_language_changed, safe_tr, tr
from ...core.theme_manager import ThemeManager
from ...core.theme_metrics import insets
from ...utils.encoding_utils import (
    ENCODING_CODEC_MAP,  # noqa: F401  re-exported for callers of the editor module
    detect_text_encoding,
    format_display_encoding,
    resolve_codec_name,
)
from ...utils.atomic_write import atomic_write_bytes
from ...utils.path_utils import real_home
from ...utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..diff_viewer import DiffViewerDialog
from ..utils import get_app_icon_by_name
from ..overflow_toolbar import OverflowController
from ..window_geometry import restore_window_geometry, save_window_geometry
from .code_editor import CodeEditorWidget
from .file_watcher_banner import ExternalChangeBanner, ExternalFileWatcher
from .replace_bar import EditorReplaceBar
from .status_bar import EditorStatusBar

_log = logging.getLogger(__name__)

# Files larger than this prompt before being loaded on the GUI thread
MAX_EDIT_FILE_SIZE = 32 * 1024 * 1024
# Maximum search ExtraSelections painted at once to keep huge files responsive
MAX_SEARCH_HIGHLIGHTS = 2000


_UTF16_32_BOMS: tuple[bytes, ...] = (
    codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE,
)


def _is_explicit_utf16_32(codec_name: str) -> bool:
    """True for endian-specific UTF-16/32 codecs, which neither strip nor write a BOM."""
    return codec_name.lower().replace("_", "-") in ("utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be")


def _utf16_len(text: str) -> int:
    """Return the Qt UTF-16 code-unit length of *text*."""
    if text.isascii() or not any(ord(c) > 0xFFFF for c in text):
        return len(text)
    return sum(2 if ord(c) > 0xFFFF else 1 for c in text)


def _u16_to_cp_range(doc_text: str, u16_start: int, u16_end: int) -> tuple[int, int]:
    """Convert Qt UTF-16 offsets ``(u16_start, u16_end)`` into Python codepoint indices."""
    n = len(doc_text)
    if u16_start <= 0 and u16_end <= 0:
        return 0, 0
    if doc_text.isascii() or not any(ord(c) > 0xFFFF for c in doc_text):
        s = max(0, min(n, u16_start))
        e = max(s, min(n, u16_end))
        return s, e

    cp_start = 0
    cp_end = n
    found_start = u16_start <= 0
    u16 = 0
    for i, ch in enumerate(doc_text):
        if not found_start and u16 >= u16_start:
            cp_start = i
            found_start = True
        if u16 >= u16_end:
            cp_end = i
            break
        u16 += 2 if ord(ch) > 0xFFFF else 1
    else:
        if not found_start:
            cp_start = n
        cp_end = n
    return cp_start, max(cp_start, cp_end)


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
        # Encoding/EOL as last loaded or saved; differing from it makes the buffer dirty.
        self._saved_format: tuple[str, str] = (self._current_encoding, self._eol_format)
        self._force_dirty: bool = False
        # True when a UTF-16/UTF-32 file had a BOM; it is kept out of the text and re-added on save.
        self._has_bom: bool = False
        # True when the file had bytes the chosen codec could not decode; the buffer is
        # then read-only and saving is refused, so the replacement characters never
        # overwrite the original bytes.
        self._lossy_decode: bool = False
        # True for a temp copy of an archive member: edits cannot be written back.
        self._archive_read_only: bool = False
        # True when user manually toggled Read-Only mode.
        self._user_read_only: bool = False
        # Manual syntax language override (None means auto-detect from filename).
        self._language_override: str | None = None

        # Search state
        self._search_matches: list[tuple[int, int]] = []
        self._search_match_objs: list[re.Match[str]] = []
        self._current_match_index: int = -1
        self._search_matches_stale: bool = False
        self._edited_since_last_find: bool = False
        self._in_replace: bool = False
        self._search_selection_bounds: tuple[int, int] | None = None

        # Debounce timer for re-scanning matches on live document edits
        self._doc_search_debounce_timer = QTimer(self)
        self._doc_search_debounce_timer.setSingleShot(True)
        self._doc_search_debounce_timer.setInterval(EditorReplaceBar.SEARCH_DEBOUNCE_MS)
        self._doc_search_debounce_timer.timeout.connect(self._on_doc_search_debounce_timeout)

        # External file watcher & temp diff file tracking
        self._file_watcher = ExternalFileWatcher(self)
        self._diff_temp_files: set[str] = set()
        self._diff_dialogs: list[DiffViewerDialog] = []

        # Modal event loop reference for backward-compatible exec()
        self._modal_loop: Optional[QEventLoop] = None
        self._theme_connected: bool = False
        self._theme_manager: Optional[ThemeManager] = None

        self.resize(800, 600)
        restore_window_geometry(self, "editor")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._setup_ui()
        self._build_menus()
        self._build_toolbar()
        self._connect_signals()
        self.status_bar.update_indent(self.code_editor.use_spaces, self.code_editor.tab_size)
        self.status_bar.update_language("text", is_auto=True)
        self._sync_read_only_actions()

        # Keep the instance we connected to: the singleton can be replaced later.
        self._theme_manager = ThemeManager.instance()
        self.code_editor.set_theme(self._theme_manager.is_dark())
        self._theme_manager.theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

        if self.filepath:
            self.load_file(self.filepath)
        else:
            self.setWindowFilePath("")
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
        self._notice_label.setContentsMargins(*insets("md", "sm"))
        self._notice_label.hide()
        layout.addWidget(self._notice_label)

        # 0b. Non-blocking external-change notification banner, hidden by default
        self.external_change_banner = ExternalChangeBanner(central_widget)
        layout.addWidget(self.external_change_banner)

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

        self._action_diff_unsaved = QAction(tr("&Diff Unsaved Changes..."), self)
        self._action_diff_unsaved.setShortcut(QKeySequence("Alt+D"))
        self._action_diff_unsaved.triggered.connect(lambda: self.diff_unsaved_changes())
        self._menu_file.addAction(self._action_diff_unsaved)

        self._menu_file.addSeparator()

        self._action_read_only = QAction(tr("Read-&Only Mode"), self)
        self._action_read_only.setCheckable(True)
        self._action_read_only.setChecked(False)
        self._action_read_only.setShortcut(QKeySequence("Alt+Shift+R"))
        self._action_read_only.triggered.connect(lambda checked=False: self.toggle_read_only(checked))
        self._menu_file.addAction(self._action_read_only)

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

        # No Tab/Shift+Tab shortcuts here: an action would swallow Tab before
        # CodeEditorWidget.keyPressEvent, which inserts a tab mid-line and only
        # indents whole lines when several are selected.
        self._action_indent = QAction(tr("Indent Selection"), self)
        self._action_indent.triggered.connect(self.indent_selection)
        self._menu_edit.addAction(self._action_indent)

        self._action_unindent = QAction(tr("Unindent Selection"), self)
        self._action_unindent.triggered.connect(self.unindent_selection)
        self._menu_edit.addAction(self._action_unindent)

        self._menu_edit.addSeparator()

        self._action_duplicate_line = QAction(tr("&Duplicate Line"), self)
        self._action_duplicate_line.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self._action_duplicate_line.triggered.connect(self.duplicate_lines)
        self._menu_edit.addAction(self._action_duplicate_line)

        self._action_move_line_up = QAction(tr("Move Line &Up"), self)
        self._action_move_line_up.setShortcut(QKeySequence("Alt+Up"))
        self._action_move_line_up.triggered.connect(self.move_lines_up)
        self._menu_edit.addAction(self._action_move_line_up)

        self._action_move_line_down = QAction(tr("Move Line Do&wn"), self)
        self._action_move_line_down.setShortcut(QKeySequence("Alt+Down"))
        self._action_move_line_down.triggered.connect(self.move_lines_down)
        self._menu_edit.addAction(self._action_move_line_down)

        self._action_toggle_comment = QAction(tr("Toggle &Comment"), self)
        self._action_toggle_comment.setShortcut(QKeySequence("Ctrl+/"))
        self._action_toggle_comment.triggered.connect(self.toggle_comment)
        self._menu_edit.addAction(self._action_toggle_comment)

        self._action_sort_lines = QAction(tr("&Sort Lines"), self)
        self._action_sort_lines.triggered.connect(self.sort_lines)
        self._menu_edit.addAction(self._action_sort_lines)

        self._action_trim_trailing_ws = QAction(tr("Trim Trailing &Whitespace"), self)
        self._action_trim_trailing_ws.triggered.connect(self.trim_trailing_whitespace)
        self._menu_edit.addAction(self._action_trim_trailing_ws)

        # --- Search Menu ---
        self._menu_search = menubar.addMenu(tr("Search"))

        self._action_find = QAction(tr("&Find..."), self)
        self._action_find.setShortcut(QKeySequence.StandardKey.Find)
        self._action_find.triggered.connect(self.show_find)
        self._menu_search.addAction(self._action_find)

        self._action_replace = QAction(tr("&Replace..."), self)
        if sys.platform == "darwin":
            # StandardKey.Replace is unbound on macOS; ⇧⌘H avoids ⌘H (Hide App).
            self._action_replace.setShortcut(QKeySequence("Ctrl+Shift+H"))
        else:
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
        if sys.platform == "darwin":
            # Qt's "Ctrl" is ⌘ and "Meta" is ⌃ on macOS; ⌘G stays Find Next.
            self._action_goto_line.setShortcuts([QKeySequence("Meta+G"), QKeySequence("Ctrl+L")])
        else:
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

        self._action_show_whitespace = QAction(tr("Show &Whitespace and EOL"), self)
        self._action_show_whitespace.setCheckable(True)
        self._action_show_whitespace.setChecked(self.code_editor.show_whitespace)
        self._action_show_whitespace.setShortcut(QKeySequence("Alt+Shift+W"))
        self._action_show_whitespace.triggered.connect(
            lambda checked=False: self.toggle_whitespace(checked)
        )
        self._menu_view.addAction(self._action_show_whitespace)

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

    # (menu action attribute, icon name) per toolbar group. The toolbar shows the
    # menu's own QActions, so enabled/checked state can never drift apart.
    _TOOLBAR_GROUPS: tuple[tuple[tuple[str, str], ...], ...] = (
        (("_action_save", "document-save"), ("_action_save_as", "document-save-as"),
         ("_action_reload", "view-refresh"), ("_action_diff_unsaved", "view-exchange")),
        (("_action_undo", "edit-undo"), ("_action_redo", "edit-redo")),
        (("_action_find", "edit-find"), ("_action_replace", "editor-replace")),
        (("_action_wrap", "viewer-wrap"), ("_action_line_nums", "viewer-linenums")),
        (("_action_zoom_in", "viewer-zoom-in"), ("_action_zoom_out", "viewer-zoom-out"),
         ("_action_zoom_reset", "editor-zoom-reset")),
    )

    def _build_toolbar(self) -> None:
        """Build the quick-action toolbar from the menu actions, with dual-shortcut tooltips."""
        self.toolbar = self.addToolBar(tr("Editor"))
        self.toolbar.setObjectName("EditorToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))

        for index, group in enumerate(self._TOOLBAR_GROUPS):
            if index:
                self.toolbar.addSeparator()
            for attr, icon_name in group:
                action: QAction = getattr(self, attr)
                action.setIcon(get_app_icon_by_name(icon_name, 20))
                self.toolbar.addAction(action)
                setattr(self, "_tb" + attr, action)  # kept for callers and tests
        self._apply_toolbar_tooltips()

        # Hidden buttons collapse into a rightmost dropdown on narrow windows.
        self._toolbar_overflow = OverflowController(self.toolbar)

    def _apply_toolbar_tooltips(self) -> None:
        mac = sys.platform == "darwin"
        tips = {
            "_action_save": tr("Save file (⌘S)") if mac else tr("Save file (Ctrl+S)"),
            "_action_save_as": tr("Save file as (⇧⌘S)") if mac else tr("Save file as (Ctrl+Shift+S)"),
            "_action_reload": tr("Reload / revert from disk (⌘R)") if mac else tr("Reload / revert from disk (Ctrl+R)"),
            "_action_diff_unsaved": tr("Diff unsaved changes against disk (⌥D)") if mac else tr("Diff unsaved changes against disk (Alt+D)"),
            "_action_undo": tr("Undo last edit (⌘Z)") if mac else tr("Undo last edit (Ctrl+Z)"),
            "_action_redo": tr("Redo last edit (⇧⌘Z)") if mac else tr("Redo last edit (Ctrl+Y)"),
            "_action_find": tr("Find text (⌘F)") if mac else tr("Find text (Ctrl+F)"),
            "_action_replace": tr("Find and replace text (⇧⌘H)") if mac else tr("Find and replace text (Ctrl+H)"),
            "_action_wrap": tr("Toggle Word Wrap (⌥W)") if mac else tr("Toggle Word Wrap (Alt+W)"),
            "_action_line_nums": tr("Toggle Line Numbers (⌥L)") if mac else tr("Toggle Line Numbers (Alt+L)"),
            "_action_zoom_in": tr("Increase font size (⌘+)") if mac else tr("Increase font size (Ctrl++)"),
            "_action_zoom_out": tr("Decrease font size (⌘-)") if mac else tr("Decrease font size (Ctrl+-)"),
            "_action_zoom_reset": tr("Reset font size to default (⌘0)") if mac else tr("Reset font size to default (Ctrl+0)"),
        }
        for attr, tip in tips.items():
            getattr(self, attr).setToolTip(enhance_tooltip_with_dual_shortcuts(tip))

    def _connect_signals(self) -> None:
        """Connect child widget signals to internal handlers."""
        # Code editor signals
        self.code_editor.cursorPositionChanged.connect(self._on_cursor_position_changed)
        self.code_editor.textChanged.connect(self._on_text_changed)
        self.code_editor.read_only_changed.connect(self._sync_read_only_actions)
        self.code_editor.document().modificationChanged.connect(self._on_modification_changed)
        self.code_editor.undoAvailable.connect(self._sync_edit_availability)
        self.code_editor.redoAvailable.connect(self._sync_edit_availability)
        self.code_editor.copyAvailable.connect(self._sync_edit_availability)

        # Replace bar signals
        self.replace_bar.search_query_debounced.connect(self._on_search_query_changed)
        self.replace_bar.find_next_requested.connect(lambda: self.perform_find(True))
        self.replace_bar.find_prev_requested.connect(lambda: self.perform_find(False))
        self.replace_bar.replace_requested.connect(self._on_replace_requested)
        self.replace_bar.replace_all_requested.connect(self._on_replace_all_requested)
        self.replace_bar.options_changed.connect(self._on_search_options_changed)
        self.replace_bar.in_selection_changed.connect(self._on_in_selection_toggled)
        self.replace_bar.closed.connect(self._on_search_closed)

        # Status bar signals
        self.status_bar.reload_encoding_changed.connect(self._on_reload_encoding_selected)
        self.status_bar.save_encoding_changed.connect(self._on_save_encoding_selected)
        self.status_bar.eol_format_changed.connect(self._on_eol_format_selected)
        self.status_bar.language_changed.connect(self._on_language_selected)
        self.status_bar.indent_changed.connect(self._on_indent_settings_changed)

        # External file watcher and banner signals
        self._file_watcher.external_modified.connect(self._on_external_file_modified)
        self._file_watcher.external_deleted.connect(self._on_external_file_deleted)
        self.external_change_banner.reload_requested.connect(self._on_banner_reload)
        self.external_change_banner.diff_requested.connect(self._on_banner_diff)
        self.external_change_banner.ignore_requested.connect(self._on_banner_ignore)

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
                    self._language_override = None
                    self.code_editor.setPlainText("")
                    self._current_encoding = "UTF-8"
                    self._eol_format = "LF"
                    self.code_editor.set_language(abs_path)
                    self.status_bar.update_language(
                        self.code_editor.highlighter.current_language, is_auto=True
                    )
                    self.status_bar.update_encoding(self._current_encoding)
                    self.status_bar.update_eol_format(self._eol_format)
                    self.status_bar.update_file_size(0)
                    self._set_lossy(False)
                    self._set_dirty(False)
                    self.setWindowFilePath(abs_path)
                    self.external_change_banner.dismiss()
                    self._file_watcher.watch(abs_path)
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

            # An endian-specific UTF-16/32 codec keeps the BOM as U+FEFF: keep it out
            # of the editable text and write it back on save.
            has_bom = _is_explicit_utf16_32(codec_name) and raw.startswith(_UTF16_32_BOMS)
            if has_bom and content.startswith("\ufeff"):
                content = content[1:]

            # Detect EOL on the decoded text: raw bytes miss UTF-16/32 line breaks
            eol = "LF"
            if "\r\n" in content:
                eol = "CRLF"
            elif "\n" in content:
                eol = "LF"
            elif "\r" in content:
                eol = "CR"

            self.filepath = abs_path
            self._language_override = None
            self._current_encoding = enc_name
            self._eol_format = eol
            self._has_bom = has_bom

            self.code_editor.setPlainText(content)
            self.code_editor.set_language(abs_path)
            self.status_bar.update_language(
                self.code_editor.highlighter.current_language, is_auto=True
            )
            self.status_bar.update_encoding(enc_name)
            self.status_bar.update_eol_format(eol)
            self.status_bar.update_file_size(len(raw))
            self._set_lossy(lossy)
            self._set_dirty(False)
            self.setWindowFilePath(abs_path)
            self.external_change_banner.dismiss()
            self._file_watcher.watch(abs_path)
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
            if self._has_bom and _is_explicit_utf16_32(codec_name):
                raw_data = "\ufeff".encode(codec_name) + raw_data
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

        # 3. Atomic write: never truncates the old file, keeps a symlink and the
        # permission bits, and refuses read-only files instead of replacing them.
        self._file_watcher.begin_self_save()
        wrote_ok = False
        try:
            atomic_write_bytes(target_path, raw_data)
            wrote_ok = True
        except PermissionError:
            QMessageBox.critical(
                self,
                tr("Save Error"),
                safe_tr(
                    "'%s' is read-only or you do not have permission to change it.\n\n"
                    "Use Save As to save a copy somewhere else.",
                    os.path.basename(target_path),
                ),
            )
            return False
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Save Error"),
                safe_tr(
                    "Could not save file '%(path)s':\n%(error)s",
                    {"path": target_path, "error": str(exc)},
                ),
            )
            return False
        finally:
            self._file_watcher.end_self_save(target_path, saved=wrote_ok)

        # 4. Update window and status bar states
        self.filepath = target_path
        if self._language_override is None:
            self.code_editor.set_language(target_path)
            self.status_bar.update_language(
                self.code_editor.highlighter.current_language, is_auto=True
            )
        self.setWindowFilePath(target_path)
        self.external_change_banner.dismiss()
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
        read_only = lossy or self._archive_read_only or self._user_read_only
        self.code_editor.setReadOnly(read_only)
        self._sync_read_only_actions(read_only)

    def set_archive_read_only(self) -> None:
        """Show a temp copy of an archive member read-only, with a banner saying how to edit it."""
        self._archive_read_only = True
        self.code_editor.setReadOnly(True)
        self._sync_read_only_actions(True)
        self._notice_label.setText(self._archive_notice_text())
        self._notice_label.show()

    def toggle_read_only(self, enabled: bool | None = None) -> bool:
        """Toggle or explicitly set user Read-Only mode (respecting forced read-only states)."""
        forced_ro = self._archive_read_only or self._lossy_decode
        if forced_ro:
            self.code_editor.setReadOnly(True)
            self._sync_read_only_actions(True)
            return True

        target = (not self.code_editor.isReadOnly()) if enabled is None else bool(enabled)
        self._user_read_only = target
        self.code_editor.setReadOnly(target)
        self._sync_read_only_actions(target)
        return self.code_editor.isReadOnly()

    # ------------------------------------------------------------------
    # External File Watcher & Unsaved Diff
    # ------------------------------------------------------------------

    def _on_external_file_modified(self, _filepath: str) -> None:
        """Show the non-blocking banner when the open file changes externally."""
        self.external_change_banner.show_modified()

    def _on_external_file_deleted(self, _filepath: str) -> None:
        """Show the non-blocking deleted banner when the open file disappears on disk."""
        self.external_change_banner.show_deleted()

    def _on_banner_reload(self) -> None:
        """Reload file from disk when user clicks Reload in the external-change banner."""
        if not self.filepath or not os.path.isfile(self.filepath):
            return
        if self.reload_file():
            self.external_change_banner.dismiss()

    def _on_banner_diff(self) -> None:
        """Open DiffViewerDialog comparing the current buffer against the modified disk file."""
        self.diff_unsaved_changes()

    def _on_banner_ignore(self) -> None:
        """Dismiss the external-change banner and acknowledge current disk state."""
        self.external_change_banner.dismiss()
        self._file_watcher.acknowledge_current_state()

    def _encode_buffer_bytes(self) -> bytes:
        """Encode current editor buffer using selected EOL and encoding (UTF-8 fallback)."""
        text = self.code_editor.toPlainText()
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        cur_eol = self.eol_format
        if cur_eol == "CRLF":
            encoded_text = normalized.replace("\n", "\r\n")
        elif cur_eol == "CR":
            encoded_text = normalized.replace("\n", "\r")
        else:
            encoded_text = normalized

        codec_name = resolve_codec_name(self.encoding)
        try:
            raw = encoded_text.encode(codec_name)
            if self._has_bom and _is_explicit_utf16_32(codec_name):
                raw = "\ufeff".encode(codec_name) + raw
            return raw
        except (UnicodeEncodeError, LookupError):
            return encoded_text.encode("utf-8", errors="replace")

    def _remove_diff_temp_file(self, path: str) -> None:
        self._diff_temp_files.discard(path)
        try:
            os.unlink(path)
        except OSError:  # best-effort temp file cleanup; file may already be removed
            pass

    def _cleanup_diff_temp_files(self) -> None:
        for path in list(self._diff_temp_files):
            self._remove_diff_temp_file(path)

    def diff_unsaved_changes(self) -> DiffViewerDialog | None:
        """Compare the current editor buffer against the file on disk in DiffViewerDialog."""
        if not self.filepath:
            QMessageBox.information(
                self,
                tr("Diff Unsaved Changes"),
                tr("This document has not been saved to disk yet."),
            )
            return None

        if not os.path.isfile(self.filepath):
            QMessageBox.information(
                self,
                tr("Diff Unsaved Changes"),
                safe_tr("The file '%s' no longer exists on disk.", os.path.basename(self.filepath)),
            )
            return None

        raw_buffer = self._encode_buffer_bytes()
        _, ext = os.path.splitext(self.filepath)
        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(
                prefix="atbcmder_unsaved_",
                suffix=ext or ".txt",
                delete=False,
            ) as fh:
                fh.write(raw_buffer)
                tmp_path = fh.name
        except OSError as exc:
            QMessageBox.critical(
                self,
                tr("Diff Unsaved Changes"),
                safe_tr("Could not prepare diff preview:\n%s", str(exc)),
            )
            return None

        try:
            diff_result = TextDiffer().diff_files(self.filepath, tmp_path)
        except Exception as exc:
            self._remove_diff_temp_file(tmp_path)
            QMessageBox.critical(
                self,
                tr("Diff Unsaved Changes"),
                safe_tr("Could not prepare diff preview:\n%s", str(exc)),
            )
            return None
        if not diff_result.hunks:
            self._remove_diff_temp_file(tmp_path)
            QMessageBox.information(
                self,
                tr("Diff Unsaved Changes"),
                tr("No differences between the editor buffer and the file on disk."),
            )
            return None

        self._diff_temp_files.add(tmp_path)
        dlg = DiffViewerDialog(self.filepath, tmp_path, self)
        dlg._editor_right.setReadOnly(True)
        dlg._lbl_left.setText(safe_tr("%s (On Disk)", self.filepath))
        dlg._lbl_right.setText(safe_tr("%s (Unsaved Buffer)", os.path.basename(self.filepath)))
        dlg.finished.connect(lambda _res=0, p=tmp_path: self._remove_diff_temp_file(p))
        dlg.destroyed.connect(lambda _obj=None, p=tmp_path: self._remove_diff_temp_file(p))
        self._diff_dialogs = [d for d in self._diff_dialogs if shiboken6.isValid(d)]
        self._diff_dialogs.append(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    @staticmethod
    def _archive_notice_text() -> str:
        return tr(
            "This file is inside an archive and opens read-only. "
            "To edit it, extract it to a folder first (Alt+F9)."
        )

    def _sync_edit_availability(self, *_args: object) -> None:
        """Enable Undo/Redo/Cut/Copy only when the editor can act on them."""
        if not hasattr(self, "_action_undo"):
            return
        doc = self.code_editor.document()
        editable = not self.code_editor.isReadOnly()
        has_selection = self.code_editor.textCursor().hasSelection()
        self._action_undo.setEnabled(editable and doc.isUndoAvailable())
        self._action_redo.setEnabled(editable and doc.isRedoAvailable())
        self._action_cut.setEnabled(editable and has_selection)
        self._action_copy.setEnabled(has_selection)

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
            "_action_duplicate_line",
            "_action_move_line_up",
            "_action_move_line_down",
            "_action_toggle_comment",
            "_action_sort_lines",
            "_action_trim_trailing_ws",
            "_action_replace",
            "_tb_action_undo",
            "_tb_action_redo",
            "_tb_action_replace",
        ):
            action = getattr(self, attr, None)
            if action is not None:
                action.setEnabled(editable)

        ro_action = getattr(self, "_action_read_only", None)
        if ro_action is not None:
            forced_ro = self._archive_read_only or self._lossy_decode
            ro_action.setChecked(is_ro)
            ro_action.setEnabled(not forced_ro)

        if hasattr(self, "status_bar"):
            self.status_bar.set_read_only(is_ro)

        if hasattr(self, "replace_bar"):
            self.replace_bar.replace_btn.setEnabled(editable)
            self.replace_bar.replace_all_btn.setEnabled(editable)
            self.replace_bar.replace_input.setEnabled(editable)
            if not editable and self.replace_bar.is_replace_visible:
                self.replace_bar.replace_widget.hide()

        self._sync_edit_availability()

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

    def duplicate_lines(self) -> bool:
        """Duplicate the current line or selected lines."""
        if self.code_editor.isReadOnly():
            return False
        return self.code_editor.duplicate_lines()

    def move_lines_up(self) -> bool:
        """Move the current line or selected lines up by one line."""
        if self.code_editor.isReadOnly():
            return False
        return self.code_editor.move_lines_up()

    def move_lines_down(self) -> bool:
        """Move the current line or selected lines down by one line."""
        if self.code_editor.isReadOnly():
            return False
        return self.code_editor.move_lines_down()

    def toggle_comment(self) -> bool:
        """Toggle language-aware line comments on the current line or selection."""
        if self.code_editor.isReadOnly():
            return False
        lang = self._language_override or self.code_editor.highlighter.current_language
        return self.code_editor.toggle_comment(language=lang, filepath=self.filepath)

    def sort_lines(self) -> bool:
        """Sort selected lines, or all lines when nothing is selected."""
        if self.code_editor.isReadOnly():
            return False
        return self.code_editor.sort_lines()

    def trim_trailing_whitespace(self) -> bool:
        """Strip trailing spaces/tabs from selected lines or the document."""
        if self.code_editor.isReadOnly():
            return False
        return self.code_editor.trim_trailing_whitespace()

    # ------------------------------------------------------------------
    # Search, Replace & Navigation
    # ------------------------------------------------------------------

    def _populate_search_from_cursor(self) -> None:
        """If find_word_at_cursor is enabled, populate search input with current word or single-line selection."""
        if not getattr(self.code_editor, "_find_word_at_cursor", True):
            return
        cursor = self.code_editor.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText()
            if "\u2029" in selected:
                # Multi-line selection: keep it available for Find in Selection instead of
                # stuffing multiple lines into the single-line search input.
                return
            text = selected.strip()
        else:
            c = QTextCursor(cursor)
            c.select(QTextCursor.SelectionType.WordUnderCursor)
            text = c.selectedText().strip()
        if text:
            self.replace_bar.search_input.setText(text)
            self.replace_bar.search_input.selectAll()

    def show_find(self) -> None:
        """Open the search bar in Find mode."""
        cursor = self.code_editor.textCursor()
        has_multiline_sel = cursor.hasSelection() and ("\u2029" in cursor.selectedText())
        self._populate_search_from_cursor()
        self.replace_bar.show_find()
        self._update_search_matches(move_cursor=not has_multiline_sel)

    def show_replace(self) -> None:
        """Open the search bar in Replace mode (falls back to Find when read-only)."""
        if self.code_editor.isReadOnly():
            self.show_find()
            return
        cursor = self.code_editor.textCursor()
        has_multiline_sel = cursor.hasSelection() and ("\u2029" in cursor.selectedText())
        self._populate_search_from_cursor()
        self.replace_bar.show_replace()
        self._update_search_matches(move_cursor=not has_multiline_sel)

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

    def _on_in_selection_toggled(self, enabled: bool) -> None:
        """Capture or clear selection bounds for Find in Selection mode."""
        if enabled:
            cursor = self.code_editor.textCursor()
            if cursor.hasSelection():
                self._search_selection_bounds = (cursor.selectionStart(), cursor.selectionEnd())
            else:
                self._search_selection_bounds = None
        else:
            self._search_selection_bounds = None
        self._update_search_matches(move_cursor=enabled)

    def _on_doc_search_debounce_timeout(self) -> None:
        """Re-scan search matches after live editor typing settles."""
        if self.replace_bar.isVisible() and self.replace_bar.search_text:
            self._update_search_matches(move_cursor=False)

    def _update_search_matches(self, move_cursor: bool = True) -> None:
        """Re-scan the document (or captured selection) for all occurrences matching search options."""
        self._doc_search_debounce_timer.stop()
        self.replace_bar._search_debounce_timer.stop()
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
        in_selection = self.replace_bar.in_selection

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
            if in_selection:
                if self._search_selection_bounds is not None:
                    sel_s, sel_e = self._search_selection_bounds
                    cp_start, cp_end = _u16_to_cp_range(doc_text, sel_s, sel_e)
                    raw_matches = list(regex.finditer(doc_text, cp_start, cp_end))
                else:
                    raw_matches = []
            else:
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
        except re.error as exc:
            matches = []
            raw_matches = []
            pattern_error = str(exc)
        else:
            pattern_error = ""

        self._search_matches = matches
        self._search_match_objs = raw_matches
        total_count = len(matches)

        if total_count == 0:
            self._current_match_index = -1
            self.replace_bar.set_match_info(0, 0)
            self.replace_bar.set_pattern_error(pattern_error)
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
        self.replace_bar.flush_pending_search()
        self._doc_search_debounce_timer.stop()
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
        self.replace_bar.flush_pending_search()
        self._doc_search_debounce_timer.stop()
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

        if self.replace_bar.in_selection and self._search_selection_bounds is not None:
            sel_s, sel_e = self._search_selection_bounds
            delta = _utf16_len(replacement) - length
            self._search_selection_bounds = (sel_s, max(sel_s, sel_e + delta))

        self.code_editor.setTextCursor(cursor)
        self._update_search_matches()
        return True

    def perform_replace_all(self) -> int:
        """Replace all search occurrences across the document (or selection) in a single undo block.

        Returns:
            Number of occurrences replaced.
        """
        if self.code_editor.isReadOnly():
            return 0
        self.replace_bar.flush_pending_search()
        self._doc_search_debounce_timer.stop()
        query = self.replace_bar.search_text
        if not query:
            return 0

        doc_text = self.code_editor.toPlainText()
        case_sensitive = self.replace_bar.case_sensitive
        whole_word = self.replace_bar.whole_word
        is_regex = self.replace_bar.is_regex
        in_selection = self.replace_bar.in_selection
        replace_text = self.replace_bar.replace_text

        try:
            flags = 0 if case_sensitive else re.IGNORECASE
            if is_regex:
                pattern = r"\b(?:" + query + r")\b" if whole_word else query
            else:
                escaped = re.escape(query)
                pattern = r"\b" + escaped + r"\b" if whole_word else escaped
            regex = re.compile(pattern, flags)
            if in_selection:
                if self._search_selection_bounds is not None:
                    sel_s, sel_e = self._search_selection_bounds
                    cp_start, cp_end = _u16_to_cp_range(doc_text, sel_s, sel_e)
                    matches = list(regex.finditer(doc_text, cp_start, cp_end))
                else:
                    matches = []
            else:
                matches = list(regex.finditer(doc_text))
        except re.error:
            return 0

        if not matches:
            return 0

        self._in_replace = True
        cursor = QTextCursor(self.code_editor.document())
        cursor.beginEditBlock()
        count = 0
        total_u16_delta = 0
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
                total_u16_delta += _utf16_len(repl) - (u16_end - u16_start)
                count += 1
        finally:
            cursor.endEditBlock()
            self._in_replace = False

        if in_selection and self._search_selection_bounds is not None:
            sel_s, sel_e = self._search_selection_bounds
            self._search_selection_bounds = (sel_s, max(sel_s, sel_e + total_u16_delta))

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
        """Update editor extra selections with line, bracket, selection-scope, and search highlights."""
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

        # 2. Matching bracket highlight
        extra_selections.extend(self.code_editor.bracket_match_selections())

        # 3. Find-in-Selection scope highlight
        if self.replace_bar.in_selection and self._search_selection_bounds is not None:
            sel_s, sel_e = self._search_selection_bounds
            doc_max = max(0, self.code_editor.document().characterCount() - 1)
            clamped_s = max(0, min(doc_max, sel_s))
            clamped_e = max(clamped_s, min(doc_max, sel_e))
            if clamped_e > clamped_s:
                scope_sel = QTextEdit.ExtraSelection()
                scope_color = QColor(70, 110, 160, 55) if is_dark else QColor(191, 219, 254, 90)
                scope_sel.format.setBackground(scope_color)
                sc = QTextCursor(self.code_editor.document())
                sc.setPosition(clamped_s)
                sc.setPosition(clamped_e, QTextCursor.MoveMode.KeepAnchor)
                scope_sel.cursor = sc
                extra_selections.append(scope_sel)

        # 4. Search match highlights (capped to avoid painting freezes on huge files)
        if self._search_matches:
            match_color = QColor(180, 140, 20, 140) if is_dark else QColor(255, 235, 59, 150)
            active_color = QColor(255, 179, 0, 220) if is_dark else QColor(255, 152, 0, 200)

            limit = min(len(self._search_matches), MAX_SEARCH_HIGHLIGHTS)
            indices = list(range(limit))
            if (
                0 <= self._current_match_index < len(self._search_matches)
                and self._current_match_index >= limit
            ):
                indices.append(self._current_match_index)

            for i in indices:
                start, length = self._search_matches[i]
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
        self._doc_search_debounce_timer.stop()
        self._search_matches.clear()
        self._current_match_index = -1
        self._search_selection_bounds = None
        if self.replace_bar.in_selection:
            self.replace_bar.in_selection_checkbox.blockSignals(True)
            try:
                self.replace_bar.in_selection = False
            finally:
                self.replace_bar.in_selection_checkbox.blockSignals(False)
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

    def toggle_whitespace(self, enabled: bool | None = None) -> bool:
        """Toggle visible whitespace and EOL markers on the code editor."""
        visible = self.code_editor.toggle_whitespace(enabled)
        self._action_show_whitespace.setChecked(visible)
        return visible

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
        """Mark the buffer saved (``False``: new baseline) or force it unsaved (``True``)."""
        if is_dirty:
            self._force_dirty = True
        else:
            self._force_dirty = False
            self._saved_format = (self._current_encoding, self._eol_format)
            self._resetting_modified = True
            try:
                self.code_editor.document().setModified(False)
            finally:
                self._resetting_modified = False
        self._refresh_dirty()

    def _on_modification_changed(self, modified: bool) -> None:
        doc = self.code_editor.document()
        if (
            not modified
            and not self._is_loading
            and not getattr(self, "_resetting_modified", False)
            and not doc.isUndoAvailable()
            and not doc.isRedoAvailable()
        ):
            # setPlainText() from outside a load: Qt clears the flag and the undo
            # history, but the text no longer matches the file.
            doc.setModified(True)
            return
        self._refresh_dirty()

    def _refresh_dirty(self) -> None:
        """Dirty = text differs from the saved state (undo back clears it), or encoding/EOL changed."""
        is_dirty = (
            getattr(self, "_force_dirty", False)
            or self.code_editor.document().isModified()
            or (self._current_encoding, self._eol_format) != getattr(self, "_saved_format", None)
        )
        self._is_dirty = is_dirty
        self.status_bar.set_dirty(is_dirty)
        self._update_title()

    def _update_title(self) -> None:
        """Update window title and macOS modified indicator based on basename and dirty state."""
        base = os.path.basename(self.filepath) if self.filepath else tr("Untitled")
        placeholder = "[*]" if self._is_dirty else ""
        title = safe_tr("Edit - %s%s", base, placeholder)
        if self._lossy_decode:
            title = safe_tr("%s [read-only: undecodable bytes]", title)
        if self._is_dirty:
            self.setWindowTitle(title)
            self.setWindowModified(True)
        else:
            self.setWindowModified(False)
            self.setWindowTitle(title)

    def _on_text_changed(self) -> None:
        """Handle text modifications in the editor buffer."""
        if self._is_loading:
            return
        if not getattr(self, "_in_replace", False):
            self._search_matches_stale = True
            self._edited_since_last_find = True
            if (
                self.replace_bar.isVisible()
                and self.replace_bar.search_text
                and self.code_editor.document().characterCount() <= 20000
            ):
                self._doc_search_debounce_timer.start()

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
            self._refresh_dirty()

    def _on_eol_format_selected(self, eol_code: str) -> None:
        """Handle user selection of EOL format from status bar menu."""
        changed = eol_code != self._eol_format
        self._eol_format = eol_code
        if changed and not self._is_loading:
            self._refresh_dirty()

    def _on_language_selected(self, lang_key: str) -> None:
        """Handle manual syntax language selection from status bar."""
        if lang_key == "auto":
            self._language_override = None
            self.code_editor.set_language(self.filepath)
            self.status_bar.update_language(
                self.code_editor.highlighter.current_language, is_auto=True
            )
        elif lang_key == "text":
            self._language_override = "text"
            self.code_editor.set_language("")
            self.status_bar.update_language("text", is_auto=False)
        else:
            self._language_override = lang_key
            self.code_editor.set_language(lang_key)
            self.status_bar.update_language(lang_key, is_auto=False)

    def _on_indent_settings_changed(self, use_spaces: bool, tab_size: int) -> None:
        """Handle indentation style/width change from status bar."""
        self.code_editor.set_indent_settings(use_spaces, tab_size)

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
            save_window_geometry(self, "editor")
            self._doc_search_debounce_timer.stop()
            if hasattr(self, "replace_bar") and self.replace_bar is not None:
                self.replace_bar._search_debounce_timer.stop()
            if hasattr(self, "_file_watcher") and self._file_watcher is not None:
                self._file_watcher.stop()
            self._cleanup_diff_temp_files()
            self._disconnect_listeners()
            if self._modal_loop and self._modal_loop.isRunning():
                self._modal_loop.quit()
            if hasattr(self, "code_editor") and self.code_editor is not None:
                self.code_editor.blockSignals(True)
                self.code_editor.document().blockSignals(True)
                self.code_editor.clear()
            self.closed.emit()
            self.deleteLater()

    def _on_theme_changed(self, _theme: str | None = None) -> None:
        """Update code editor syntax highlighting and selection colors for the active theme."""
        if hasattr(self, "code_editor") and self.code_editor is not None:
            self.code_editor.set_theme(ThemeManager.instance().is_dark())
            self._update_extra_selections()
        if hasattr(self, "external_change_banner") and self.external_change_banner is not None:
            self.external_change_banner._apply_styles()
        if hasattr(self, "status_bar") and self.status_bar is not None:
            self.status_bar._apply_styles()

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
        self._action_diff_unsaved.setText(tr("&Diff Unsaved Changes..."))
        self._action_read_only.setText(tr("Read-&Only Mode"))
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
        self._action_duplicate_line.setText(tr("&Duplicate Line"))
        self._action_move_line_up.setText(tr("Move Line &Up"))
        self._action_move_line_down.setText(tr("Move Line Do&wn"))
        self._action_toggle_comment.setText(tr("Toggle &Comment"))
        self._action_sort_lines.setText(tr("&Sort Lines"))
        self._action_trim_trailing_ws.setText(tr("Trim Trailing &Whitespace"))

        self._menu_search.setTitle(tr("Search"))
        self._action_find.setText(tr("&Find..."))
        self._action_replace.setText(tr("&Replace..."))
        self._action_find_next.setText(tr("Find &Next"))
        self._action_find_prev.setText(tr("Find &Previous"))
        self._action_goto_line.setText(tr("&Go to Line..."))

        self._menu_view.setTitle(tr("View"))
        self._action_wrap.setText(tr("&Word Wrap"))
        self._action_line_nums.setText(tr("&Line Numbers"))
        self._action_show_whitespace.setText(tr("Show &Whitespace and EOL"))
        self._action_zoom_in.setText(tr("Zoom &In"))
        self._action_zoom_out.setText(tr("Zoom &Out"))
        self._action_zoom_reset.setText(tr("&Reset Zoom"))

        self._menu_help.setTitle(tr("Help"))
        self._action_about.setText(tr("&About Editor"))

        # Toolbar
        self.toolbar.setWindowTitle(tr("Editor"))
        if hasattr(self, "_tb_action_save"):
            self._apply_toolbar_tooltips()

        # Child components
        self.external_change_banner.retranslate_ui()
        self.replace_bar.retranslate_ui()
        self.status_bar.retranslate_ui()
