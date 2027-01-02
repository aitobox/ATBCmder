"""DataPanel — Asynchronous, lazy-loading structured data viewer for JSON, JSONL/NDJSON,
TOML, YAML (single & multi-document), XML, and Plist files.
"""
from __future__ import annotations

import io
import logging
import os
import stat
import sys
import warnings
from typing import Any, BinaryIO, Optional

from PySide6.QtCore import QEvent, QThread, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.file_type_registry import MAX_RENDER_SIZE, PanelId
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils import fast_json
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.utils.qt_utils import retire_cancelled_thread
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from .code_viewer import CodeViewerWidget
from .data_parser import (
    format_jsonpath,
    format_raw_source,
    format_xpath,
    get_type_kind,
    get_type_label,
    parse_data_bytes,
    parse_xml_bytes,
    serialize_subtree,
)
from .highlighter_pygments import PygmentsHighlighter
from .viewer_palette import viewer_palette

_log = logging.getLogger(__name__)

MAX_STRUCTURE_DEPTH = 50
MAX_TREE_NODES = 10_000
MAX_PREVIEW_ITEMS = 1000
ASYNC_PARSE_THRESHOLD = 64 * 1024  # 64 KiB: parse off GUI thread
LAZY_EXPAND_DEPTH = 2  # Eagerly populate depths 0..1; lazy-load depth >= 2 on expand

_PATH_ROLE = int(Qt.ItemDataRole.UserRole)
_SEGMENTS_ROLE = _PATH_ROLE + 1
_TYPE_KIND_ROLE = _PATH_ROLE + 2
_SCALAR_VALUE_ROLE = _PATH_ROLE + 3
_LAZY_DATA_ROLE = _PATH_ROLE + 4
_LAZY_SENTINEL_ROLE = _PATH_ROLE + 5
_TRUNCATION_ITEM_ROLE = _PATH_ROLE + 6


class _SpecialFileError(OSError):
    """Raised when a path resolves to a non-regular file."""


