"""DataPanel — Hierarchical structured data viewer for JSON, TOML, YAML, XML, and Plist files."""
from __future__ import annotations

import io
import json
import logging
import os
import plistlib
import stat
import sys
import warnings
from typing import Any, BinaryIO, Optional

from PySide6.QtCore import QEvent, Qt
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
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import ThemeManager
from ..overflow_toolbar import OverflowController
from .base_panel import BaseViewerPanel, ViewerCapabilities
from atbcmder.core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)

MAX_STRUCTURE_DEPTH = 50
MAX_TREE_NODES = 10_000
MAX_PREVIEW_ITEMS = 1000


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
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, (int, float)):
        return "number"
    if isinstance(val, str):
        return "string"
    if isinstance(val, dict):
        return f"object ({len(val)})"
    if isinstance(val, list):
        return f"array ({len(val)})"
    return type(val).__name__


class DataPanel(BaseViewerPanel):
    """Panel providing tree structure inspection for JSON, TOML, YAML, XML, and Plist files."""

    # Parsing and QTreeWidget construction run on the GUI thread; larger files open in TextPanel.
    MAX_RENDER_SIZE: int = 5 * 1024 * 1024
    MAX_TREE_NODES: int = MAX_TREE_NODES
    MAX_PREVIEW_ITEMS: int = MAX_PREVIEW_ITEMS

    SUPPORTED_EXTENSIONS = frozenset({".json", ".toml", ".yaml", ".yml", ".xml", ".plist"})

    CAPABILITIES = ViewerCapabilities.SEARCH | ViewerCapabilities.ZOOM | ViewerCapabilities.EDIT_HANDOFF

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DataPanel")

        self._all_items: list[QTreeWidgetItem] = []
        self._total_nodes: int = 0
        self._truncated: bool = False
        self._updating_theme: bool = False
        self._theme_connected: bool = False

        self._setup_ui()
        self._connect_signals()

    def _is_dark_theme(self) -> bool:
        if ThemeManager.instance().is_dark():
            return True
        app = QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            return True
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self) -> None:
        """Apply theme-aware colors to error banner, toolbar, and labels."""
        if self._updating_theme:
            return
        self._updating_theme = True
        try:
            dark = self._is_dark_theme()
            if dark:
                err_bg, err_border, err_fg = "#3b1d20", "#7f2f35", "#ffb4ab"
                bar_bg, bar_border = "#25272b", "#3a3d42"
                summary_fg = "#a7a7ad"
            else:
                err_bg, err_border, err_fg = "#ffebe9", "#ff8182", "#cf222e"
                bar_bg, bar_border = "#f6f8fa", "#d0d7de"
                summary_fg = "#57606a"

            self.error_banner.setStyleSheet(
                f"QFrame#DataErrorBanner {{ background-color: {err_bg}; border-bottom: 1px solid {err_border}; }}"
            )
            self.error_label.setStyleSheet(f"color: {err_fg}; font-weight: 500; background: transparent;")
            self.top_bar.setStyleSheet(
                f"QFrame#DataTopBar {{ background-color: {bar_bg}; border-bottom: 1px solid {bar_border}; }}"
            )
            self.summary_label.setStyleSheet(
                f"color: {summary_fg}; font-size: {font_px('footnote')}px; margin-left: 8px; background: transparent;"
            )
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

    def closeEvent(self, event) -> None:
        self._disconnect_theme_signal()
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

        # 2. Top Toolbar
        self.top_bar = QFrame(self)
        self.top_bar.setObjectName("DataTopBar")
        tb_layout = QHBoxLayout(self.top_bar)
        tb_layout.setContentsMargins(*insets("md", "xs"))
        tb_layout.setSpacing(space("sm"))

        self.filter_edit = QLineEdit(self.top_bar)
        filter_holder = tr("Filter keys & values (⌘F)...") if sys.platform == "darwin" else tr("Filter keys & values (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.filter_edit.setClearButtonEnabled(True)
        tb_layout.addWidget(self.filter_edit, 1)

        self.btn_expand_all = QPushButton(tr("Expand All"), self.top_bar)
        tb_layout.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton(tr("Collapse All"), self.top_bar)
        tb_layout.addWidget(self.btn_collapse_all)

        self.summary_label = QLabel("", self.top_bar)
        tb_layout.addWidget(self.summary_label)
        self._toolbar_overflow = OverflowController(self.top_bar)

        layout.addWidget(self.top_bar)

        # 3. Main Tree Widget
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        self.tree.setAlternatingRowColors(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 240)
        self.tree.setColumnWidth(1, 380)

        # Monospace font for values
        mono_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono_font.setPointSize(11)
        self.tree.setFont(mono_font)

        layout.addWidget(self.tree, 1)
        self._apply_theme()

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.btn_expand_all.clicked.connect(self.tree.expandAll)
        self.btn_collapse_all.clicked.connect(self._collapse_to_root)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)
        self._connect_theme_signal()

    def show_search_bar(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def zoom_in(self) -> None:
        font = self.tree.font()
        font.setPointSize(min(32, font.pointSize() + 1))
        self.tree.setFont(font)

    def zoom_out(self) -> None:
        font = self.tree.font()
        font.setPointSize(max(8, font.pointSize() - 1))
        self.tree.setFont(font)

    def reset_zoom(self) -> None:
        font = self.tree.font()
        font.setPointSize(11)
        self.tree.setFont(font)

    def _collapse_to_root(self) -> None:
        self.tree.collapseAll()
        self.tree.expandToDepth(0)

    def _show_context_menu(self, pos) -> None:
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

        path = item.data(0, Qt.ItemDataRole.UserRole)
        if path:
            action_copy_path = QAction(safe_tr("Copy Path (%s)", str(path)), menu)
            action_copy_path.triggered.connect(lambda: self._copy_to_clipboard(str(path)))
            menu.addAction(action_copy_path)

        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _copy_to_clipboard(self, text: str) -> None:
        if text:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(text)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_banner.show()

    def load(self, filepath: str) -> None:
        self._connect_theme_signal()
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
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

        try:
            if ext == ".json":
                with _open_regular_binary(filepath) as f:
                    data = json.loads(f.read().decode("utf-8", errors="replace"))
            elif ext == ".toml":
                try:
                    import tomllib
                except ImportError:
                    import tomli as tomllib  # type: ignore
                with _open_regular_binary(filepath) as f:
                    data = tomllib.load(f)
            elif ext in (".yaml", ".yml"):
                try:
                    import yaml
                    with _open_regular_binary(filepath) as f:
                        data = yaml.safe_load(f.read().decode("utf-8", errors="replace"))
                except ImportError:
                    self._show_error(tr("YAML support requires 'pyyaml' library."))
                    return
            elif ext == ".plist":
                with _open_regular_binary(filepath) as f:
                    data = plistlib.load(f)
            elif ext == ".xml":
                with _open_regular_binary(filepath) as f:
                    data = self._parse_xml(f)
            else:
                with _open_regular_binary(filepath) as f:
                    data = json.loads(f.read().decode("utf-8", errors="replace"))

            updates_enabled = self.tree.updatesEnabled()
            self.tree.setUpdatesEnabled(False)
            try:
                root_item = self.tree.invisibleRootItem()
                self._build_tree(data, root_item, depth=0, path="")
                self.tree.expandToDepth(1)
            finally:
                self.tree.setUpdatesEnabled(updates_enabled)

            self._total_nodes = len(self._all_items)
            self._update_summary_label()

        except _SpecialFileError:
            self._show_error(safe_tr("Skipped special file '%s': not a regular file", filepath))
        except Exception as e:
            _log.warning("Failed to parse data file %s: %s", filepath, e)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, str(e)))

    def _parse_xml(self, source: Any) -> dict[str, Any]:
        """Convert XML Document to a nested dictionary/list structure with depth and node caps."""
        import defusedxml.ElementTree as ET

        tree = ET.parse(source)
        root = tree.getroot()
        node_budget = [0]
        max_xml_nodes = max(100, self.MAX_TREE_NODES * 2)

        def elem_to_dict(elem: Any, depth: int = 0) -> Any:
            node_budget[0] += 1
            if depth > MAX_STRUCTURE_DEPTH or node_budget[0] > max_xml_nodes:
                return (elem.text or "").strip()

            node: dict[str, Any] = {}
            if elem.attrib:
                for k, v in elem.attrib.items():
                    node[f"@{k}"] = v

            text = (elem.text or "").strip()
            children = list(elem)
            if not children:
                if node:
                    if text:
                        node["#text"] = text
                    return node
                return text

            child_map: dict[str, list[Any]] = {}
            for child in children:
                if node_budget[0] > max_xml_nodes:
                    break
                child_map.setdefault(child.tag, []).append(elem_to_dict(child, depth + 1))

            for tag, items in child_map.items():
                if len(items) == 1:
                    node[tag] = items[0]
                else:
                    node[tag] = items

            if text:
                node["#text"] = text
            return node

        return {root.tag: elem_to_dict(root, 0)}

    def _add_truncation_item(self, parent_item: QTreeWidgetItem, remaining: int) -> None:
        trunc_item = QTreeWidgetItem(parent_item, [safe_tr("... (%d more items)", remaining), "", ""])
        muted = QColor("#98989d") if self._is_dark_theme() else QColor("#6e7781")
        trunc_item.setForeground(0, muted)
        self._all_items.append(trunc_item)

    def _build_tree(self, data: Any, parent_item: QTreeWidgetItem, depth: int, path: str) -> None:
        if depth > MAX_STRUCTURE_DEPTH or len(self._all_items) >= self.MAX_TREE_NODES:
            return

        max_preview_items = self.MAX_PREVIEW_ITEMS
        max_tree_nodes = self.MAX_TREE_NODES

        if isinstance(data, dict):
            total_keys = len(data)
            for idx, (k, v) in enumerate(data.items()):
                if idx >= max_preview_items or len(self._all_items) >= max_tree_nodes:
                    remaining = total_keys - idx
                    if remaining > 0:
                        self._add_truncation_item(parent_item, remaining)
                    self._truncated = True
                    return
                curr_path = f"{path}.{k}" if path else str(k)
                type_lbl = _get_type_label(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [str(k), val_str, type_lbl])
                item.setData(0, Qt.ItemDataRole.UserRole, curr_path)
                self._all_items.append(item)
                if isinstance(v, (dict, list)):
                    self._build_tree(v, item, depth + 1, curr_path)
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
                type_lbl = _get_type_label(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [f"[{i}]", val_str, type_lbl])
                item.setData(0, Qt.ItemDataRole.UserRole, curr_path)
                self._all_items.append(item)
                if isinstance(v, (dict, list)):
                    self._build_tree(v, item, depth + 1, curr_path)
        else:
            item = QTreeWidgetItem(parent_item, ["", str(data), _get_type_label(data)])
            item.setData(0, Qt.ItemDataRole.UserRole, path)
            self._all_items.append(item)

    def _apply_filter(self) -> None:
        query = self.filter_edit.text().strip().lower()
        if not query:
            for item in self._all_items:
                item.setHidden(False)
            return

        def check_item(item: QTreeWidgetItem) -> bool:
            k = item.text(0).lower()
            v = item.text(1).lower()
            t = item.text(2).lower()
            self_match = (query in k) or (query in v) or (query in t)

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

        self.tree.setUpdatesEnabled(False)
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            check_item(root.child(i))
        self.tree.setUpdatesEnabled(True)

    def _update_summary_label(self) -> None:
        if self._total_nodes > 0 or self._is_loaded and not self.error_banner.isVisible():
            self.summary_label.setText(safe_tr("%d items", self._total_nodes))
        else:
            self.summary_label.setText("")

    def cleanup(self) -> None:
        super().cleanup()
        self._disconnect_theme_signal()
        self.filter_edit.clear()
        self.tree.clear()
        self._all_items.clear()
        self._total_nodes = 0
        self._truncated = False
        self.summary_label.setText("")

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        filter_holder = tr("Filter keys & values (⌘F)...") if sys.platform == "darwin" else tr("Filter keys & values (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.btn_expand_all.setText(tr("Expand All"))
        self.btn_collapse_all.setText(tr("Collapse All"))
        if self._total_nodes > 0:
            self._update_summary_label()
