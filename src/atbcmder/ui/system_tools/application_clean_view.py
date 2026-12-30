"""Application/category projections of one reviewed cleanup selection."""
from __future__ import annotations

from collections import Counter
from typing import Callable

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QHeaderView, QLineEdit, QTreeView, QVBoxLayout, QWidget

from atbcmder.core.atbsys.schemas import CleanItem, CleanScanResult, format_bytes
from atbcmder.core.i18n import tr
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.theme_metrics import insets, space
from atbcmder.ui.dialog_chrome import DialogCardFrame
from atbcmder.ui.theme_binding import bind_theme


def category_name(category: str) -> str:
    """Translate stable category identifiers rather than application names."""
    return {
        "user_caches": tr("User Caches"), "system_logs": tr("System & App Logs"),
        "browser_caches": tr("Browser Caches"), "trash": tr("Trash"),
        "homebrew_cache": tr("Homebrew Caches"), "cocoapods_cache": tr("CocoaPods Caches"),
        "docker_cache": tr("Docker Data & Caches"), "dev_artifacts": tr("Development Artifacts"),
    }.get(category, tr("System and other items"))


def reason_text(code: str) -> str:
    """Show why a candidate was kept without displaying untranslated Go errors."""
    return {
        "app_running": tr("Application is running"),
        "app_unknown": tr("Application state is unknown"),
        "whitelisted": tr("Excluded by whitelist"),
        "unavailable": tr("Cannot access this item"),
        "unwritable": tr("No write permission"),
        "contains_database": tr("Contains database"),
        "in_use": tr("In use by a process"),
        "handle_unknown": tr("Cannot verify if in use"),
        "contains_symlink": tr("Contains symbolic link"),
        "too_many_files": tr("Too many files"),
        "scan_incomplete": tr("Scan incomplete"),
        "changed": tr("Scan again before continuing."),
    }.get(code, tr("Protected data"))


def _format_size(size: int | None, approximate: bool = False) -> str:
    """Format byte size with optional lower-bound prefix for approximate measurements."""
    if size is None:
        return tr("Unknown")
    text = format_bytes(size)
    return f"≥ {text}" if approximate else text


def format_error_reason(err: str) -> str:
    """Format runtime clean error into a friendly translated status."""
    err_low = err.lower()
    if "application state is running" in err_low or "app_running" in err_low:
        return tr("Application is running")
    if "permission denied" in err_low or "operation not permitted" in err_low or "unwritable" in err_low:
        return tr("Permission denied")
    if "not in the reviewed plan" in err_low or "rescan required" in err_low or "changed" in err_low:
        return tr("Scan again before continuing.")
    if "protected" in err_low or "sqlite" in err_low:
        return tr("Protected data")
    return tr("Cleanup failed")


class _CleanSortProxyModel(QSortFilterProxyModel):
    """Sort Size column by (tier, bytes) so reclaimable items lead kept items."""

    _SORT_ROLE = Qt.ItemDataRole.UserRole + 1
    _TIER_ROLE = Qt.ItemDataRole.UserRole + 2

    def lessThan(self, source_left: QModelIndex, source_right: QModelIndex) -> bool:
        if source_left.column() == 1:
            left_tier = int(source_left.data(self._TIER_ROLE) or 0)
            right_tier = int(source_right.data(self._TIER_ROLE) or 0)
            if left_tier != right_tier:
                return left_tier < right_tier
            left_size = source_left.data(self._SORT_ROLE)
            right_size = source_right.data(self._SORT_ROLE)
            l_val = -1 if left_size is None else int(left_size)
            r_val = -1 if right_size is None else int(right_size)
            return l_val < r_val
        left_text = str(source_left.data(self._SORT_ROLE) or source_left.data(Qt.ItemDataRole.DisplayRole) or "")
        right_text = str(source_right.data(self._SORT_ROLE) or source_right.data(Qt.ItemDataRole.DisplayRole) or "")
        return left_text < right_text