def _open_regular_binary(filepath: str) -> BinaryIO:
    """Open *filepath* for binary reading while guarding against blocking on special files."""
    if open is not io.open:
        return open(filepath, "rb")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(filepath, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _SpecialFileError(filepath)
        if hasattr(os, "set_blocking"):
            os.set_blocking(fd, True)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _get_type_label(val: Any) -> str:
    """Return friendly type name for structured value."""
    return get_type_label(val)


class DataParseWorker(QThread):
    """Background worker that reads and parses a structured data file off the GUI thread."""

    parsed = Signal(int, object, str, bool)  # (generation, data, fmt_key, parser_truncated)
    failed = Signal(int, str)  # (generation, error_message)

    def __init__(
        self,
        generation: int,
        filepath: str,
        ext: str,
        *,
        max_structure_depth: int,
        max_xml_nodes: int,
        json_loads: Any = fast_json.loads,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._generation = generation
        self._filepath = filepath
        self._ext = ext
        self._max_structure_depth = max_structure_depth
        self._max_xml_nodes = max_xml_nodes
        self._json_loads = json_loads
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _is_cancelled(self) -> bool:
        return self._cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        if self._is_cancelled():
            return
        try:
            with _open_regular_binary(self._filepath) as fh:
                raw = fh.read()
            if self._is_cancelled():
                return
            data, fmt_key, xml_trunc = parse_data_bytes(
                raw,
                self._ext,
                max_structure_depth=self._max_structure_depth,
                max_xml_nodes=self._max_xml_nodes,
                json_loads=self._json_loads,
            )
            if not self._is_cancelled():
                self.parsed.emit(self._generation, data, fmt_key, xml_trunc)
        except _SpecialFileError:
            if not self._is_cancelled():
                self.failed.emit(
                    self._generation,
                    safe_tr("Skipped special file '%s': not a regular file", self._filepath),
                )
        except ImportError:
            if not self._is_cancelled():
                self.failed.emit(self._generation, tr("YAML support requires 'pyyaml' library."))
        except Exception as exc:
            if not self._is_cancelled():
                self.failed.emit(
                    self._generation,
                    safe_tr("Could not parse file (%s): %s", self._ext, str(exc)),
                )


class DataPanel(BaseViewerPanel):
    """Panel providing tree & formatted source inspection for JSON, JSONL/NDJSON,
    TOML, YAML, XML, and Plist files.
    """

    MAX_RENDER_SIZE: int = MAX_RENDER_SIZE[PanelId.DATA]
    MAX_TREE_NODES: int = MAX_TREE_NODES
    MAX_PREVIEW_ITEMS: int = MAX_PREVIEW_ITEMS
    ASYNC_PARSE_THRESHOLD: int = ASYNC_PARSE_THRESHOLD
    LAZY_EXPAND_DEPTH: int = LAZY_EXPAND_DEPTH

    SUPPORTED_EXTENSIONS = frozenset({
        ".json", ".jsonl", ".ndjson", ".toml", ".yaml", ".yml", ".xml", ".plist",
    })

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF
    REUSABLE = True

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DataPanel")

        self.filepath: str = ""
        self._data_format: str = "json"
        self._all_items: list[QTreeWidgetItem] = []
        self._total_nodes: int = 0
        self._truncated: bool = False
        self._is_raw_view: bool = False
        self._raw_loaded: bool = False
        self._last_filter_match_count: int = 0
        self._load_generation: int = 0
        self._parse_worker: Optional[DataParseWorker] = None
        self.async_parse_threshold: int = self.ASYNC_PARSE_THRESHOLD
        self.lazy_expand_depth: int = self.LAZY_EXPAND_DEPTH
        self._updating_theme: bool = False
        self._muted_fg: Optional[QColor] = None
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    @property
    def is_loading(self) -> bool:
        return self._parse_worker is not None

    @property
    def is_raw_view(self) -> bool:
        """Return True when showing formatted raw source instead of tree view."""
        return self._is_raw_view

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _type_color(self, type_kind: str, dark: bool) -> Optional[QColor]:
        if dark:
            colors = {
                "string": QColor("#7ee787"),
                "number": QColor("#79c0ff"),
                "bool": QColor("#d2a8ff"),
                "null": QColor("#ff7b72"),
            }
        else:
            colors = {
                "string": QColor("#116329"),
                "number": QColor("#0550ae"),
                "bool": QColor("#8250df"),
                "null": QColor("#cf222e"),
            }
        return colors.get(type_kind)

    def _muted_color(self) -> QColor:
        if self._muted_fg is None:
            self._muted_fg = QColor(viewer_palette().secondary_fg)
        return self._muted_fg

    def _apply_item_type_color(self, item: QTreeWidgetItem, type_kind: str, dark: bool) -> None:
        val_color = self._type_color(type_kind, dark)
        if val_color is not None:
            item.setForeground(1, val_color)
        item.setForeground(2, self._muted_color())

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to banners, toolbar, tree items, and raw source viewer."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            pal = viewer_palette()
            err_bg, err_border, err_fg = pal.err_bg, pal.err_border, pal.err_fg
            warn_bg, warn_border, warn_fg = pal.warn_bg, pal.warn_border, pal.warn_fg
            bar_bg, bar_border = pal.header_bg, pal.header_border
            summary_fg = pal.secondary_fg
            muted_fg = QColor(pal.secondary_fg)
            self._muted_fg = muted_fg

            self.error_banner.setStyleSheet(
                f"QFrame#DataErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.truncation_banner.setStyleSheet(
                f"QFrame#DataTruncationBanner {{ background-color: {warn_bg}; border-bottom: 1px solid {warn_border}; }}"
            )
            self.truncation_label.setStyleSheet(
                f"color: {warn_fg}; font-size: {font_px('footnote')}px; font-weight: 500; background: transparent;"
            )
            self.top_bar.setStyleSheet(
                f"QFrame#DataTopBar {{ background-color: {bar_bg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.summary_label.setStyleSheet(
                f"color: {summary_fg}; font-size: {font_px('footnote')}px; margin-left: 8px; background: transparent;"
            )
            self.filter_count_label.setStyleSheet(
                f"color: {summary_fg}; font-size: {font_px('footnote')}px; padding: 0 4px; background: transparent;"
            )
            self.raw_highlighter.set_theme(dark)

            # Update existing tree item colors for theme switch
            for item in self._all_items:
                if item.data(0, _TRUNCATION_ITEM_ROLE):
                    item.setForeground(0, muted_fg)
                    continue
                kind = str(item.data(0, _TYPE_KIND_ROLE) or "")
                if kind:
                    self._apply_item_type_color(item, kind, dark)
        finally:
            self._updating_theme = False

    def _connect_theme_signal(self) -> None:
        if self._theme_connected:
            return
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True

    def _disconnect_theme_signal(self) -> None:
        if not self._theme_connected:
            return
        self._theme_connected = False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def closeEvent(self, event: Any) -> None:
        self.cleanup()
        super().closeEvent(event)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("DataErrorBanner")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(*insets("lg", "sm"))
        self.error_label = QLabel(self.error_banner)
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 1b. Explicit Truncation Indicator Banner
        self.truncation_banner = QFrame(self)
        self.truncation_banner.setObjectName("DataTruncationBanner")
        tb_warn_layout = QHBoxLayout(self.truncation_banner)
        tb_warn_layout.setContentsMargins(*insets("lg", "xs"))
        self.truncation_label = QLabel(
            tr("Structure truncated for performance — switch to Raw Source to inspect full file."),
            self.truncation_banner,
        )
        tb_warn_layout.addWidget(self.truncation_label)
        self.truncation_banner.hide()
        layout.addWidget(self.truncation_banner)

        # 2. Top Toolbar
        self.top_bar = QFrame(self)
        self.top_bar.setObjectName("DataTopBar")
        tb_layout = QHBoxLayout(self.top_bar)
        tb_layout.setContentsMargins(*insets("md", "xs"))
        tb_layout.setSpacing(space("sm"))

        self.filter_edit = QLineEdit(self.top_bar)
        filter_holder = (
            tr("Filter keys & values (⌘F)...")
            if sys.platform == "darwin"
            else tr("Filter keys & values (Ctrl+F)...")
        )
        self.filter_edit.setPlaceholderText(filter_holder)
        self.filter_edit.setClearButtonEnabled(True)
        tb_layout.addWidget(self.filter_edit, 1)

        self.filter_count_label = QLabel("", self.top_bar)
        self.filter_count_label.setObjectName("DataFilterCountLabel")
        self.filter_count_label.hide()
        tb_layout.addWidget(self.filter_count_label)

        self.btn_expand_all = QPushButton(tr("Expand All"), self.top_bar)
        tb_layout.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton(tr("Collapse All"), self.top_bar)
        tb_layout.addWidget(self.btn_collapse_all)

        self.btn_toggle_view = QPushButton(tr("Raw Source"), self.top_bar)
        self.btn_toggle_view.setCheckable(True)
        self.btn_toggle_view.setToolTip(tr("Toggle between structured Tree View and formatted Raw Source"))
        tb_layout.addWidget(self.btn_toggle_view)

        self.summary_label = QLabel("", self.top_bar)
        tb_layout.addWidget(self.summary_label)
        self._toolbar_overflow = OverflowController(self.top_bar)

        layout.addWidget(self.top_bar)

        # 3. View Stack (0 = Tree View, 1 = Formatted Raw Source)
        self.view_stack = QStackedWidget(self)
        layout.addWidget(self.view_stack, 1)

        # 3a. Main Tree Widget
        self.tree = QTreeWidget(self.view_stack)
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        self.tree.setAlternatingRowColors(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 240)
        self.tree.setColumnWidth(1, 380)

        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.tree.setFont(mono_font)
        self.view_stack.addWidget(self.tree)

        # 3b. Formatted Raw Source Viewer
        self.raw_viewer = CodeViewerWidget(self.view_stack)
        self.raw_viewer.setReadOnly(True)
        self.raw_viewer.setUndoRedoEnabled(False)
        self.raw_highlighter = PygmentsHighlighter(self.raw_viewer.document())
        self.view_stack.addWidget(self.raw_viewer)

        self._apply_theme()

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.btn_expand_all.clicked.connect(self._expand_all_nodes)
        self.btn_collapse_all.clicked.connect(self._collapse_to_root)
        self.btn_toggle_view.clicked.connect(self._on_toggle_view_clicked)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    def _retire_parse_worker(self) -> None:
        worker = self._parse_worker
        if worker is None:
            return
        self._parse_worker = None
        try:
            worker.blockSignals(True)
        except RuntimeError:
            return
        for sig_name in ("parsed", "failed"):
            sig = getattr(worker, sig_name, None)
            if sig is not None:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        sig.disconnect()
                    except (RuntimeError, TypeError):
                        pass
        worker.cancel()
        try:
            worker.requestInterruption()
        except RuntimeError:
            pass
        try:
            worker.setParent(None)
        except RuntimeError:
            pass
        try:
            if worker.isRunning():
                worker.blockSignals(False)
        except RuntimeError:
            pass
        retire_cancelled_thread(worker, 200)

    def show_search_bar(self) -> None:
        if self._is_raw_view:
            self.toggle_raw_view(False)
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def zoom_in(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_in()
            return
        font = self.tree.font()
        font.setPointSize(min(32, font.pointSize() + 1))
        self.tree.setFont(font)

    def zoom_out(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_out()
            return
        font = self.tree.font()
        font.setPointSize(max(8, font.pointSize() - 1))
        self.tree.setFont(font)

    def reset_zoom(self) -> None:
        if self._is_raw_view:
            self.raw_viewer.zoom_reset()
            return
        font = self.tree.font()
        font.setPointSize(11)
        self.tree.setFont(font)

    def toggle_raw_view(self, show_raw: Optional[bool] = None) -> None:
        """Switch between structured Tree View and syntax-highlighted Raw Source."""
        target = (not self._is_raw_view) if show_raw is None else bool(show_raw)
        self._is_raw_view = target
        self.btn_toggle_view.setChecked(target)
        self.btn_toggle_view.setText(tr("Tree View") if target else tr("Raw Source"))
        self.btn_expand_all.setEnabled(not target)
        self.btn_collapse_all.setEnabled(not target)

        if target:
            self._ensure_raw_source_loaded()
            self.view_stack.setCurrentIndex(1)
        else:
            self.view_stack.setCurrentIndex(0)

    def _on_toggle_view_clicked(self, checked: bool) -> None:
        self.toggle_raw_view(checked)

    def _ensure_raw_source_loaded(self) -> None:
        if self._raw_loaded or not self.filepath:
            return
        self._raw_loaded = True
        ext = os.path.splitext(self.filepath)[1].lower()
        try:
            with _open_regular_binary(self.filepath) as fh:
                raw = fh.read()
            formatted, lang = format_raw_source(raw, ext)
            self.raw_highlighter.set_theme(self._is_dark_theme())
            self.raw_highlighter.set_language(lang)
            self.raw_viewer.setPlainText(formatted)
        except Exception as exc:
            self.raw_viewer.setPlainText(safe_tr("Could not load raw source: %s", str(exc)))

    def _collapse_to_root(self) -> None:
        self.tree.collapseAll()
        self.tree.expandToDepth(0)

    def _expand_all_nodes(self) -> None:
        self._materialize_all_lazy_nodes()
        self.tree.expandAll()

    # ------------------------------------------------------------------
    # JSONPath, XPath, and Subtree Copy Helpers
    # ------------------------------------------------------------------

    def _item_segments(self, item: QTreeWidgetItem) -> tuple[str | int, ...]:
        segs = item.data(0, _SEGMENTS_ROLE)
        if isinstance(segs, tuple):
            return segs
        if isinstance(segs, list):
            return tuple(segs)
        return ()

    def get_item_jsonpath(self, item: QTreeWidgetItem) -> str:
        """Return a valid JSONPath expression (e.g. ``$['a.b'][0].name``) for *item*."""
        return format_jsonpath(self._item_segments(item))

    def get_item_xpath(self, item: QTreeWidgetItem) -> str:
        """Return a valid XPath expression (e.g. ``/root/item[1]/@id``) for *item*."""
        return format_xpath(self._item_segments(item))

    def _reconstruct_item_value(self, item: QTreeWidgetItem) -> Any:
        """Reconstruct a Python data subtree from *item* (including unexpanded lazy data)."""
        lazy_payload = item.data(0, _LAZY_DATA_ROLE)
        if lazy_payload is not None:
            return lazy_payload[0]

        kind = str(item.data(0, _TYPE_KIND_ROLE) or "")
        if kind == "object":
            result: dict[str, Any] = {}
            for i in range(item.childCount()):
                child = item.child(i)
                if child.data(0, _LAZY_SENTINEL_ROLE) or child.data(0, _TRUNCATION_ITEM_ROLE):
                    continue
                result[child.text(0)] = self._reconstruct_item_value(child)
            return result
        if kind == "array":
            arr: list[Any] = []
            for i in range(item.childCount()):
                child = item.child(i)
                if child.data(0, _LAZY_SENTINEL_ROLE) or child.data(0, _TRUNCATION_ITEM_ROLE):
                    continue
                arr.append(self._reconstruct_item_value(child))
            return arr

        scalar = item.data(0, _SCALAR_VALUE_ROLE)
        if kind == "null":
            return None
        if scalar is not None:
            return scalar
        return item.text(1)

    def get_item_subtree_text(self, item: QTreeWidgetItem) -> str:
        """Return serialized subtree text for *item*."""
        val = self._reconstruct_item_value(item)
        return serialize_subtree(val, self._data_format)

    def _show_context_menu(self, pos: Any) -> None:
        item = self.tree.itemAt(pos)
        if not item:
            return

        menu = QMenu(self)
        action_copy_val = QAction(tr("Copy Value"), menu)
        action_copy_val.triggered.connect(lambda: self._copy_to_clipboard(item.text(1)))
        menu.addAction(action_copy_val)

        action_copy_key = QAction(tr("Copy Key"), menu)
        action_copy_key.triggered.connect(lambda: self._copy_to_clipboard(item.text(0)))
        menu.addAction(action_copy_key)

        if self._data_format == "xml":
            xpath = self.get_item_xpath(item)
            action_copy_xpath = QAction(safe_tr("Copy XPath (%s)", xpath), menu)
            action_copy_xpath.triggered.connect(lambda: self._copy_to_clipboard(xpath))
            menu.addAction(action_copy_xpath)
        else:
            jsonpath = self.get_item_jsonpath(item)
            action_copy_jp = QAction(safe_tr("Copy JSONPath (%s)", jsonpath), menu)
            action_copy_jp.triggered.connect(lambda: self._copy_to_clipboard(jsonpath))
            menu.addAction(action_copy_jp)

        action_copy_subtree = QAction(tr("Copy Subtree"), menu)
        action_copy_subtree.triggered.connect(
            lambda: self._copy_to_clipboard(self.get_item_subtree_text(item))
        )
        menu.addAction(action_copy_subtree)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def _update_truncation_banner(self) -> None:
        if self._truncated:
            self.truncation_banner.show()
        else:
            self.truncation_banner.hide()

    # ------------------------------------------------------------------
    # Loading (sync for tiny files, background DataParseWorker for larger files)
    # ------------------------------------------------------------------

    def load(self, filepath: str, *, async_load: Optional[bool] = None) -> None:
        self._connect_theme_signal()
        self._load_generation += 1
        current_gen = self._load_generation
        self._retire_parse_worker()

        self.filepath = filepath
        self._is_loaded = True
        self._raw_loaded = False
        self.raw_viewer.clear()
        self.error_banner.hide()
        self.truncation_banner.hide()
        self.filter_count_label.hide()
        self.filter_count_label.setText("")
        self._last_filter_match_count = 0
        self.tree.clear()
        self._all_items.clear()
        self._total_nodes = 0
        self._truncated = False
        self.summary_label.setText("")

        try:
            st = os.stat(filepath)
        except OSError:
            self._show_error(tr("File is empty or missing."))
            return

        if not stat.S_ISREG(st.st_mode):
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
            return

        if st.st_size == 0:
            self._show_error(tr("File is empty or missing."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        if st.st_size > self.MAX_RENDER_SIZE:
            self._show_error(
                safe_tr(
                    "Could not parse file (%s): %s",
                    ext or os.path.basename(filepath),
                    f"File size ({st.st_size} bytes) exceeds render limit ({self.MAX_RENDER_SIZE} bytes)",
                )
            )
            return

        use_async = (
            async_load if async_load is not None else (st.st_size >= self.async_parse_threshold)
        )
        max_xml_nodes = max(100, self.MAX_TREE_NODES * 2)

        if use_async:
            self.summary_label.setText(tr("Loading…"))
            worker = DataParseWorker(
                generation=current_gen,
                filepath=filepath,
                ext=ext,
                max_structure_depth=MAX_STRUCTURE_DEPTH,
                max_xml_nodes=max_xml_nodes,
                json_loads=fast_json.loads,
                parent=self,
            )
            self._parse_worker = worker
            worker.parsed.connect(self._on_worker_parsed)
            worker.failed.connect(self._on_worker_failed)
            worker.start()
            return

        # Small file: parse synchronously so instant loads complete without thread latency
        try:
            with _open_regular_binary(filepath) as fh:
                raw = fh.read()
            data, fmt_key, parser_truncated = parse_data_bytes(
                raw,
                ext,
                max_structure_depth=MAX_STRUCTURE_DEPTH,
                max_xml_nodes=max_xml_nodes,
                json_loads=fast_json.loads,
            )
            self._populate_tree(data, fmt_key, parser_truncated)
        except _SpecialFileError:
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
        except ImportError:
            self._show_error(tr("YAML support requires 'pyyaml' library."))
        except Exception as exc:
            _log.warning("Failed to parse data file %s: %s", filepath, exc)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, str(exc)))

    def _on_worker_parsed(self, generation: int, data: Any, fmt_key: str, parser_truncated: bool) -> None:
        if generation != self._load_generation:
            return
        self._parse_worker = None
        ext = os.path.splitext(self.filepath)[1].lower() if self.filepath else ""
        try:
            self._populate_tree(data, fmt_key, parser_truncated)
        except Exception as exc:
            _log.warning("Failed to build data tree for %s: %s", self.filepath, exc)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, str(exc)))

    def _on_worker_failed(self, generation: int, error_message: str) -> None:
        if generation != self._load_generation:
            return
        self._parse_worker = None
        self.summary_label.setText("")
        self._show_error(error_message)

    def _populate_tree(self, data: Any, fmt_key: str, parser_truncated: bool) -> None:
        self._data_format = fmt_key
        self._truncated = bool(parser_truncated)

        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            root_item = self.tree.invisibleRootItem()
            self._build_tree(data, root_item, depth=0, path="")
            self.tree.expandToDepth(0)
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

        self._total_nodes = len(self._all_items)
        self._update_truncation_banner()
        self._update_summary_label()
        if self._is_raw_view:
            self._ensure_raw_source_loaded()

    def _parse_xml(self, source: Any) -> dict[str, Any]:
        """Convert XML stream/bytes to a nested dictionary/list structure."""
        raw = source.read() if hasattr(source, "read") else bytes(source)
        parsed, xml_trunc = parse_xml_bytes(
            raw,
            max_structure_depth=MAX_STRUCTURE_DEPTH,
            max_xml_nodes=max(100, self.MAX_TREE_NODES * 2),
        )
        if xml_trunc:
            self._truncated = True
        return parsed

    def _add_truncation_item(self, parent_item: QTreeWidgetItem, remaining: int) -> None:
        trunc_item = QTreeWidgetItem(parent_item, [safe_tr("... (%d more items)", remaining), "", ""])
        trunc_item.setData(0, _TRUNCATION_ITEM_ROLE, True)
        trunc_item.setForeground(0, self._muted_color())
        self._all_items.append(trunc_item)

    def _attach_lazy_placeholder(
        self,
        item: QTreeWidgetItem,
        container: Any,
        next_depth: int,
        curr_path: str,
        curr_segments: tuple[str | int, ...],
    ) -> None:
        item.setData(0, _LAZY_DATA_ROLE, (container, next_depth, curr_path, curr_segments))
        sentinel = QTreeWidgetItem(item, [tr("Loading…"), "", ""])
        sentinel.setData(0, _LAZY_SENTINEL_ROLE, True)

    def _materialize_item(self, item: QTreeWidgetItem) -> bool:
        """Populate children of a lazily deferred container *item* on demand."""
        payload = item.data(0, _LAZY_DATA_ROLE)
        if payload is None:
            return False

        # Release reference immediately before recursing
        item.setData(0, _LAZY_DATA_ROLE, None)
        for idx in range(item.childCount() - 1, -1, -1):
            child = item.child(idx)
            if child.data(0, _LAZY_SENTINEL_ROLE):
                item.takeChild(idx)

        container, next_depth, curr_path, curr_segments = payload
        self._build_tree(container, item, depth=next_depth, path=curr_path, segments=curr_segments)
        self._total_nodes = len(self._all_items)
        self._update_truncation_banner()
        self._update_summary_label()
        return True

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        """Populate children lazily when the user expands a deferred node."""
        if item.data(0, _LAZY_DATA_ROLE) is None:
            return
        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            self._materialize_item(item)
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

    def _materialize_all_lazy_nodes(self) -> None:
        """Materialize all deferred nodes (bounded by MAX_TREE_NODES) for Expand All / Filter."""
        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            idx = 0
            while idx < len(self._all_items) and len(self._all_items) < self.MAX_TREE_NODES:
                item = self._all_items[idx]
                if item.data(0, _LAZY_DATA_ROLE) is not None:
                    self._materialize_item(item)
                idx += 1
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

    def _build_tree(
        self,
        data: Any,
        parent_item: QTreeWidgetItem,
        depth: int,
        path: str,
        segments: tuple[str | int, ...] = (),
    ) -> None:
        if depth > MAX_STRUCTURE_DEPTH or len(self._all_items) >= self.MAX_TREE_NODES:
            if depth > MAX_STRUCTURE_DEPTH:
                self._truncated = True
            return

        max_preview_items = self.MAX_PREVIEW_ITEMS
        max_tree_nodes = self.MAX_TREE_NODES
        dark = self._is_dark_theme()

        if isinstance(data, dict):
            total_keys = len(data)
            for idx, (k, v) in enumerate(data.items()):
                if idx >= max_preview_items or len(self._all_items) >= max_tree_nodes:
                    remaining = total_keys - idx
                    if remaining > 0:
                        self._add_truncation_item(parent_item, remaining)
                    self._truncated = True
                    return
                key_str = str(k)
                curr_path = f"{path}.{key_str}" if path else key_str
                curr_segments = segments + (key_str,)
                type_lbl = _get_type_label(v)
                type_kind = get_type_kind(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [key_str, val_str, type_lbl])
                item.setData(0, _PATH_ROLE, curr_path)
                item.setData(0, _SEGMENTS_ROLE, curr_segments)
                item.setData(0, _TYPE_KIND_ROLE, type_kind)
                if not isinstance(v, (dict, list)):
                    item.setData(0, _SCALAR_VALUE_ROLE, v)
                self._apply_item_type_color(item, type_kind, dark)
                self._all_items.append(item)
                if isinstance(v, (dict, list)) and len(v) > 0:
                    if depth + 1 >= self.lazy_expand_depth:
                        self._attach_lazy_placeholder(item, v, depth + 1, curr_path, curr_segments)
                    else:
                        self._build_tree(v, item, depth + 1, curr_path, curr_segments)
        elif isinstance(data, list):
            total_elems = len(data)
            for i, v in enumerate(data):
                if i >= max_preview_items or len(self._all_items) >= max_tree_nodes:
                    remaining = total_elems - i
                    if remaining > 0:
                        self._add_truncation_item(parent_item, remaining)
                    self._truncated = True
                    return
                curr_path = f"{path}[{i}]"
                curr_segments = segments + (i,)
                type_lbl = _get_type_label(v)
                type_kind = get_type_kind(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [f"[{i}]", val_str, type_lbl])
                item.setData(0, _PATH_ROLE, curr_path)
                item.setData(0, _SEGMENTS_ROLE, curr_segments)
                item.setData(0, _TYPE_KIND_ROLE, type_kind)
                if not isinstance(v, (dict, list)):
                    item.setData(0, _SCALAR_VALUE_ROLE, v)
                self._apply_item_type_color(item, type_kind, dark)
                self._all_items.append(item)
                if isinstance(v, (dict, list)) and len(v) > 0:
                    if depth + 1 >= self.lazy_expand_depth:
                        self._attach_lazy_placeholder(item, v, depth + 1, curr_path, curr_segments)
                    else:
                        self._build_tree(v, item, depth + 1, curr_path, curr_segments)
        else:
            type_kind = get_type_kind(data)
            val_str = "null" if data is None else str(data)
            item = QTreeWidgetItem(parent_item, ["", val_str, _get_type_label(data)])
            item.setData(0, _PATH_ROLE, path)
            item.setData(0, _SEGMENTS_ROLE, segments)
            item.setData(0, _TYPE_KIND_ROLE, type_kind)
            item.setData(0, _SCALAR_VALUE_ROLE, data)
            self._apply_item_type_color(item, type_kind, dark)
            self._all_items.append(item)

    def _apply_filter(self) -> None:
        query = self.filter_edit.text().strip().lower()
        if not query:
            self._last_filter_match_count = 0
            self.filter_count_label.setText("")
            self.filter_count_label.hide()
            for item in self._all_items:
                item.setHidden(False)
            return

        self._materialize_all_lazy_nodes()
        match_count = 0

        def check_item(item: QTreeWidgetItem) -> bool:
            nonlocal match_count
            if item.data(0, _LAZY_SENTINEL_ROLE):
                return False
            k = item.text(0).lower()
            v = item.text(1).lower()
            t = item.text(2).lower()
            self_match = (query in k) or (query in v) or (query in t)
            if self_match and not item.data(0, _TRUNCATION_ITEM_ROLE):
                match_count += 1

            child_matched = False
            for i in range(item.childCount()):
                child = item.child(i)
                if check_item(child):
                    child_matched = True

            visible = self_match or child_matched
            item.setHidden(not visible)
            if child_matched:
                item.setExpanded(True)
            return visible

        updates_enabled = self.tree.updatesEnabled()
        self.tree.setUpdatesEnabled(False)
        try:
            root = self.tree.invisibleRootItem()
            for i in range(root.childCount()):
                check_item(root.child(i))
        finally:
            self.tree.setUpdatesEnabled(updates_enabled)

        self._last_filter_match_count = match_count
        self.filter_count_label.setText(safe_tr("%d matches", match_count))
        self.filter_count_label.show()

    def _update_summary_label(self) -> None:
        if self._total_nodes > 0 or (self._is_loaded and not self.error_banner.isVisible()):
            self.summary_label.setText(safe_tr("%d items", self._total_nodes))
        else:
            self.summary_label.setText("")

    def cleanup(self) -> None:
        super().cleanup()
        self._load_generation += 1
        self._retire_parse_worker()
        self._disconnect_theme_signal()
        self.filter_edit.clear()
        self.filter_count_label.setText("")
        self.filter_count_label.hide()
        self._last_filter_match_count = 0
        self.truncation_banner.hide()
        self.tree.clear()
        self.raw_viewer.clear()
        self._all_items.clear()
        self._total_nodes = 0
        self._truncated = False
        self._raw_loaded = False
        self.summary_label.setText("")

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        filter_holder = (
            tr("Filter keys & values (⌘F)...")
            if sys.platform == "darwin"
            else tr("Filter keys & values (Ctrl+F)...")
        )
        self.filter_edit.setPlaceholderText(filter_holder)
        self.btn_expand_all.setText(tr("Expand All"))
        self.btn_collapse_all.setText(tr("Collapse All"))
        self.btn_toggle_view.setText(tr("Tree View") if self._is_raw_view else tr("Raw Source"))
        self.btn_toggle_view.setToolTip(
            tr("Toggle between structured Tree View and formatted Raw Source")
        )
        self.truncation_label.setText(
            tr("Structure truncated for performance — switch to Raw Source to inspect full file.")
        )
        if self.filter_edit.text().strip():
            self.filter_count_label.setText(safe_tr("%d matches", self._last_filter_match_count))
        if self._total_nodes > 0:
            self._update_summary_label()
