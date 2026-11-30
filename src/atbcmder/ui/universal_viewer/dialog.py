"""UniversalViewerDialog — Top-level non-modal viewer window with toolbar, navigation, and panel stack."""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QAction, QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QLineEdit,
    QMainWindow,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import importlib

from atbcmder.core.i18n import on_language_changed, safe_tr, tr
from atbcmder.utils.shortcut_formatter import enhance_tooltip_with_dual_shortcuts
from ..utils import get_app_icon_by_name
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel
from .file_navigator import ViewerFileNavigator
from .text_panel import TextPanel

_log = logging.getLogger(__name__)

# Static extension-to-panel mapping for lazy module loading
_EXT_TO_PANEL_MAP: dict[str, tuple[str, str]] = {
    # ImagePanel
    ".ico": ("image_panel", "ImagePanel"),
    ".jfif": ("image_panel", "ImagePanel"),
    ".webp": ("image_panel", "ImagePanel"),
    ".svg": ("image_panel", "ImagePanel"),
    ".bmp": ("image_panel", "ImagePanel"),
    ".gif": ("image_panel", "ImagePanel"),
    ".png": ("image_panel", "ImagePanel"),
    ".jpg": ("image_panel", "ImagePanel"),
    ".jpeg": ("image_panel", "ImagePanel"),
    ".tiff": ("image_panel", "ImagePanel"),
    ".tif": ("image_panel", "ImagePanel"),
    ".heic": ("image_panel", "ImagePanel"),
    ".heif": ("image_panel", "ImagePanel"),
    ".cr2": ("image_panel", "ImagePanel"),
    ".nef": ("image_panel", "ImagePanel"),
    ".arw": ("image_panel", "ImagePanel"),
    ".dng": ("image_panel", "ImagePanel"),
    ".rw2": ("image_panel", "ImagePanel"),
    ".orf": ("image_panel", "ImagePanel"),
    ".psd": ("image_panel", "ImagePanel"),

    # MediaPanel
    ".mp3": ("media_panel", "MediaPanel"),
    ".wav": ("media_panel", "MediaPanel"),
    ".ogg": ("media_panel", "MediaPanel"),
    ".flac": ("media_panel", "MediaPanel"),
    ".m4a": ("media_panel", "MediaPanel"),
    ".aac": ("media_panel", "MediaPanel"),
    ".wma": ("media_panel", "MediaPanel"),
    ".mp4": ("media_panel", "MediaPanel"),
    ".mkv": ("media_panel", "MediaPanel"),
    ".avi": ("media_panel", "MediaPanel"),
    ".mov": ("media_panel", "MediaPanel"),
    ".wmv": ("media_panel", "MediaPanel"),
    ".webm": ("media_panel", "MediaPanel"),
    ".m4v": ("media_panel", "MediaPanel"),
    ".ts": ("media_panel", "MediaPanel"),
    ".mp2": ("media_panel", "MediaPanel"),
    ".flv": ("media_panel", "MediaPanel"),
    ".opus": ("media_panel", "MediaPanel"),
    ".ape": ("media_panel", "MediaPanel"),
    ".aiff": ("media_panel", "MediaPanel"),

    # SpreadsheetPanel
    ".csv": ("spreadsheet_panel", "SpreadsheetPanel"),
    ".tsv": ("spreadsheet_panel", "SpreadsheetPanel"),
    ".xlsx": ("spreadsheet_panel", "SpreadsheetPanel"),
    ".xls": ("spreadsheet_panel", "SpreadsheetPanel"),

    # DocumentPanel
    ".docx": ("document_panel", "DocumentPanel"),
    ".doc": ("document_panel", "DocumentPanel"),
    ".rtf": ("document_panel", "DocumentPanel"),
    ".odt": ("document_panel", "DocumentPanel"),

    # PresentationPanel
    ".pptx": ("presentation_panel", "PresentationPanel"),
    ".ppt": ("presentation_panel", "PresentationPanel"),

    # SqlitePanel
    ".sqlite": ("sqlite_panel", "SqlitePanel"),
    ".sqlite3": ("sqlite_panel", "SqlitePanel"),
    ".db": ("sqlite_panel", "SqlitePanel"),

    # MarkdownPanel
    ".md": ("markdown_panel", "MarkdownPanel"),
    ".markdown": ("markdown_panel", "MarkdownPanel"),

    # ArchiveInspectorPanel
    ".zip": ("archive_panel", "ArchiveInspectorPanel"),
    ".tar": ("archive_panel", "ArchiveInspectorPanel"),
    ".gz": ("archive_panel", "ArchiveInspectorPanel"),
    ".tgz": ("archive_panel", "ArchiveInspectorPanel"),
    ".bz2": ("archive_panel", "ArchiveInspectorPanel"),
    ".tbz2": ("archive_panel", "ArchiveInspectorPanel"),
    ".xz": ("archive_panel", "ArchiveInspectorPanel"),
    ".txz": ("archive_panel", "ArchiveInspectorPanel"),
    ".7z": ("archive_panel", "ArchiveInspectorPanel"),
    ".rar": ("archive_panel", "ArchiveInspectorPanel"),
    ".iso": ("archive_panel", "ArchiveInspectorPanel"),
    ".cpio": ("archive_panel", "ArchiveInspectorPanel"),
    ".cab": ("archive_panel", "ArchiveInspectorPanel"),
    ".lzma": ("archive_panel", "ArchiveInspectorPanel"),
    ".zst": ("archive_panel", "ArchiveInspectorPanel"),
    ".lz4": ("archive_panel", "ArchiveInspectorPanel"),
    ".whl": ("archive_panel", "ArchiveInspectorPanel"),
    ".jar": ("archive_panel", "ArchiveInspectorPanel"),
    ".apk": ("archive_panel", "ArchiveInspectorPanel"),

    # FontPanel
    ".ttf": ("font_panel", "FontPanel"),
    ".otf": ("font_panel", "FontPanel"),
    ".woff": ("font_panel", "FontPanel"),
    ".woff2": ("font_panel", "FontPanel"),
    ".ttc": ("font_panel", "FontPanel"),

    # EmailPanel
    ".eml": ("email_panel", "EmailPanel"),

    # NotebookPanel
    ".ipynb": ("notebook_panel", "NotebookPanel"),

    # DataPanel
    ".json": ("data_panel", "DataPanel"),
    ".toml": ("data_panel", "DataPanel"),
    ".yaml": ("data_panel", "DataPanel"),
    ".yml": ("data_panel", "DataPanel"),
    ".xml": ("data_panel", "DataPanel"),
    ".plist": ("data_panel", "DataPanel"),
}


