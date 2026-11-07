"""DataPanel — Hierarchical structured data viewer for JSON, TOML, YAML, XML, and Plist files."""
from __future__ import annotations

import html
import json
import logging
import os
import plistlib
import sys
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QClipboard, QFontDatabase, QKeySequence, QShortcut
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
from .base_panel import BaseViewerPanel

_log = logging.getLogger(__name__)

MAX_STRUCTURE_DEPTH = 50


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

    SUPPORTED_EXTENSIONS = frozenset({".json", ".toml", ".yaml", ".yml", ".xml", ".plist"})

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("DataPanel")

        self._all_items: list[QTreeWidgetItem] = []

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 1. Error Banner
        self.error_banner = QFrame(self)
        self.error_banner.setObjectName("DataErrorBanner")
        self.error_banner.setStyleSheet("background-color: #ffebe9; border-bottom: 1px solid #ff8182;")
        eb_layout = QHBoxLayout(self.error_banner)
        eb_layout.setContentsMargins(12, 6, 12, 6)
        self.error_label = QLabel(self.error_banner)
        self.error_label.setStyleSheet("color: #cf222e; font-weight: 500;")
        eb_layout.addWidget(self.error_label)
        self.error_banner.hide()
        layout.addWidget(self.error_banner)

        # 2. Top Toolbar
        top_bar = QFrame(self)
        top_bar.setStyleSheet("background-color: #f6f8fa; border-bottom: 1px solid #d0d7de;")
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(8, 4, 8, 4)
        tb_layout.setSpacing(6)

        self.filter_edit = QLineEdit(top_bar)
        filter_holder = tr("Filter keys & values (⌘F)...") if sys.platform == "darwin" else tr("Filter keys & values (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.filter_edit.setClearButtonEnabled(True)
        tb_layout.addWidget(self.filter_edit, 1)

        self.btn_expand_all = QPushButton(tr("Expand All"), top_bar)
        tb_layout.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton(tr("Collapse All"), top_bar)
        tb_layout.addWidget(self.btn_collapse_all)

        self.summary_label = QLabel("", top_bar)
        self.summary_label.setStyleSheet("color: #57606a; font-size: 12px; margin-left: 8px;")
        tb_layout.addWidget(self.summary_label)

        layout.addWidget(top_bar)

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

    def _connect_signals(self) -> None:
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.btn_expand_all.clicked.connect(self.tree.expandAll)
        self.btn_collapse_all.clicked.connect(self._collapse_to_root)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)

        QShortcut(QKeySequence.StandardKey.Find, self, self.show_search_bar)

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
        self.filepath = filepath
        self._is_loaded = True
        self.error_banner.hide()
        self.tree.clear()
        self._all_items.clear()
        self.summary_label.setText("")

        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            self._show_error(tr("File is empty or missing."))
            return

        ext = os.path.splitext(filepath)[1].lower()
        try:
            if ext == ".json":
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    data = json.load(f)
            elif ext == ".toml":
                try:
                    import tomllib
                except ImportError:
                    import tomli as tomllib  # type: ignore
                with open(filepath, "rb") as f:
                    data = tomllib.load(f)
            elif ext in (".yaml", ".yml"):
                try:
                    import yaml
                    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                        data = yaml.safe_load(f)
                except ImportError:
                    self._show_error(tr("YAML support requires 'pyyaml' library."))
                    return
            elif ext == ".plist":
                with open(filepath, "rb") as f:
                    data = plistlib.load(f)
            elif ext == ".xml":
                data = self._parse_xml(filepath)
            else:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    data = json.load(f)

            updates_enabled = self.tree.updatesEnabled()
            self.tree.setUpdatesEnabled(False)
            try:
                root_item = self.tree.invisibleRootItem()
                self._build_tree(data, root_item, depth=0, path="")
                self.tree.expandToDepth(1)
            finally:
                self.tree.setUpdatesEnabled(updates_enabled)

            total_nodes = len(self._all_items)
            self.summary_label.setText(safe_tr("%d items", total_nodes))

        except Exception as e:
            _log.warning("Failed to parse data file %s: %s", filepath, e)
            self._show_error(safe_tr("Could not parse file (%s): %s", ext, str(e)))

    def _parse_xml(self, filepath: str) -> dict[str, Any]:
        """Convert XML Document to a nested dictionary/list structure."""
        import xml.etree.ElementTree as ET

        tree = ET.parse(filepath)
        root = tree.getroot()

        def elem_to_dict(elem: ET.Element) -> Any:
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
                child_map.setdefault(child.tag, []).append(elem_to_dict(child))

            for tag, items in child_map.items():
                if len(items) == 1:
                    node[tag] = items[0]
                else:
                    node[tag] = items

            if text:
                node["#text"] = text
            return node

        return {root.tag: elem_to_dict(root)}

    def _build_tree(self, data: Any, parent_item: QTreeWidgetItem, depth: int, path: str) -> None:
        if depth > MAX_STRUCTURE_DEPTH:
            return

        if isinstance(data, dict):
            for k, v in data.items():
                curr_path = f"{path}.{k}" if path else str(k)
                type_lbl = _get_type_label(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [str(k), val_str, type_lbl])
                item.setData(0, Qt.ItemDataRole.UserRole, curr_path)
                self._all_items.append(item)
                if isinstance(v, (dict, list)):
                    self._build_tree(v, item, depth + 1, curr_path)
        elif isinstance(data, list):
            max_preview_items = 1000
            for i, v in enumerate(data[:max_preview_items]):
                curr_path = f"{path}[{i}]"
                type_lbl = _get_type_label(v)
                val_str = "" if isinstance(v, (dict, list)) else ("null" if v is None else str(v))
                item = QTreeWidgetItem(parent_item, [f"[{i}]", val_str, type_lbl])
                item.setData(0, Qt.ItemDataRole.UserRole, curr_path)
                self._all_items.append(item)
                if isinstance(v, (dict, list)):
                    self._build_tree(v, item, depth + 1, curr_path)
            if len(data) > max_preview_items:
                remaining = len(data) - max_preview_items
                trunc_item = QTreeWidgetItem(parent_item, [safe_tr("... (%d more items)", remaining), "", ""])
                trunc_item.setForeground(0, Qt.GlobalColor.gray)
                self._all_items.append(trunc_item)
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

    def cleanup(self) -> None:
        self.filter_edit.clear()
        self.tree.clear()
        self._all_items.clear()
        self.summary_label.setText("")

    def retranslate_ui(self) -> None:
        self.tree.setHeaderLabels([tr("Key / Node"), tr("Value"), tr("Type")])
        filter_holder = tr("Filter keys & values (⌘F)...") if sys.platform == "darwin" else tr("Filter keys & values (Ctrl+F)...")
        self.filter_edit.setPlaceholderText(filter_holder)
        self.btn_expand_all.setText(tr("Expand All"))
        self.btn_collapse_all.setText(tr("Collapse All"))