class ApplicationCleanView(QWidget):
    """Keep selection independent of sorting, searching and grouping."""

    selection_changed = Signal()
    current_path_changed = Signal(str)
    path_activated = Signal(str)
    _ROLE = Qt.ItemDataRole.UserRole
    _SORT_ROLE = Qt.ItemDataRole.UserRole + 1
    _TIER_ROLE = Qt.ItemDataRole.UserRole + 2

    GROUP_BY_CATEGORY = "category"
    GROUP_BY_APPLICATION = "application"

    def __init__(self, excluded: Callable[[str], bool], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._excluded = excluded
        self._items: list[CleanItem] = []
        self._selected: set[str] = set()
        self._counts: Counter[str] = Counter()
        self._cleaned_paths: set[str] = set()
        self._failed_reasons: dict[str, str] = {}
        self._changing = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("none"))
        layout.setSpacing(space("md"))
        self._filter_card = DialogCardFrame(self)
        controls = QHBoxLayout(self._filter_card)
        controls.setContentsMargins(*insets("md", "sm"))
        controls.setSpacing(space("md"))
        self.grouping = QComboBox(self._filter_card)
        self.grouping.addItem(tr("Group by category"), self.GROUP_BY_CATEGORY)
        self.grouping.addItem(tr("Group by application"), self.GROUP_BY_APPLICATION)
        self.grouping.currentIndexChanged.connect(self._rebuild)
        controls.addWidget(self.grouping)
        self.search = QLineEdit(self._filter_card)
        self.search.setPlaceholderText(tr("Search..."))
        self.search.setClearButtonEnabled(True)
        controls.addWidget(self.search, 1)
        layout.addWidget(self._filter_card)
        self.model = QStandardItemModel(self)
        self.model.itemChanged.connect(self._changed)
        self.proxy = _CleanSortProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setRecursiveFilteringEnabled(True)
        self.proxy.setAutoAcceptChildRows(True)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setSortRole(self._SORT_ROLE)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.tree = QTreeView(self)
        self.tree.setModel(self.proxy)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        self.tree.setUniformRowHeights(True)
        self.tree.selectionModel().currentChanged.connect(self._on_current_changed)
        self.tree.doubleClicked.connect(self._on_double_clicked)
        layout.addWidget(self.tree)
        self.retranslate_ui()
        self.tree.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        bind_theme(self, self._on_theme_changed)

    def _on_theme_changed(self) -> None:
        if self._items:
            self._rebuild()

    def current_selected_path(self) -> str | None:
        """Return the filesystem path of the currently selected row, if any."""
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return None
        src_idx = self.proxy.mapToSource(idx)
        if not src_idx.isValid():
            return None
        parent = src_idx.parent()
        path_idx = self.model.index(src_idx.row(), 3, parent)
        path_item = self.model.itemFromIndex(path_idx)
        if path_item:
            p = path_item.text().strip()
            if p and (p.startswith("/") or (len(p) > 2 and p[1] == ":")):
                return p
        return None

    def _on_current_changed(self, current: QModelIndex, previous: QModelIndex) -> None:
        path = self.current_selected_path()
        self.current_path_changed.emit(path or "")

    def _on_double_clicked(self, index: QModelIndex) -> None:
        path = self.current_selected_path()
        if path:
            self.path_activated.emit(path)

    def set_grouping(self, mode: str) -> None:
        """Switch grouping mode: GROUP_BY_CATEGORY or GROUP_BY_APPLICATION."""
        idx = self.grouping.findData(mode)
        if idx >= 0:
            self.grouping.setCurrentIndex(idx)

    def _eligible(self, item: CleanItem) -> bool:
        if item.path in self._cleaned_paths or item.path in self._failed_reasons:
            return False
        return bool(item.id and self._counts[item.id] == 1 and item.path
                    and item.eligibility == "ready" and item.size_known and not self._excluded(item.path))

    def set_scan(self, scan: CleanScanResult) -> None:
        """Replace a scan; never reuse selection from another plan."""
        self._items = list(scan.items)
        self._counts = Counter(item.id for item in self._items)
        self._cleaned_paths.clear()
        self._failed_reasons.clear()
        self._selected = {item.id for item in self._items if item.selected and self._eligible(item)}
        self._rebuild()

    def clear(self) -> None:
        self._items = []
        self._selected.clear()
        self._counts.clear()
        self._cleaned_paths.clear()
        self._failed_reasons.clear()
        self._rebuild()
        self.current_path_changed.emit("")

    def update_execution_results(
        self,
        completed_paths: list[str],
        failed_paths: list[str],
        errors: list[str] | None = None,
    ) -> None:
        """Update items with their completed and failed statuses after clean execution."""
        self._cleaned_paths.update(completed_paths)
        err_map: dict[str, str] = {}
        for err_line in (errors or []):
            if ": " in err_line:
                path_part, msg_part = err_line.split(": ", 1)
                err_map[path_part.strip()] = msg_part.strip()
            else:
                err_map[err_line.strip()] = err_line.strip()
        for p in failed_paths:
            self._failed_reasons[p] = err_map.get(p, tr("Cleanup failed"))

        finished_or_failed = set(completed_paths) | set(failed_paths)
        self._selected = {
            item.id for item in self._items
            if item.id in self._selected and item.path not in finished_or_failed and self._eligible(item)
        }
        self._rebuild()

    def refresh_exclusions(self) -> None:
        """Adding exclusions removes selections; removing exclusions never reselects."""
        self._selected.intersection_update(item.id for item in self._items if self._eligible(item))
        self._rebuild()

    def selected_items(self) -> list[CleanItem]:
        return [item for item in self._items if item.id in self._selected and self._eligible(item)]

    def selected_paths(self) -> list[str]:
        return list(dict.fromkeys(item.path for item in self.selected_items()))

    @staticmethod
    def _estimate(items: list[CleanItem]) -> int:
        allocations: dict[str, int] = {}
        for item in items:
            for key, size in (item.allocations or {"path:" + item.path: item.size_bytes}).items():
                allocations[key] = max(allocations.get(key, 0), size)
        return sum(allocations.values())

    def selected_bytes(self) -> int:
        return self._estimate(self.selected_items())

    def _group_bytes(self, items: list[CleanItem]) -> int | None:
        eligible = [item for item in items if self._eligible(item)]
        if not eligible and any(not item.size_known for item in items):
            return None
        return self._estimate(eligible)

    def _app_name(self, item: CleanItem) -> str:
        if item.app_id == "system":
            return tr("System and other items")
        if item.app_id == "unidentified" or not item.app_name:
            return tr("Unidentified caches")
        return item.app_name

    def _effective_reason(self, item: CleanItem) -> str:
        return "whitelisted" if self._excluded(item.path) else item.reason_code

    def _row(
        self,
        name: str,
        size: int | None,
        status: str = "",
        path: str = "",
        *,
        approximate: bool = False,
        tier: int = 0,
    ) -> list[QStandardItem]:
        cells = [QStandardItem(value) for value in (name, _format_size(size, approximate), status, path)]
        for cell in cells:
            cell.setEditable(False)
        cells[0].setData(name.casefold(), self._SORT_ROLE)
        cells[1].setData(size if size is not None else -1, self._SORT_ROLE)
        cells[1].setData(tier, self._TIER_ROLE)
        cells[1].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        cells[2].setData(status.casefold(), self._SORT_ROLE)
        cells[3].setData(path.casefold(), self._SORT_ROLE)
        cells[0].setToolTip(path or name)
        cells[3].setToolTip(path)
        return cells

    def _build_group_row(self, label_text: str, items: list[CleanItem]) -> list[QStandardItem]:
        eligible = [i for i in items if self._eligible(i)]
        cleaned = [i for i in items if i.path in self._cleaned_paths]
        failed = [i for i in items if i.path in self._failed_reasons and i.path not in self._cleaned_paths]
        kept = [i for i in items if not self._eligible(i) and i.path not in self._cleaned_paths and i.path not in self._failed_reasons]
        kept_known = [i for i in kept if i.size_known]
        kept_unknown = [i for i in kept if not i.size_known]
        muted = self.palette().placeholderText()

        if eligible:
            reclaimable = self._estimate(eligible)
            status = ""
            tooltip = ""
            if kept_known:
                kept_bytes = self._estimate(kept_known)
                kept_approx = any(i.size_approximate for i in kept_known) or bool(kept_unknown)
                kept_str = _format_size(kept_bytes, kept_approx)
                status = tr("+%1 kept").replace("%1", kept_str)
                tooltip = tr("Reclaimable: %1\nKept: %2").replace("%1", format_bytes(reclaimable)).replace("%2", kept_str)
            elif kept_unknown:
                status = tr("Some items kept")
            row = self._row(label_text, reclaimable, status, tier=2)
            if status:
                row[2].setForeground(muted)
            if tooltip:
                row[1].setToolTip(tooltip)
                row[2].setToolTip(tooltip)
            return row

        if kept_known:
            kept_bytes = self._estimate(kept_known)
            is_approx = any(i.size_approximate for i in kept_known) or bool(kept_unknown)
            reasons = {self._effective_reason(i) for i in kept}
            status = reason_text(next(iter(reasons))) if len(reasons) == 1 else tr("Kept")
            size_str = _format_size(kept_bytes, is_approx)
            row = self._row(label_text, kept_bytes, status, approximate=is_approx, tier=1)
            for cell in row:
                cell.setForeground(muted)
            tip = tr("Kept: %1 (not included in cleanup)").replace("%1", size_str)
            row[1].setToolTip(tip)
            row[2].setToolTip(tip)
            return row

        if kept_unknown:
            reasons = {self._effective_reason(i) for i in kept}
            status = reason_text(next(iter(reasons))) if len(reasons) == 1 else tr("Kept")
            row = self._row(label_text, None, status, tier=0)
            for cell in row:
                cell.setForeground(muted)
            return row

        if failed:
            tokens = ThemeManager.instance().tokens()
            failed_known = [i for i in failed if i.size_known]
            failed_unknown = [i for i in failed if not i.size_known]
            failed_size = self._estimate(failed_known) if failed_known else None
            is_approx = any(i.size_approximate for i in failed_known) or (bool(failed_known) and bool(failed_unknown))
            statuses = {format_error_reason(self._failed_reasons[i.path]) for i in failed}
            status = next(iter(statuses)) if len(statuses) == 1 else tr("Cleanup failed")
            row = self._row(label_text, failed_size, status, approximate=is_approx, tier=0)
            row[2].setForeground(QColor(tokens.warning))
            for cell in (row[0], row[1], row[3]):
                cell.setForeground(muted)
            return row

        if cleaned:
            tokens = ThemeManager.instance().tokens()
            row = self._row(label_text, 0, tr("Cleaned"), tier=0)
            row[2].setForeground(QColor(tokens.success))
            for cell in (row[0], row[1], row[3]):
                cell.setForeground(muted)
            return row

        return self._row(label_text, 0, tier=0)

    def _rebuild(self, *_: object) -> None:
        if self._changing:
            return
        self._changing = True
        try:
            header = self.tree.header()
            if self.model.columnCount() > 1:
                sort_col = header.sortIndicatorSection()
                sort_order = header.sortIndicatorOrder()
            else:
                sort_col = 1
                sort_order = Qt.SortOrder.DescendingOrder
            self.model.clear()
            by_app = (self.grouping.currentData() == self.GROUP_BY_APPLICATION)
            self.model.setHorizontalHeaderLabels([tr("Applications") if by_app else tr("Category"), tr("Size"), tr("Status"), tr("Path")])
            groups: dict[str, list[CleanItem]] = {}
            app_names = {item.app_id: self._app_name(item) for item in self._items}
            name_counts = Counter(app_names.values())
            def label(item: CleanItem, app: bool) -> str:
                if not app:
                    return category_name(item.category_id)
                name = app_names[item.app_id]
                return f"{name} ({item.app_id})" if name_counts[name] > 1 else name
            for item in self._items:
                key = item.app_id if by_app else item.category_id
                groups.setdefault(key, []).append(item)
            for _, items in sorted(groups.items(), key=lambda pair: (label(pair[1][0], by_app).casefold(), pair[0])):
                root = self._build_group_row(label(items[0], by_app), items)
                root[0].setCheckable(True)
                root[0].setData(("group",), self._ROLE)
                self.model.appendRow(root)
                subgroups: dict[str, QStandardItem] = {}
                for item in items:
                    key = item.category_id if by_app else item.app_id
                    if key not in subgroups:
                        sub_items = [i for i in items if (i.category_id if by_app else i.app_id) == key]
                        row = self._build_group_row(label(item, not by_app), sub_items)
                        row[0].setCheckable(True)
                        row[0].setData(("group",), self._ROLE)
                        root[0].appendRow(row)
                        subgroups[key] = row[0]
                    leaf_name = item.path.rstrip("/").rsplit("/", 1)[-1]
                    if item.path in self._cleaned_paths:
                        tokens = ThemeManager.instance().tokens()
                        status = tr("Cleaned")
                        leaf = self._row(leaf_name, 0, status, item.path, tier=0)
                        leaf[0].setData(("item", item.id), self._ROLE)
                        leaf[0].setCheckable(False)
                        leaf[0].setCheckState(Qt.CheckState.Unchecked)
                        leaf[2].setForeground(QColor(tokens.success))
                        for cell in (leaf[0], leaf[1], leaf[3]):
                            cell.setForeground(self.palette().placeholderText())
                        leaf[0].setToolTip(item.path + "\n" + status)
                        subgroups[key].appendRow(leaf)
                    elif item.path in self._failed_reasons:
                        tokens = ThemeManager.instance().tokens()
                        err_msg = self._failed_reasons[item.path]
                        status = format_error_reason(err_msg)
                        leaf_size = item.size_bytes if item.size_known else None
                        leaf = self._row(
                            leaf_name,
                            leaf_size,
                            status,
                            item.path,
                            approximate=item.size_approximate,
                            tier=0,
                        )
                        leaf[0].setData(("item", item.id), self._ROLE)
                        leaf[0].setCheckable(False)
                        leaf[0].setCheckState(Qt.CheckState.Unchecked)
                        leaf[2].setForeground(QColor(tokens.warning))
                        for cell in (leaf[0], leaf[3]):
                            cell.setForeground(self.palette().placeholderText())
                        leaf[0].setToolTip(item.path + "\n" + err_msg)
                        leaf[2].setToolTip(err_msg)
                        subgroups[key].appendRow(leaf)
                    else:
                        selectable = self._eligible(item)
                        reason = self._effective_reason(item)
                        status = (tr("Warning") if item.risk != "safe" else tr("Ready")) if selectable else reason_text(reason)
                        leaf_size = item.size_bytes if item.size_known else None
                        leaf_tier = 2 if selectable else (1 if item.size_known else 0)
                        leaf = self._row(
                            leaf_name,
                            leaf_size,
                            status,
                            item.path,
                            approximate=item.size_approximate and not selectable,
                            tier=leaf_tier,
                        )
                        leaf[0].setData(("item", item.id), self._ROLE)
                        leaf[0].setCheckable(selectable)
                        leaf[0].setCheckState(Qt.CheckState.Checked if item.id in self._selected and selectable else Qt.CheckState.Unchecked)
                        if not selectable:
                            for cell in leaf:
                                cell.setForeground(self.palette().placeholderText())
                            if item.size_known and item.size_approximate:
                                leaf[1].setToolTip(tr("Approximate size (partial scan or unreadable subfolders)"))
                        leaf[0].setToolTip(item.path + "\n" + status)
                        subgroups[key].appendRow(leaf)
            for row in range(self.model.rowCount()):
                self._update_group(self.model.item(row, 0))
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(3, 220)
            self.tree.sortByColumn(sort_col, sort_order)
            self.tree.expandToDepth(0)
        finally:
            self._changing = False
        self.selection_changed.emit()
        self.current_path_changed.emit(self.current_selected_path() or "")

    def _update_group(self, item: QStandardItem) -> list[Qt.CheckState]:
        states: list[Qt.CheckState] = []
        for row in range(item.rowCount()):
            child = item.child(row, 0)
            if child.hasChildren():
                states.extend(self._update_group(child))
            elif child.isCheckable():
                states.append(child.checkState())
        if states:
            state = states[0] if all(value == states[0] for value in states) else Qt.CheckState.PartiallyChecked
            item.setCheckable(True)
            item.setCheckState(state)
        else:
            item.setCheckable(False)
        return states

    def _changed(self, item: QStandardItem) -> None:
        if self._changing or item.column() != 0:
            return
        data = item.data(self._ROLE)
        if not data or not item.isCheckable():
            return
        self._changing = True
        try:
            def apply(node: QStandardItem, checked: bool) -> None:
                value = node.data(self._ROLE)
                if value and value[0] == "item" and node.isCheckable():
                    if checked:
                        self._selected.add(value[1])
                    else:
                        self._selected.discard(value[1])
                    node.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                for row in range(node.rowCount()):
                    apply(node.child(row, 0), checked)
            apply(item, item.checkState() == Qt.CheckState.Checked)
            for row in range(self.model.rowCount()):
                self._update_group(self.model.item(row, 0))
        finally:
            self._changing = False
        self.selection_changed.emit()
        self.current_path_changed.emit(self.current_selected_path() or "")

    def retranslate_ui(self) -> None:
        current_data = self.grouping.currentData() or self.GROUP_BY_CATEGORY
        self.grouping.blockSignals(True)
        self.grouping.clear()
        self.grouping.addItem(tr("Group by category"), self.GROUP_BY_CATEGORY)
        self.grouping.addItem(tr("Group by application"), self.GROUP_BY_APPLICATION)
        idx = self.grouping.findData(current_data)
        if idx >= 0:
            self.grouping.setCurrentIndex(idx)
        self.grouping.blockSignals(False)
        self.search.setPlaceholderText(tr("Search..."))
        self._rebuild()