class UniversalViewerDialog(QMainWindow):
    """Non-modal, multi-instance file viewer window.

    Replaces the old QDialog-based modal viewer. Multiple instances can be
    open at the same time. Pass ``parent`` so Qt keeps a proper object-tree
    reference; the window uses ``Qt.Window`` flags so it appears as an
    independent top-level window, not a child sheet.
    """

    closed = Signal()

    def __init__(
        self,
        filepath: str,
        parent: Optional[QWidget] = None,
        file_list: Optional[list[str]] = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.filepath: str = os.path.abspath(filepath)
        self.navigator: ViewerFileNavigator = ViewerFileNavigator(self.filepath, file_list)

        self.resize(800, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        # Central widget + layout
        central = QWidget(self)
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.stack = QStackedWidget(central)
        # Name icon-only controls of whichever viewer panel becomes current.
        self.stack.currentChanged.connect(self._apply_panel_accessibility)
        layout.addWidget(self.stack)

        self._setup_toolbar()
        self._update_title()
        self._update_nav_actions()
        self._setup_shortcuts()
        self._load_file()

        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def _setup_toolbar(self) -> None:
        """Initialize top quick-action toolbar with modes, navigation, search, and fullscreen."""
        self.toolbar = self.addToolBar(tr("Viewer"))
        self.toolbar.setObjectName("ViewerToolBar")
        self.toolbar.setMovable(False)
        self.toolbar.setIconSize(QSize(20, 20))

        # Mode actions
        self._action_text_mode = QAction(get_app_icon_by_name("viewer-text", 20), tr("Text (1)"), self)
        self._action_text_mode.setToolTip(tr("Switch to Text Mode (1)"))
        self._action_text_mode.triggered.connect(lambda: self._set_hex_mode(False))
        self.toolbar.addAction(self._action_text_mode)

        self._action_hex_mode = QAction(get_app_icon_by_name("viewer-hex", 20), tr("Hex (2)"), self)
        self._action_hex_mode.setToolTip(tr("Switch to Hex Mode (2)"))
        self._action_hex_mode.triggered.connect(lambda: self._set_hex_mode(True))
        self.toolbar.addAction(self._action_hex_mode)

        from ...core.config import Config
        cfg = Config()
        initial_wrap = bool(cfg.get("viewer", "wrap_text", default=False))

        wrap_text = tr("Wrap (⌥W)") if sys.platform == "darwin" else tr("Wrap (Alt+W)")
        wrap_tip = tr("Toggle Word Wrap (⌥W)") if sys.platform == "darwin" else tr("Toggle Word Wrap (Alt+W)")
        self._action_wrap = QAction(get_app_icon_by_name("viewer-wrap", 20), wrap_text, self)
        self._action_wrap.setToolTip(enhance_tooltip_with_dual_shortcuts(wrap_tip))
        self._action_wrap.setCheckable(True)
        self._action_wrap.setChecked(initial_wrap)
        self._action_wrap.triggered.connect(self._toggle_word_wrap)
        self.toolbar.addAction(self._action_wrap)

        line_nums_text = tr("Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Line Numbers (Alt+L)")
        line_nums_tip = tr("Toggle Line Numbers (⌥L)") if sys.platform == "darwin" else tr("Toggle Line Numbers (Alt+L)")
        self._action_line_nums = QAction(get_app_icon_by_name("viewer-linenums", 20), line_nums_text, self)
        self._action_line_nums.setToolTip(enhance_tooltip_with_dual_shortcuts(line_nums_tip))
        self._action_line_nums.triggered.connect(self._toggle_line_numbers)
        self.toolbar.addAction(self._action_line_nums)

        self._action_tail = QAction(get_app_icon_by_name("viewer-tail", 20), tr("Tail (F5)"), self)
        self._action_tail.setToolTip(tr("Toggle Tail Mode (F5)"))
        self._action_tail.triggered.connect(self._toggle_tail_mode)
        self.toolbar.addAction(self._action_tail)

        self.toolbar.addSeparator()

        # Navigation actions
        self._action_prev = QAction(get_app_icon_by_name("viewer-prev", 20), tr("Prev (P)"), self)
        self._action_prev.setToolTip(tr("Previous File (P)"))
        self._action_prev.triggered.connect(self.navigate_prev_file)
        self.toolbar.addAction(self._action_prev)

        self._action_next = QAction(get_app_icon_by_name("viewer-next", 20), tr("Next (N)"), self)
        self._action_next.setToolTip(tr("Next File (N)"))
        self._action_next.triggered.connect(self.navigate_next_file)
        self.toolbar.addAction(self._action_next)

        self.toolbar.addSeparator()

        # Search & navigation
        search_text = tr("Search (⌘F)") if sys.platform == "darwin" else tr("Search (Ctrl+F)")
        self._action_search = QAction(get_app_icon_by_name("viewer-search", 20), search_text, self)
        self._action_search.setToolTip(enhance_tooltip_with_dual_shortcuts(search_text))
        self._action_search.triggered.connect(self._show_search_bar)
        self.toolbar.addAction(self._action_search)

        goto_text = tr("Go to Line (⌘G)") if sys.platform == "darwin" else tr("Go to Line (Ctrl+G)")
        self._action_goto_line = QAction(get_app_icon_by_name("viewer-goto", 20), goto_text, self)
        self._action_goto_line.setToolTip(enhance_tooltip_with_dual_shortcuts(goto_text))
        self._action_goto_line.triggered.connect(self._goto_line_dialog)
        self.toolbar.addAction(self._action_goto_line)

        self.toolbar.addSeparator()

        # Open in System Default
        open_sys_text = tr("Open in System (⌘O)") if sys.platform == "darwin" else tr("Open in System (Ctrl+O)")
        open_sys_tip = tr("Open file in default system application (⌘O)") if sys.platform == "darwin" else tr("Open file in default system application (Ctrl+O)")
        self._action_open_system = QAction(get_app_icon_by_name("viewer-system", 20), open_sys_text, self)
        self._action_open_system.setToolTip(enhance_tooltip_with_dual_shortcuts(open_sys_tip))
        self._action_open_system.triggered.connect(self.open_with_system)
        self.toolbar.addAction(self._action_open_system)

        # Fullscreen
        fullscreen_tip = tr("Toggle Fullscreen (F11 / ⌥↩)") if sys.platform == "darwin" else tr("Toggle Fullscreen (F11 / Alt+Enter)")
        self._action_fullscreen = QAction(get_app_icon_by_name("viewer-fullscreen", 20), tr("Fullscreen (F11)"), self)
        self._action_fullscreen.setToolTip(enhance_tooltip_with_dual_shortcuts(fullscreen_tip))
        self._action_fullscreen.triggered.connect(self._toggle_fullscreen)
        self.toolbar.addAction(self._action_fullscreen)

        # Hidden buttons collapse into a rightmost dropdown on narrow windows.
        self._toolbar_overflow = OverflowController(self.toolbar)

    def _update_title(self) -> None:
        """Update window title with filename and current index / total files if multiple."""
        filename = os.path.basename(self.filepath)
        if self.navigator.total_files > 1:
            idx = self.navigator.current_index + 1
            total = self.navigator.total_files
            self.setWindowTitle(safe_tr("View - %s (%d/%d)", filename, idx, total))
        else:
            self.setWindowTitle(safe_tr("View - %s", filename))

    def _update_nav_actions(self) -> None:
        """Enable or disable previous/next file buttons based on navigator boundaries."""
        self._action_prev.setEnabled(self.navigator.has_prev())
        self._action_next.setEnabled(self.navigator.has_next())

    def retranslate_ui(self, lang: Optional[str] = None) -> None:
        """Re-apply translations to window title, toolbar, and child panels."""
        if getattr(self, "_toolbar_overflow", None) is not None:
            self._toolbar_overflow.retranslate_ui()
        self._update_title()
        self.toolbar.setWindowTitle(tr("Viewer"))
        self._action_text_mode.setText(tr("Text (1)"))
        self._action_text_mode.setIcon(get_app_icon_by_name("viewer-text", 20))
        self._action_text_mode.setToolTip(tr("Switch to Text Mode (1)"))
        self._action_hex_mode.setText(tr("Hex (2)"))
        self._action_hex_mode.setIcon(get_app_icon_by_name("viewer-hex", 20))
        self._action_hex_mode.setToolTip(tr("Switch to Hex Mode (2)"))
        if sys.platform == "darwin":
            self._action_wrap.setText(tr("Wrap (⌥W)"))
            self._action_wrap.setIcon(get_app_icon_by_name("viewer-wrap", 20))
            self._action_wrap.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Word Wrap (⌥W)")))
            self._action_line_nums.setText(tr("Line Numbers (⌥L)"))
            self._action_line_nums.setIcon(get_app_icon_by_name("viewer-linenums", 20))
            self._action_line_nums.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Line Numbers (⌥L)")))
            self._action_tail.setText(tr("Tail (F5)"))
            self._action_tail.setIcon(get_app_icon_by_name("viewer-tail", 20))
            self._action_tail.setToolTip(tr("Toggle Tail Mode (F5)"))
            self._action_prev.setText(tr("Prev (P)"))
            self._action_prev.setIcon(get_app_icon_by_name("viewer-prev", 20))
            self._action_prev.setToolTip(tr("Previous File (P)"))
            self._action_next.setText(tr("Next (N)"))
            self._action_next.setIcon(get_app_icon_by_name("viewer-next", 20))
            self._action_next.setToolTip(tr("Next File (N)"))
            self._action_search.setText(tr("Search (⌘F)"))
            self._action_search.setIcon(get_app_icon_by_name("viewer-search", 20))
            self._action_search.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Search (⌘F)")))
            self._action_goto_line.setText(tr("Go to Line (⌘G)"))
            self._action_goto_line.setIcon(get_app_icon_by_name("viewer-goto", 20))
            self._action_goto_line.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Line (⌘G)")))
            self._action_fullscreen.setText(tr("Fullscreen (F11)"))
            self._action_fullscreen.setIcon(get_app_icon_by_name("viewer-fullscreen", 20))
            self._action_fullscreen.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Fullscreen (F11 / ⌥↩)")))
            self._action_open_system.setText(tr("Open in System (⌘O)"))
            self._action_open_system.setIcon(get_app_icon_by_name("viewer-system", 20))
            self._action_open_system.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Open file in default system application (⌘O)")))
        else:
            self._action_wrap.setText(tr("Wrap (Alt+W)"))
            self._action_wrap.setIcon(get_app_icon_by_name("viewer-wrap", 20))
            self._action_wrap.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Word Wrap (Alt+W)")))
            self._action_line_nums.setText(tr("Line Numbers (Alt+L)"))
            self._action_line_nums.setIcon(get_app_icon_by_name("viewer-linenums", 20))
            self._action_line_nums.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Line Numbers (Alt+L)")))
            self._action_tail.setText(tr("Tail (F5)"))
            self._action_tail.setIcon(get_app_icon_by_name("viewer-tail", 20))
            self._action_tail.setToolTip(tr("Toggle Tail Mode (F5)"))
            self._action_prev.setText(tr("Prev (P)"))
            self._action_prev.setIcon(get_app_icon_by_name("viewer-prev", 20))
            self._action_prev.setToolTip(tr("Previous File (P)"))
            self._action_next.setText(tr("Next (N)"))
            self._action_next.setIcon(get_app_icon_by_name("viewer-next", 20))
            self._action_next.setToolTip(tr("Next File (N)"))
            self._action_search.setText(tr("Search (Ctrl+F)"))
            self._action_search.setIcon(get_app_icon_by_name("viewer-search", 20))
            self._action_search.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Search (Ctrl+F)")))
            self._action_goto_line.setText(tr("Go to Line (Ctrl+G)"))
            self._action_goto_line.setIcon(get_app_icon_by_name("viewer-goto", 20))
            self._action_goto_line.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Go to Line (Ctrl+G)")))
            self._action_fullscreen.setText(tr("Fullscreen (F11)"))
            self._action_fullscreen.setIcon(get_app_icon_by_name("viewer-fullscreen", 20))
            self._action_fullscreen.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Toggle Fullscreen (F11 / Alt+Enter)")))
            self._action_open_system.setText(tr("Open in System (Ctrl+O)"))
            self._action_open_system.setIcon(get_app_icon_by_name("viewer-system", 20))
            self._action_open_system.setToolTip(enhance_tooltip_with_dual_shortcuts(tr("Open file in default system application (Ctrl+O)")))

        current = self.stack.currentWidget()
        if hasattr(current, "retranslate_ui"):
            current.retranslate_ui()

    def _panel_class_for_ext(self, ext: str) -> type[BaseViewerPanel]:
        """Determine panel class corresponding to file extension lazily."""
        ext_lower = ext.lower()
        if ext_lower == ".epub":
            from .epub_panel import get_epub_panel_class
            return get_epub_panel_class()

        if ext_lower == ".pdf":
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                from .pdf_panel import PdfPanel
                return PdfPanel
            except ImportError:
                return TextPanel

        entry = _EXT_TO_PANEL_MAP.get(ext_lower)
        if entry:
            mod_name, cls_name = entry
            mod = importlib.import_module(f".{mod_name}", __package__)
            item = getattr(mod, cls_name)
            if callable(item) and not isinstance(item, type):
                return item()
            return item

        return TextPanel

    def _panel_class_for_file(self, filepath: str) -> type[BaseViewerPanel]:
        """Panel class for *filepath*, honouring a panel's ``MAX_RENDER_SIZE`` cap.

        Panels that render whole files on the GUI thread declare a size cap;
        larger files fall back to TextPanel, which loads in chunks.
        """
        return self._apply_size_cap(self._panel_class_for_ext(Path(filepath).suffix), filepath)

    @staticmethod
    def _apply_size_cap(cls: type[BaseViewerPanel], filepath: str) -> type[BaseViewerPanel]:
        limit = getattr(cls, "MAX_RENDER_SIZE", None)
        if limit is not None:
            try:
                if os.path.getsize(filepath) > limit:
                    return TextPanel
            except OSError:
                pass  # missing/unreadable: let the panel report it
        return cls

    def _detect_panel(self, ext: str) -> BaseViewerPanel:
        """Instantiate appropriate viewer panel for the given extension."""
        cls = self._apply_size_cap(self._panel_class_for_ext(ext), self.filepath)
        panel = cls(self)
        panel.request_next_file.connect(self.navigate_next_file)
        return panel

    def _update_toolbar_for_panel(self, panel: Optional[BaseViewerPanel]) -> None:
        """Update top toolbar visibility and action states based on current panel type."""
        if not hasattr(self, "toolbar") or not self.toolbar:
            return

        panel_type = type(panel).__name__ if panel else ""
        if panel_type in ("MediaPanel", "PdfPanel", "EpubPanel", "SimpleEpubPanel"):
            self.toolbar.hide()
            return

        self.toolbar.show()
        is_text = panel_type == "TextPanel"

        # Text-only actions
        self._action_text_mode.setVisible(is_text)
        self._action_hex_mode.setVisible(is_text)
        self._action_wrap.setVisible(is_text)
        self._action_line_nums.setVisible(is_text)
        self._action_tail.setVisible(is_text)
        self._action_goto_line.setVisible(is_text)

        # Search action: visible for panels supporting search
        can_search = is_text or hasattr(panel, "show_search_bar") or hasattr(panel, "search_bar")
        self._action_search.setVisible(can_search)

        if is_text and hasattr(panel, "code_viewer"):
            self._action_wrap.setChecked(panel.code_viewer.is_word_wrap_enabled)

    def _load_file(self) -> None:
        """Initial load of current file into panel stack."""
        ext = Path(self.filepath).suffix.lower()
        panel = self._detect_panel(ext)
        self.stack.addWidget(panel)
        self.stack.setCurrentWidget(panel)
        self._update_toolbar_for_panel(panel)

    def _mount_panel(
        self,
        panel: BaseViewerPanel,
        previous: Optional[QWidget] = None,
    ) -> BaseViewerPanel:
        """Retire *previous* cleanly, mount *panel* on the stack, and sync toolbar state."""
        if previous is not None and previous is not panel:
            if hasattr(previous, "cleanup"):
                try:
                    previous.cleanup()
                except Exception:
                    _log.exception("Error cleaning up panel %s", type(previous).__name__)
            self.stack.removeWidget(previous)
            previous.deleteLater()

        panel.request_next_file.connect(self.navigate_next_file)
        self.stack.addWidget(panel)
        self.stack.setCurrentWidget(panel)
        self._update_toolbar_for_panel(panel)
        self._reset_panel_search_state(panel)
        return panel

    def open_file(self, filepath: str) -> None:
        """Open a new file in the viewer, reusing or switching panels as appropriate."""
        self.filepath = os.path.abspath(filepath)
        self._update_title()
        self._update_nav_actions()

        needed_cls = self._panel_class_for_file(self.filepath)
        current = self.stack.currentWidget()

        if isinstance(current, needed_cls):
            panel = current
            self._update_toolbar_for_panel(panel)
            self._reset_panel_search_state(panel)
        else:
            panel = self._mount_panel(needed_cls(self), previous=current)

        try:
            panel.load(self.filepath)
        except Exception:
            _log.exception(
                "Panel %s failed to load %r — falling back to TextPanel",
                type(panel).__name__,
                self.filepath,
            )
            if not isinstance(panel, TextPanel):
                fallback = self._mount_panel(TextPanel(self), previous=panel)
                fallback.load(self.filepath)

    def _reset_panel_search_state(self, panel: Optional[QWidget]) -> None:
        """Reset and hide any search bar or filter field on the panel when switching files."""
        if not panel:
            return
        if hasattr(panel, "search_bar") and hasattr(panel.search_bar, "hide"):
            if hasattr(panel.search_bar, "clear_search"):
                panel.search_bar.clear_search()
            panel.search_bar.hide()
        if hasattr(panel, "search_bar_widget") and hasattr(panel.search_bar_widget, "hide"):
            if hasattr(panel, "hide_search_bar"):
                panel.hide_search_bar()
            else:
                panel.search_bar_widget.hide()
            if hasattr(panel, "search_input") and hasattr(panel.search_input, "clear"):
                panel.search_input.clear()
        if hasattr(panel, "filter_edit") and hasattr(panel.filter_edit, "clear"):
            panel.filter_edit.clear()
        if hasattr(panel, "outline_filter_edit") and hasattr(panel.outline_filter_edit, "clear"):
            panel.outline_filter_edit.clear()

    def navigate_next_file(self) -> None:
        """Advance to next file in navigator and load it."""
        next_path = self.navigator.next_file()
        if next_path:
            self.open_file(next_path)

    def navigate_prev_file(self) -> None:
        """Move to previous file in navigator and load it."""
        prev_path = self.navigator.prev_file()
        if prev_path:
            self.open_file(prev_path)

    def _apply_panel_accessibility(self, *_args: object) -> None:
        from ..accessibility import apply_accessibility
        apply_accessibility(self)

    def showEvent(self, event) -> None:
        """Trigger file loading when the window is shown if not yet loaded."""
        super().showEvent(event)
        self._apply_panel_accessibility()
        panel = self.stack.currentWidget()
        if isinstance(panel, BaseViewerPanel) and not panel.is_loaded:
            try:
                panel.load(self.filepath)
            except Exception:
                _log.exception(
                    "Panel %s failed to load %r — falling back to TextPanel",
                    type(panel).__name__,
                    self.filepath,
                )
                if not isinstance(panel, TextPanel):
                    fallback = self._mount_panel(TextPanel(self), previous=panel)
                    fallback.load(self.filepath)

        current = self.stack.currentWidget()
        if current:
            if hasattr(current, "code_viewer"):
                current.code_viewer.setFocus()
            elif hasattr(current, "browser"):
                current.browser.setFocus()
            else:
                current.setFocus()

    def closeEvent(self, event) -> None:
        """Clean up background workers and unsubscribe event listeners."""
        super().closeEvent(event)
        if not event.isAccepted():
            return

        if hasattr(self, "_unsubscribe_i18n") and callable(self._unsubscribe_i18n):
            try:
                self._unsubscribe_i18n()
                self._unsubscribe_i18n = None
            except Exception:
                _log.exception("Error unsubscribing i18n in UniversalViewerDialog")

        for i in range(self.stack.count()):
            widget = self.stack.widget(i)
            if isinstance(widget, BaseViewerPanel):
                try:
                    widget.cleanup()
                except Exception:
                    _log.exception("Error cleaning up panel %s", type(widget).__name__)
            try:
                widget.deleteLater()
            except Exception as exc:  # Panel already deleted by Qt.
                _log.debug("Failed to schedule panel deletion: %s", exc)
        self.closed.emit()
        self.deleteLater()

    def open_with_system(self) -> bool:
        """Open the currently viewed file with the operating system default application."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        return QDesktopServices.openUrl(QUrl.fromLocalFile(self.filepath))

    # ------------------------------------------------------------------
    # Toolbar / Panel action helpers
    # ------------------------------------------------------------------

    def _set_hex_mode(self, hex_mode: bool) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "toggle_hex_mode"):
            current.toggle_hex_mode(hex_mode)
        else:
            text_panel = self._mount_panel(TextPanel(self), previous=current)
            text_panel.load(self.filepath, hex_mode=hex_mode)
            self._update_toolbar_for_panel(text_panel)

    def _toggle_word_wrap(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "toggle_word_wrap"):
            current.toggle_word_wrap()
            if hasattr(current, "code_viewer"):
                self._action_wrap.setChecked(current.code_viewer.is_word_wrap_enabled)

    def _toggle_line_numbers(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "toggle_line_numbers"):
            current.toggle_line_numbers()

    def _toggle_tail_mode(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "toggle_tail_mode"):
            current.toggle_tail_mode()

    def _show_search_bar(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "show_search_bar"):
            current.show_search_bar()

    def _goto_line_dialog(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "goto_line_dialog"):
            current.goto_line_dialog()

    def _toggle_fullscreen(self) -> None:
        current = self.stack.currentWidget()
        if hasattr(current, "toggle_fullscreen"):
            current.toggle_fullscreen()
        else:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()

    def _setup_shortcuts(self) -> None:
        """Register window-level shortcuts to guarantee uniform behavior."""
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._esc_shortcut.activated.connect(self._handle_escape)

    def _handle_escape(self) -> None:
        """Centralized Escape key handler for all viewer formats.

        Tiered exit behavior:
        1. If panel search bar is visible -> close search bar and restore focus to content.
        2. If panel filter edit has focus and text -> clear filter edit.
        3. If window is in fullscreen -> exit fullscreen.
        4. Otherwise -> close the viewer dialog.
        """
        current = self.stack.currentWidget()
        if current:
            # 1. Standard search_bar (TextPanel, MarkdownPanel, SqlitePanel, NotebookPanel, EmailPanel, etc.)
            if hasattr(current, "search_bar") and current.search_bar.isVisible():
                current.search_bar.hide()
                if hasattr(current, "code_viewer"):
                    current.code_viewer.setFocus()
                elif hasattr(current, "browser"):
                    current.browser.setFocus()
                elif hasattr(current, "table_view"):
                    current.table_view.setFocus()
                elif hasattr(current, "tree"):
                    current.tree.setFocus()
                return

            # 2. PDF search_bar_widget
            if hasattr(current, "search_bar_widget") and current.search_bar_widget.isVisible():
                if hasattr(current, "hide_search_bar"):
                    current.hide_search_bar()
                else:
                    current.search_bar_widget.hide()
                return

            # 3. Filter edit with active filter text (DataPanel, ArchiveInspectorPanel)
            if hasattr(current, "filter_edit") and current.filter_edit.text():
                current.filter_edit.clear()
                return

        # 4. Exit fullscreen if active
        if self.isFullScreen():
            if current and hasattr(current, "toggle_fullscreen"):
                current.toggle_fullscreen()
            else:
                self.showNormal()
            return

        # 5. Regular browsing state: close the viewer window
        self.close()

    # ------------------------------------------------------------------
    # Central keyboard shortcut dispatching
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        modifiers = event.modifiers()
        ctrl = bool(modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        current = self.stack.currentWidget()

        # 1. Esc: delegate to central _handle_escape()
        if key == Qt.Key.Key_Escape:
            self._handle_escape()
            event.accept()
            return

        # 2. F3 / Shift+F3 (Find next / prev)
        if key == Qt.Key.Key_F3:
            if shift:
                if hasattr(current, "find_prev"):
                    current.find_prev()
                    event.accept()
                    return
            else:
                if hasattr(current, "find_next"):
                    current.find_next()
                    event.accept()
                    return

        # 3. Ctrl+F (Show search bar)
        if ctrl and key == Qt.Key.Key_F:
            if hasattr(current, "show_search_bar"):
                current.show_search_bar()
                event.accept()
                return

        # 4. Ctrl+G (Go to line dialog)
        if ctrl and key == Qt.Key.Key_G:
            if hasattr(current, "goto_line_dialog"):
                current.goto_line_dialog()
                event.accept()
                return

        # 4b. Ctrl+O (Open with system default application)
        if ctrl and key == Qt.Key.Key_O:
            self.open_with_system()
            event.accept()
            return

        # 5. Alt+W (Toggle word wrap)
        if alt and key == Qt.Key.Key_W:
            if hasattr(current, "toggle_word_wrap"):
                current.toggle_word_wrap()
                event.accept()
                return

        # 6. Alt+L (Toggle line numbers)
        if alt and key == Qt.Key.Key_L:
            if hasattr(current, "toggle_line_numbers"):
                current.toggle_line_numbers()
                event.accept()
                return

        # 7. F5 (Toggle tail mode)
        if key == Qt.Key.Key_F5:
            if hasattr(current, "toggle_tail_mode"):
                current.toggle_tail_mode()
                event.accept()
                return

        # F6 (Toggle caret / cm_ShowCaret)
        if key == Qt.Key.Key_F6:
            if hasattr(current, "code_viewer") and hasattr(current.code_viewer, "toggle_caret"):
                current.code_viewer.toggle_caret()
                event.accept()
                return

        # 8. Fullscreen: F11 or Alt+Enter
        if key == Qt.Key.Key_F11 or (alt and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            self._toggle_fullscreen()
            event.accept()
            return

        # 9. Zoom: Ctrl++, Ctrl+-, Ctrl+0
        if ctrl and key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            if hasattr(current, "zoom_in"):
                current.zoom_in()
                event.accept()
                return
        if ctrl and key == Qt.Key.Key_Minus:
            if hasattr(current, "zoom_out"):
                current.zoom_out()
                event.accept()
                return
        if ctrl and key == Qt.Key.Key_0:
            if hasattr(current, "zoom_reset"):
                current.zoom_reset()
                event.accept()
                return
            if hasattr(current, "reset_zoom"):
                current.reset_zoom()
                event.accept()
                return

        # Single key shortcuts (1, 2, N, P) when not typing into an editable widget
        focus_w = self.focusWidget()
        is_editing = isinstance(focus_w, QLineEdit) or (
            isinstance(focus_w, QTextEdit) and not focus_w.isReadOnly()
        )

        if not is_editing:
            # 1 or Ctrl+1: Text mode
            if (not modifiers and key == Qt.Key.Key_1) or (ctrl and key == Qt.Key.Key_1):
                self._set_hex_mode(False)
                event.accept()
                return

            # 2 or Ctrl+2: Hex mode
            if (not modifiers and key == Qt.Key.Key_2) or (ctrl and key == Qt.Key.Key_2):
                self._set_hex_mode(True)
                event.accept()
                return

            # N: Next file
            if (not modifiers or modifiers == Qt.KeyboardModifier.KeypadModifier) and key == Qt.Key.Key_N:
                self.navigate_next_file()
                event.accept()
                return

            # P: Prev file
            if (not modifiers or modifiers == Qt.KeyboardModifier.KeypadModifier) and key == Qt.Key.Key_P:
                self.navigate_prev_file()
                event.accept()
                return

            # Delegate to child panel (e.g. MediaPanel for video controls)
            if current and hasattr(current, "handle_key_event") and current.handle_key_event(event):
                event.accept()
                return

        super().keyPressEvent(event)
