"""Disk Usage Analyzer Panel with synchronized Tree and Squarified Treemap views.

Provides interactive disk visualization, size distribution breakdown, actionable cleanup
insights, and direct integration with ATBCmder panels and macOS Finder.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import weakref
from typing import Optional
from shiboken6 import isValid as shiboken_is_valid

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    Qt,
    QThread,
    Signal,
)
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QFileIconProvider,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextEdit,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from atbcmder.ui.system_tools.translation import remember_translation, retranslate_widgets
from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.utils.path_utils import expand_user
from atbcmder.utils.qt_utils import safe_disconnect
from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree, format_bytes
from atbcmder.ui.dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from atbcmder.ui.system_tools.treemap_widget import TreemapWidget
from atbcmder.ui.theme_binding import bind_style
from atbcmder.core.theme_metrics import insets, space
from ..in_window_feedback import notify_in_window

logger = logging.getLogger(__name__)
_INVALID_INDEX = QModelIndex()


class DiskTreeNode:
    """Internal hierarchical node for DiskTreeModel."""

    __slots__ = (
        "node",
        "parent",
        "children",
        "row_idx",
        "total_bytes",
        "__weakref__",
    )

    def __init__(
        self,
        node: AnalyzeNode | None = None,
        parent: DiskTreeNode | None = None,
        row_idx: int = 0,
        total_bytes: int = 0,
    ) -> None:
        self.node = node
        self.parent = parent
        self.children: list[DiskTreeNode] = []
        self.row_idx = row_idx
        self.total_bytes = total_bytes

    def clear(self) -> None:
        """Recursively break parent-child reference cycles."""
        for child in self.children:
            child.clear()
            child.parent = None
        self.children.clear()
        self.parent = None
        self.node = None

    def child_count(self) -> int:
        return len(self.children)

    def child(self, row: int) -> DiskTreeNode | None:
        if 0 <= row < len(self.children):
            return self.children[row]
        return None

    def row(self) -> int:
        return self.row_idx

    def sort_children(self, column: int, order: Qt.SortOrder) -> None:
        """Sort children in place and update child row indices."""
        reverse = order == Qt.SortOrder.DescendingOrder

        def _sort_key(item: DiskTreeNode):
            if not item.node:
                return "" if column == 0 else 0
            if column == 0:
                name = os.path.basename(item.node.path) or item.node.path
                return name.lower()
            elif column in (1, 2):
                return item.node.bytes
            return item.node.path.lower()

        self.children.sort(key=_sort_key, reverse=reverse)
        for idx, child in enumerate(self.children):
            child.row_idx = idx
            child.sort_children(column, order)


class DiskTreeModel(QAbstractItemModel):
    """Hierarchical QAbstractItemModel for displaying disk analysis nodes."""

    HEADERS = [tr("Name"), tr("Size"), tr("% of Total")]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.root_node = DiskTreeNode()
        self._total_bytes: int = 0
        self._sort_column: int = 1
        self._sort_order: Qt.SortOrder = Qt.SortOrder.DescendingOrder
        self._icon_provider = QFileIconProvider()

    def clear(self) -> None:
        """Break all node cycles and reset the model."""
        self.beginResetModel()
        self.root_node.clear()
        self._total_bytes = 0
        self.endResetModel()

    def set_tree(self, tree: AnalyzeTree | None) -> None:
        """Build model hierarchy from an AnalyzeTree."""
        self.beginResetModel()
        self.root_node.clear()
        self._total_bytes = tree.total_bytes if tree else 0
        self.root_node = DiskTreeNode(total_bytes=self._total_bytes)

        if tree and tree.nodes:
            self._build_subtree(tree.nodes, self.root_node, self._total_bytes)
            self.root_node.sort_children(self._sort_column, self._sort_order)

        self.endResetModel()

    def _build_subtree(
        self,
        nodes: list[AnalyzeNode],
        parent_item: DiskTreeNode,
        total_bytes: int,
    ) -> None:
        for idx, node in enumerate(nodes):
            child_item = DiskTreeNode(
                node=node,
                parent=parent_item,
                row_idx=idx,
                total_bytes=total_bytes,
            )
            parent_item.children.append(child_item)
            if node.children:
                self._build_subtree(node.children, child_item, total_bytes)

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        if parent.column() > 0:
            return 0
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        return parent_node.child_count() if parent_node else 0

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 3

    def index(self, row: int, column: int, parent: QModelIndex = _INVALID_INDEX) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        parent_node = parent.internalPointer() if parent.isValid() else self.root_node
        child_node = parent_node.child(row)
        if child_node:
            return self.createIndex(row, column, child_node)
        return QModelIndex()

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()
        child_node: DiskTreeNode = index.internalPointer()
        parent_node = child_node.parent
        if parent_node is None or parent_node == self.root_node:
            return QModelIndex()
        return self.createIndex(parent_node.row(), 0, parent_node)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        node_item: DiskTreeNode = index.internalPointer()
        node = node_item.node
        if not node:
            return None

        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return os.path.basename(node.path) or node.path
            elif col == 1:
                return format_bytes(node.bytes)
            elif col == 2:
                if self._total_bytes > 0:
                    pct = (node.bytes / self._total_bytes) * 100
                    return f"{pct:.1f}%"
                return "0.0%"

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (1, 2):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        elif role == Qt.ItemDataRole.DecorationRole and col == 0:
            try:
                from ...core.fs_icons import system_icon
                return system_icon(not node.is_file)
            except Exception:  # Icon is decorative; show the row without one.
                return None

        elif role == Qt.ItemDataRole.UserRole:
            if col == 0:
                return node.path
            elif col == 1:
                return node.bytes
            elif col == 2:
                return (node.bytes / self._total_bytes) if self._total_bytes > 0 else 0.0

        return None

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        """Sort nodes by specified column and remap persistent indexes."""
        self._sort_column = column
        self._sort_order = order
        self.layoutAboutToBeChanged.emit()
        old_indexes = self.persistentIndexList()
        nodes = [idx.internalPointer() for idx in old_indexes]
        self.root_node.sort_children(column, order)
        if old_indexes:
            new_indexes = [
                self.createIndex(node.row(), old_idx.column(), node)
                if node is not None and node is not self.root_node and old_idx.isValid()
                else QModelIndex()
                for old_idx, node in zip(old_indexes, nodes, strict=True)
            ]
            self.changePersistentIndexList(old_indexes, new_indexes)
        self.layoutChanged.emit()

    def index_for_path(self, path: str) -> QModelIndex:
        """Find QModelIndex corresponding to given file or directory path."""
        if not path:
            return QModelIndex()

        def _dfs(node: DiskTreeNode) -> DiskTreeNode | None:
            for child in node.children:
                if child.node and child.node.path == path:
                    return child
                found = _dfs(child)
                if found:
                    return found
            return None

        target = _dfs(self.root_node)
        if target:
            return self.createIndex(target.row(), 0, target)
        return QModelIndex()


class DiskAnalyzePanel(QDialog):
    """Disk Usage Analyzer Dialog with synchronized Tree and Treemap views."""

    open_in_panel_requested = Signal(str)

    def __init__(
        self,
        target_path: str = "",
        parent: Optional[QWidget] = None,
        auto_start: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.target_path = os.path.abspath(expand_user(target_path)) if target_path else os.getcwd()
        self._current_tree: AnalyzeTree | None = None
        self._bridge_connected = False
        self._theme_connected = False
        self._trash_worker: Optional[QThread] = None
        self._trash_dialog: Optional[QDialog] = None

        self._init_ui()
        self._apply_theme_colors()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True
        self._connect_bridge_signals()
        from atbcmder.core.i18n import on_language_changed
        panel_ref = weakref.ref(self)
        active = [True]

        def _on_lang(_lang: str) -> None:
            panel = panel_ref()
            if panel is not None and shiboken_is_valid(panel):
                panel.retranslate_ui()

        unsub = on_language_changed(_on_lang)

        def _disconnect_i18n(*_args: object) -> None:
            if active[0]:
                active[0] = False
                unsub()

        self._unsubscribe_i18n = _disconnect_i18n
        self.destroyed.connect(_disconnect_i18n)

        # If auto_start requested and valid path is given, start analysis
        if auto_start and self.target_path and os.path.exists(self.target_path):
            self.start_analyze(self.target_path)

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def _init_ui(self) -> None:
        """Construct header, top control card, splitter (tree + treemap), and bottom panel."""
        self.setWindowTitle(tr("Disk Usage Analyzer"))
        self.resize(1020, 680)
        self.setMinimumSize(720, 480)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*insets("window"))
        main_layout.setSpacing(space("md"))

        # Header bar
        self._header_bar = DialogHeaderBar(
            symbol_name="drive",
            title=tr("Disk Usage Analyzer"),
            subtitle=self.target_path,
            parent=self,
        )
        main_layout.addWidget(self._header_bar)

        # ------------------------------------------------------------------
        # 1. Top Card: Path input + Browse + Analyze + Refresh + Progress
        # ------------------------------------------------------------------
        self._controls_card = DialogCardFrame(self)
        controls_card_layout = QVBoxLayout(self._controls_card)
        controls_card_layout.setContentsMargins(*insets("md", "sm"))
        controls_card_layout.setSpacing(space("sm"))

        top_bar = QHBoxLayout()
        top_bar.setSpacing(space("md"))

        lbl_path = remember_translation(QLabel(tr("Path:"), self._controls_card), 'Path:')
        lbl_path.setFont(QFont("", -1, QFont.Weight.Bold))
        bind_style(lbl_path, "color: {text}; font-weight: 600;")
        top_bar.addWidget(lbl_path)

        self.path_bar = QLineEdit(self._controls_card)
        self.path_bar.setText(self.target_path)
        self.path_bar.setPlaceholderText(tr("Enter path to analyze..."))
        self.path_bar.returnPressed.connect(lambda: self.start_analyze())
        top_bar.addWidget(self.path_bar, 1)

        self.btn_browse = remember_translation(QPushButton(tr("Browse..."), self._controls_card), 'Browse...')
        self.btn_browse.clicked.connect(self._on_browse_clicked)
        top_bar.addWidget(self.btn_browse)

        self.btn_analyze = remember_translation(QPushButton(tr("Analyze"), self._controls_card), 'Analyze')
        self.btn_analyze.setDefault(True)
        self.btn_analyze.clicked.connect(lambda: self.start_analyze())
        top_bar.addWidget(self.btn_analyze)

        self.btn_refresh = remember_translation(QPushButton(tr("Refresh"), self._controls_card), 'Refresh')
        self.btn_refresh.clicked.connect(lambda: self.start_analyze())
        top_bar.addWidget(self.btn_refresh)

        controls_card_layout.addLayout(top_bar)

        # Progress bar & status line
        progress_layout = QHBoxLayout()
        progress_layout.setSpacing(space("md"))
        self.progress_bar = QProgressBar(self._controls_card)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_bar, 1)

        self.status_label = remember_translation(QLabel(tr("Ready"), self._controls_card), 'Ready')
        progress_layout.addWidget(self.status_label)
        controls_card_layout.addLayout(progress_layout)
        main_layout.addWidget(self._controls_card)

        # ------------------------------------------------------------------
        # 2. Middle Splitter: QTreeView on left, TreemapWidget on right
        # ------------------------------------------------------------------
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # Left: Tree view
        self.tree_view = QTreeView(self.splitter)
        self.tree_model = DiskTreeModel(self)
        self.tree_view.setModel(self.tree_model)
        self.tree_view.doubleClicked.connect(self._on_directory_activated)
        self.tree_view.setSortingEnabled(True)
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree_view.setAlternatingRowColors(True)
        self.tree_view.setUniformRowHeights(True)
        self.tree_view.header().setStretchLastSection(False)
        self.tree_view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree_view.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree_view.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        # Selection synchronization from Tree -> Treemap
        self.tree_view.selectionModel().currentChanged.connect(self._on_tree_selection_changed)

        # Right: Treemap widget
        self.treemap_widget = TreemapWidget(self.splitter)
        self.treemap_widget.node_selected.connect(self._on_treemap_node_selected)

        self.splitter.addWidget(self.tree_view)
        self.splitter.addWidget(self.treemap_widget)
        self.splitter.setSizes([460, 540])
        main_layout.addWidget(self.splitter, 1)

        # ------------------------------------------------------------------
        # 3. Bottom: Insights Card + Hairline Divider + Action Buttons
        # ------------------------------------------------------------------
        self._insights_card = DialogCardFrame(self)
        bottom_layout = QVBoxLayout(self._insights_card)
        bottom_layout.setContentsMargins(*insets("md", "sm"))
        bottom_layout.setSpacing(space("xs"))

        insights_header = remember_translation(
            QLabel(tr("Insights & Recommendations:"), self._insights_card),
            'Insights & Recommendations:',
        )
        insights_header.setFont(QFont("", -1, QFont.Weight.Bold))
        bind_style(insights_header, "color: {secondary}; font-weight: 600;")
        bottom_layout.addWidget(insights_header)

        self.insights_widget = QTextEdit(self._insights_card)
        self.insights_widget.setReadOnly(True)
        self.insights_widget.setMaximumHeight(70)
        self.insights_widget.setPlaceholderText(tr("Scan completed insights will appear here..."))
        bottom_layout.addWidget(self.insights_widget)
        main_layout.addWidget(self._insights_card)

        main_layout.addWidget(make_hairline_divider(self))

        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(space("md"))
        self.summary_label = QLabel("", self)
        actions_layout.addWidget(self.summary_label)

        actions_layout.addStretch(1)

        from atbcmder.platform.file_manager import reveal_in_file_manager_label, reveal_in_file_manager_msgid
        self.btn_reveal_finder = remember_translation(
            QPushButton(reveal_in_file_manager_label(), self), reveal_in_file_manager_msgid()
        )
        self.btn_reveal_finder.clicked.connect(self._on_reveal_finder)
        actions_layout.addWidget(self.btn_reveal_finder)

        self.btn_move_trash = remember_translation(QPushButton(tr("Move to Trash"), self), 'Move to Trash')
        self.btn_move_trash.clicked.connect(self._on_move_to_trash)
        actions_layout.addWidget(self.btn_move_trash)

        self.btn_open_in_panel = remember_translation(QPushButton(tr("Open in ATBCmder Panel"), self), 'Open in ATBCmder Panel')
        self.btn_open_in_panel.clicked.connect(self._on_open_in_panel)
        actions_layout.addWidget(self.btn_open_in_panel)

        self.btn_export = remember_translation(QPushButton(tr("Export Report..."), self), 'Export Report...')
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._on_export_report_clicked)
        actions_layout.addWidget(self.btn_export)

        self.btn_close = remember_translation(QPushButton(tr("Close"), self), 'Close')
        self.btn_close.clicked.connect(self.accept)
        actions_layout.addWidget(self.btn_close)

        main_layout.addLayout(actions_layout)

    def _on_theme_changed(self, _theme: str) -> None:
        self._apply_theme_colors()

    def _apply_theme_colors(self) -> None:
        """Apply theme-aware tokens to DiskAnalyzePanel labels."""
        tokens = ThemeManager.instance().tokens()
        self.status_label.setStyleSheet(f"color: {tokens.secondary};")
        self.summary_label.setStyleSheet(f"color: {tokens.text}; font-weight: bold;")

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.PaletteChange):
            self._apply_theme_colors()
        elif event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _connect_bridge_signals(self) -> None:
        """Connect AtbSysBridge async signals."""
        bridge = AtbSysBridge.instance()
        bridge.analyze_ready.connect(self._on_analyze_ready)
        bridge.analyze_error.connect(self._on_analyze_error)
        bridge.analyze_unavailable.connect(self._on_bridge_unavailable)
        self._bridge_connected = True

    def _cleanup_on_close(self) -> None:
        """Safely disconnect bridge signals and release tree hierarchy."""
        self._cleanup_i18n()
        worker = self._trash_worker
        if worker is not None:
            # Stop a running trash operation; the worker deletes itself once stopped.
            self._trash_worker = None
            for sig in (worker.finished, worker.trash_unavailable, worker.progress):
                safe_disconnect(sig)
            worker.cancel()
            if self._trash_dialog is not None:
                self._trash_dialog.close()
                self._trash_dialog = None
        if self._theme_connected:
            self._theme_connected = False
            safe_disconnect(ThemeManager.instance().theme_changed, self._on_theme_changed)
        if self._bridge_connected:
            self._bridge_connected = False
            bridge = AtbSysBridge.instance()
            for sig, slot in (
                (bridge.analyze_ready, self._on_analyze_ready),
                (bridge.analyze_error, self._on_analyze_error),
                (bridge.analyze_unavailable, self._on_bridge_unavailable),
            ):
                safe_disconnect(sig, slot)
        self.tree_model.clear()
        self.treemap_widget.set_tree(None)
        self._current_tree = None

    def done(self, result: int) -> None:
        self._cleanup_on_close()
        super().done(result)
        self.deleteLater()

    def closeEvent(self, event) -> None:
        """Safely disconnect bridge signals and release tree hierarchy on dialog close."""
        self._cleanup_on_close()
        super().closeEvent(event)
        self.deleteLater()

    # ------------------------------------------------------------------
    # Analysis Workflow
    # ------------------------------------------------------------------

    def start_analyze(self, path: str | None = None) -> None:
        """Trigger asynchronous disk analysis for target path."""
        target = path or self.path_bar.text().strip()
        if not target:
            QMessageBox.warning(self, tr("Invalid Path"), tr("Please specify a directory path to analyze."))
            return

        target_str = os.path.abspath(expand_user(target))
        if not os.path.exists(target_str):
            QMessageBox.warning(
                self,
                tr("Path Not Found"),
                tr("The directory '%1' does not exist.").replace("%1", str(target_str)),
            )
            return

        self.target_path = target_str
        self.path_bar.setText(self.target_path)
        self._header_bar.set_subtitle(self.target_path)
        self.status_label.setText(tr("Analyzing disk usage..."))
        self.progress_bar.setRange(0, 0)  # Indeterminate animation
        self.btn_analyze.setEnabled(False)
        self.btn_refresh.setEnabled(False)

        bridge = AtbSysBridge.instance()
        success = bridge.run_analyze(self.target_path)
        if not success:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.btn_analyze.setEnabled(True)
            self.btn_refresh.setEnabled(True)
            self.status_label.setText(tr("Analysis could not be started."))

    def _on_directory_activated(self, index: QModelIndex) -> None:
        """Load a summarized directory when its unmaterialized children are requested."""
        item = index.internalPointer() if index.isValid() else None
        if item and item.node and not item.node.is_file and item.node.unscanned_children:
            self.start_analyze(item.node.path)

    def retranslate_ui(self) -> None:
        """Refresh controls, headings and structured insights for the current locale."""
        self.setWindowTitle(tr("Disk Usage Analyzer"))
        self._header_bar.set_title(tr("Disk Usage Analyzer"))
        self._header_bar.set_subtitle(self.target_path)
        retranslate_widgets(self)
        self.path_bar.setPlaceholderText(tr("Enter path to analyze..."))
        self.insights_widget.setPlaceholderText(tr("Scan completed insights will appear here..."))
        self.tree_model.HEADERS = [tr("Name"), tr("Size"), tr("% of Total")]
        self.tree_model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 2)
        if self._current_tree and self.btn_analyze.isEnabled():
            self.set_tree_data(self._current_tree)

    def _translated_insights(self, tree: AnalyzeTree) -> list[str]:
        """Render protocol codes locally instead of displaying generated English."""
        if not tree.structured_insights:
            return tree.insights
        lines: list[str] = []
        for insight in tree.structured_insights:
            params = insight.get("params", {})
            code = insight.get("code")
            if code == "largest_item":
                text = tr("%1 accounts for %2% of scanned space").replace("%1", str(params.get("name", ""))).replace("%2", f"{float(params.get('percentage', 0)):.1f}")
            elif code == "large_files":
                text = tr("Files larger than %1: %2").replace("%1", format_bytes(int(params.get("minimum_bytes", 0)))).replace("%2", str(params.get("count", 0)))
            elif code == "total_scanned":
                text = tr("Scanned %1 items, using %2 on disk").replace("%1", str(params.get("items", 0))).replace("%2", format_bytes(int(params.get("bytes", 0))))
            elif code == "single_file":
                text = tr("File: %1 (%2 on disk)").replace("%1", str(params.get("name", ""))).replace("%2", format_bytes(int(params.get("bytes", 0))))
            elif code == "scan_incomplete":
                text = tr("Analysis is incomplete. Some folders could not be read.")
            else:
                continue
            lines.append(text)
        return lines

    def _normalize_node_paths(self, nodes: list[AnalyzeNode], parent_path: str) -> None:
        """Recursively ensure every node.path is an absolute path based on parent_path."""
        for n in nodes:
            if not os.path.isabs(n.path):
                n.path = os.path.normpath(os.path.join(parent_path, os.path.basename(n.path) or n.path))
            if n.children:
                self._normalize_node_paths(n.children, n.path)

    def set_tree_data(self, tree: AnalyzeTree) -> None:
        """Populate tree view, treemap widget, insights, and summary from AnalyzeTree."""
        self._current_tree = tree
        base_root = tree.root or self.target_path or ""
        if base_root:
            self._header_bar.set_subtitle(base_root)
        if base_root and tree.nodes:
            self._normalize_node_paths(tree.nodes, base_root)
        self.tree_model.set_tree(tree)
        self.treemap_widget.set_tree(tree)

        # Insights
        if tree.structured_insights or tree.insights:
            bullets = [f"• {item}" for item in self._translated_insights(tree)]
            self.insights_widget.setPlainText("\n".join(bullets))
        else:
            self.insights_widget.setPlainText(tr("No special cleanup recommendations for this directory."))

        # Summary
        node_count = len(tree.nodes)
        summary = tr("Total Size: %1 | Top-level items: %2").replace("%1", tree.human_size).replace("%2", str(node_count))
        self.summary_label.setText(summary)

        # Status & Progress
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.status_label.setText(tr("Analysis complete.") if tree.scan_status == "complete" else tr("Analysis is incomplete. Some folders could not be read."))
        self.btn_analyze.setEnabled(True)
        self.btn_refresh.setEnabled(True)
        self.btn_export.setEnabled(tree is not None and bool(tree.nodes))

    def _on_export_report_clicked(self) -> None:
        """Export current disk analysis results to CSV or TXT format."""
        if not self._current_tree:
            return

        import time
        default_filename = f"disk_report_{int(time.time())}.csv"
        file_path, selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("Export Disk Analysis Report"),
            default_filename,
            tr("CSV Files (*.csv);;Text Report (*.txt);;All Files (*)")
        )
        if not file_path:
            return

        is_csv = file_path.lower().endswith(".csv") or "CSV" in selected_filter
        try:
            if is_csv:
                self.export_to_csv(file_path)
            else:
                self.export_to_txt(file_path)
            notify_in_window(self, tr("Disk analysis report saved to:\n%1").replace("%1", file_path))
        except Exception as exc:
            logger.error("Failed to export report: %s", exc)
            QMessageBox.warning(
                self,
                tr("Export Failed"),
                tr("Could not write report file:\n%1").replace("%1", str(exc)),
            )

    def export_to_csv(self, file_path: str) -> None:
        """Write all analyzed nodes recursively to a CSV file."""
        import csv
        if not self._current_tree:
            return

        rows = []
        total = self._current_tree.total_bytes or 1

        def _collect(nodes: list[AnalyzeNode]):
            for n in nodes:
                pct = (n.bytes / total) * 100
                rows.append([
                    n.path,
                    os.path.basename(n.path) or n.path,
                    "file" if n.is_file else "directory",
                    n.bytes,
                    n.human_size,
                    f"{pct:.1f}%",
                    len(n.children) if not n.is_file else 1,
                ])
                if n.children:
                    _collect(n.children)

        _collect(self._current_tree.nodes)

        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Path", "Name", "Type", "Size (Bytes)", "Human Size", "Percentage", "Item Count"])
            writer.writerows(rows)

    def export_to_txt(self, file_path: str) -> None:
        """Write formatted summary report to a text file."""
        if not self._current_tree:
            return

        lines = [
            "============================================================",
            " ATBCmder Disk Usage Analysis Report",
            f" Target Path : {self.target_path}",
            f" Total Size  : {self._current_tree.human_size} ({self._current_tree.total_bytes} bytes)",
            f" Top-level Items : {len(self._current_tree.nodes)}",
            "============================================================\n",
        ]

        translated_insights = self._translated_insights(self._current_tree)
        if translated_insights:
            lines.append("--- Insights & Recommendations ---")
            for insight in translated_insights:
                lines.append(f"- {insight}")
            lines.append("")

        lines.append("--- Direct Children ---")
        lines.append(f"{'Type':<6} {'Size':<12} {'Percent':<8} {'Path'}")
        lines.append("-" * 60)
        total = self._current_tree.total_bytes or 1
        for n in self._current_tree.nodes:
            item_type = "[FILE]" if n.is_file else "[DIR]"
            pct = (n.bytes / total) * 100
            lines.append(f"{item_type:<6} {n.human_size:<12} {pct:5.1f}%  {n.path}")

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def _on_analyze_ready(self, tree: AnalyzeTree) -> None:
        """Slot for AtbSysBridge.analyze_ready."""
        if tree:
            self.set_tree_data(tree)

    def _on_analyze_error(self, err_msg: str) -> None:
        """Slot for AtbSysBridge.analyze_error."""
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText(tr("Analysis error: %1").replace("%1", err_msg))
        self.btn_analyze.setEnabled(True)
        self.btn_refresh.setEnabled(True)

    def _on_bridge_unavailable(self, msg: str) -> None:
        """Slot for AtbSysBridge.analyze_unavailable."""
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText(tr("ATBSys bridge is unavailable."))
        self.btn_analyze.setEnabled(True)
        self.btn_refresh.setEnabled(True)
        QMessageBox.warning(self, tr("Bridge Unavailable"), msg)

    # ------------------------------------------------------------------
    # Synchronized Selection
    # ------------------------------------------------------------------

    def _on_tree_selection_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        """Tree row selection updates treemap highlight."""
        if not current.isValid():
            return
        node_item: DiskTreeNode = current.internalPointer()
        if node_item and node_item.node:
            self.treemap_widget.select_path(node_item.node.path)

    def _on_treemap_node_selected(self, path: str) -> None:
        """Treemap tile click selects and reveals corresponding tree item."""
        if not path:
            return
        idx = self.tree_model.index_for_path(path)
        if idx.isValid():
            # Expand all ancestors up to root
            curr = idx.parent()
            while curr.isValid():
                self.tree_view.expand(curr)
                curr = curr.parent()
            self.tree_view.setCurrentIndex(idx)
            self.tree_view.scrollTo(idx, QAbstractItemView.ScrollHint.EnsureVisible)

    def get_selected_path(self) -> str:
        """Return currently selected file/directory absolute path or empty string."""
        target = ""
        current = self.tree_view.currentIndex()
        if current.isValid():
            node_item: DiskTreeNode = current.internalPointer()
            if node_item and node_item.node and node_item.node.path:
                target = node_item.node.path

        if not target and self.treemap_widget.selected_path:
            target = self.treemap_widget.selected_path

        if not target and self.target_path:
            target = self.target_path

        if target:
            if not os.path.isabs(target) and self.target_path:
                target = os.path.join(self.target_path, target)
            return os.path.abspath(target)
        return ""

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _on_browse_clicked(self) -> None:
        """Open folder picker dialog."""
        folder = QFileDialog.getExistingDirectory(
            self,
            tr("Select Directory to Analyze"),
            self.target_path,
        )
        if folder:
            self.target_path = os.path.abspath(folder)
            self.path_bar.setText(self.target_path)
            self.start_analyze(self.target_path)

    def _on_reveal_finder(self) -> None:
        """Reveal selected path in macOS Finder or system file manager."""
        target = self.get_selected_path()
        if not target:
            return

        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", target])
            elif sys.platform == "win32":
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(target)}"])
            else:
                from atbcmder.platform.file_manager import reveal_path_in_file_manager
                reveal_path_in_file_manager(target)
        except Exception as exc:
            logger.error("Failed to reveal %s: %s", target, exc)

    def _on_move_to_trash(self) -> None:
        """Move selected item to Trash after confirmation."""
        target = self.get_selected_path()
        if not target:
            notify_in_window(self, tr("Please select an item to move to Trash."))
            return

        if not os.path.lexists(target):
            QMessageBox.warning(
                self,
                tr("Path Not Found"),
                tr("The selected item '%1' does not exist.").replace("%1", target),
            )
            return

        item_name = os.path.basename(target)
        ans = QMessageBox.question(
            self,
            tr("Move to Trash"),
            tr("Are you sure you want to move '%1' to Trash?").replace("%1", item_name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._start_trash_worker(target)

    def _start_trash_worker(self, target: str) -> None:
        """Trash *target* on a ``DeleteWorker`` behind the standard progress dialog."""
        from atbcmder.core.file_ops import DeleteWorker
        from atbcmder.ui.dialogs import FileOpProgressDialog
        from atbcmder.utils.qt_utils import delete_thread_when_finished

        if self._trash_worker is not None:
            return  # a trash operation is already running

        dialog = FileOpProgressDialog(tr("Move to Trash"), self)
        worker = DeleteWorker([target], use_trash=True)
        worker.progress.connect(dialog.update_progress)
        worker.trash_unavailable.connect(self._on_trash_unavailable)
        worker.finished.connect(lambda ok, msg: self._on_trash_finished(ok, msg, target))
        dialog.cancel_requested.connect(worker.cancel)
        self._trash_worker = worker
        self._trash_dialog = dialog
        worker.start()
        # Keeps a reference and deletes the thread only once it has really stopped.
        delete_thread_when_finished(worker)
        dialog.open()

    def _on_trash_unavailable(self, path: str, error_message: str) -> None:
        """Ask whether to permanently delete an item whose volume has no trash."""
        from atbcmder.ui.main_window_support import TrashUnavailableDialog

        parent: QWidget = (
            self._trash_dialog
            if isinstance(self._trash_dialog, QWidget)
            and shiboken_is_valid(self._trash_dialog)
            and self._trash_dialog.isVisible()
            else self
        )
        dlg = TrashUnavailableDialog(path, error_message, parent)
        dlg.exec()
        worker = self._trash_worker
        if worker is not None:
            worker.resolve_no_trash(dlg.resolution, dlg.apply_to_all)
        dlg.deleteLater()

    def _on_trash_finished(self, success: bool, message: str, target: str) -> None:
        """Close the progress dialog, report the result and refresh the view."""
        item_name = os.path.basename(target)
        self._trash_worker = None
        dialog, self._trash_dialog = self._trash_dialog, None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

        if success and not os.path.lexists(target):
            self.status_label.setText(tr("Moved to Trash: %1").replace("%1", item_name))
        elif success:
            # e.g. no trash on the volume and the user chose to skip it
            self.status_label.setText(message)
        elif message != "Cancelled":
            logger.error("Failed to move %s to trash: %s", item_name, message)
            QMessageBox.warning(
                self,
                tr("Trash Error"),
                tr("Failed to move to Trash: %1").replace("%1", message),
            )
        # Refresh even after failure or cancel: a permanent-delete fallback may
        # have removed part of the tree.
        if self.target_path and os.path.exists(self.target_path):
            self.start_analyze(self.target_path)

    def _on_open_in_panel(self) -> None:
        """Emit open_in_panel_requested signal for navigation."""
        target = self.get_selected_path()
        if not target:
            return

        self.open_in_panel_requested.emit(target)
        parent = self.parent()
        if parent:
            parent.raise_()
            parent.activateWindow()
