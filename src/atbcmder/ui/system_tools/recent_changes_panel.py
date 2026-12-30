"""Recent-change search, immediate-parent matching, and selected-item actions."""
from __future__ import annotations

import os
import sys
import weakref
from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from typing import Any
from shiboken6 import isValid as shiboken_is_valid

from PySide6.QtCore import (
    QAbstractTableModel, QDateTime, QEvent, QLocale, QModelIndex, QProcess,
    QSortFilterProxyModel, Qt, QTimer, QUrl, Signal,
)
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDoubleSpinBox,
    QFileDialog, QFileIconProvider, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
    QSizePolicy, QTableView, QVBoxLayout, QWidget,
)

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.recent import RecentEntry, RecentQuery, RecentSummary
from atbcmder.core.atbsys.schemas import format_bytes
from atbcmder.core.i18n import on_language_changed, safe_tr, tr
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.core.trash import TrashTarget, TrashWorker
from atbcmder.ui.dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from atbcmder.ui.theme_binding import bind_style
from atbcmder.utils.path_utils import expand_user, real_home
from atbcmder.utils.qt_utils import safe_disconnect

_INVALID_INDEX = QModelIndex()


class RecentResultsModel(QAbstractTableModel):
    """Store lightweight rows; numeric sort keys never use formatted sizes."""

    SORT_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.entries: list[RecentEntry] = []
        self._rows: dict[str, int] = {}
        self.files = self.folders = 0
        self._calculating = True
        self._icons = QFileIconProvider()
        self._sort_column = 2
        self._sort_order = Qt.SortOrder.DescendingOrder

    def rowCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent: QModelIndex = _INVALID_INDEX) -> int:
        return 6

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        headers = [tr("Name"), tr("Type"), tr("Size on disk"), tr("Matched modification time"), tr("Path"), tr("Status")]
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole and 0 <= section < len(headers):
            return headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self.entries):
            return None
        entry = self.entries[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.UserRole:
            return entry.path
        if role == self.SORT_ROLE:
            return self.sort_value(entry, col)
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 3 and entry.is_dir:
                return tr("Folders match their own timestamp or directly contained files. Sizes include all contents.")
            if entry.disk_bytes is None and col in (2, 5):
                return tr("Calculating...") if self._calculating else tr("Not calculated")
            if entry.scan_status != "complete" and col in (2, 5):
                return tr("Some items could not be read. Folder sizes are lower bounds.")
            return entry.path
        if role == Qt.ItemDataRole.DecorationRole and col == 0:
            from ...core.fs_icons import system_icon
            return system_icon(entry.is_dir)
        if role == Qt.ItemDataRole.TextAlignmentRole and col == 2:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return os.path.basename(entry.path)
            if col == 1:
                return tr("Folder") if entry.is_dir else tr("File")
            if col == 2:
                if entry.disk_bytes is None:
                    return tr("Calculating...") if self._calculating else tr("Not calculated")
                prefix = "≥ " if entry.scan_status != "complete" else ""
                return prefix + format_bytes(entry.disk_bytes)
            if col == 3:
                stamp = QDateTime.fromMSecsSinceEpoch(int(entry.matched_time.timestamp() * 1000))
                return QLocale().toString(stamp, QLocale.FormatType.ShortFormat)
            if col == 4:
                return entry.path
            if col == 5:
                if entry.disk_bytes is None:
                    return tr("Calculating...") if self._calculating else tr("Scan incomplete")
                return tr("Complete") if entry.scan_status == "complete" else tr("Scan incomplete")
        return None

    def append_entries(self, entries: list[RecentEntry]) -> None:
        """Upsert a batch by path, preserving row identity and current selection."""
        added: list[RecentEntry] = []
        changed: list[int] = []
        for path, entry in {entry.path: entry for entry in entries}.items():
            row = self._rows.get(path)
            if row is None:
                added.append(entry)
            else:
                previous = self.entries[row]
                self.files -= int(not previous.is_dir)
                self.folders -= int(previous.is_dir)
                self.entries[row] = entry
                changed.append(row)
            self.files += int(not entry.is_dir)
            self.folders += int(entry.is_dir)
        if changed:
            self.dataChanged.emit(self.index(min(changed), 0), self.index(max(changed), 5))
        if added:
            start = len(self.entries)
            self.beginInsertRows(QModelIndex(), start, start + len(added) - 1)
            self.entries.extend(added)
            self._rows.update((entry.path, start + offset) for offset, entry in enumerate(added))
            self.endInsertRows()
        if changed or added:
            self.sort(self._sort_column, self._sort_order)

    def remove_paths(self, paths: list[str]) -> None:
        """Remove disproven candidates without resetting unrelated selections."""
        rows = sorted({self._rows[path] for path in paths if path in self._rows}, reverse=True)
        if not rows:
            return
        for row in rows:
            self.beginRemoveRows(QModelIndex(), row, row)
            entry = self.entries.pop(row)
            self.files -= int(not entry.is_dir)
            self.folders -= int(entry.is_dir)
            self.endRemoveRows()
        self._rows = {entry.path: row for row, entry in enumerate(self.entries)}

    def finish_scan(self) -> None:
        self._calculating = False
        if self.entries:
            self.dataChanged.emit(self.index(0, 2), self.index(len(self.entries) - 1, 5))

    def remove_trashed(self, path: str) -> None:
        """Remove the moved subtree and invalidate sizes that may now overcount."""
        prefix = path.rstrip(os.sep) + os.sep
        remaining: list[RecentEntry] = []
        for entry in self.entries:
            if entry.path == path or entry.path.startswith(prefix):
                continue
            if entry.is_dir and path.startswith(entry.path.rstrip(os.sep) + os.sep):
                entry = replace(entry, disk_bytes=None, scan_status="partial")
            remaining.append(entry)
        # Individual row removals repeatedly shift the proxy's mapping and can
        # stall the GUI for seconds on large, size-sorted subtrees.
        self.beginResetModel()
        self.entries = remaining
        self.files = sum(not entry.is_dir for entry in remaining)
        self.folders = len(remaining) - self.files
        self._rows = {entry.path: row for row, entry in enumerate(remaining)}
        self.endResetModel()
        self.sort(self._sort_column, self._sort_order)

    def index_for_path(self, path: str) -> QModelIndex:
        """Locate a surviving row after a bulk result replacement."""
        row = self._rows.get(path)
        return self.index(row, 0) if row is not None else QModelIndex()

    @staticmethod
    def sort_value(entry: RecentEntry, column: int) -> str | int | float:
        """Compute only the active column's key, without Qt variant conversions."""
        if column == 0:
            return os.path.basename(entry.path).casefold()
        if column == 1:
            return int(entry.is_dir)
        if column == 2:
            return entry.disk_bytes if entry.disk_bytes is not None else -1
        if column == 3:
            return entry.matched_time.timestamp()
        if column == 4:
            return entry.path.casefold()
        return entry.scan_status

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        """Sort Python rows in bulk and keep selections attached to their paths."""
        self._sort_column, self._sort_order = column, order
        if not 0 <= column < 6 or len(self.entries) < 2:
            return
        self.layoutAboutToBeChanged.emit()
        previous = self.persistentIndexList()
        selected = [(self.entries[index.row()].path, index.column()) for index in previous]
        if column == 2:
            direction = -1 if order == Qt.SortOrder.DescendingOrder else 1
            self.entries.sort(key=lambda entry: (entry.disk_bytes is None, direction * (entry.disk_bytes or 0)))
        else:
            self.entries.sort(key=lambda entry: self.sort_value(entry, column), reverse=order == Qt.SortOrder.DescendingOrder)
        self._rows = {entry.path: row for row, entry in enumerate(self.entries)}
        if previous:
            self.changePersistentIndexList(previous, [self.index(self._rows[path], col) for path, col in selected])
        self.layoutChanged.emit()

    def clear(self) -> None:
        self.beginResetModel()
        self.entries.clear()
        self._rows.clear()
        self.files = self.folders = 0
        self._calculating = True
        self.endResetModel()

    def retranslate_ui(self) -> None:
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 5)
        if self.entries:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.entries) - 1, 5))


class RecentFilter(QSortFilterProxyModel):
    """Use native path filtering and delegate sorting to the lightweight model."""

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        # Keep the proxy in source order. Native per-comparison data callbacks
        # repeatedly sort the entire growing stream and make large scans stall.
        model = self.sourceModel()
        if model is not None:
            model.sort(column, order)


class RecentChangesPanel(QDialog):
    """Non-modal search dialog with reveal, navigation, and Trash-only actions."""

    open_in_panel_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(1020, 680)
        self.setMinimumSize(720, 480)
        self._bridge = AtbSysBridge.instance()
        self._bridge_connected = False
        self._scanning = False
        self._closed = False
        self._state = "ready"
        self._error_code = ""
        self._summary = RecentSummary()
        self._progress_path = ""
        self._phase = "scan"
        self._trash_busy = False
        self._trash_target: TrashTarget | None = None
        self._trash_worker: TrashWorker | None = None
        self._before_trash_state = "ready"
        self._pending: deque[RecentEntry | str] = deque()
        self._init_ui()
        self._bridge.recent_items.connect(self._on_items)
        self._bridge.recent_removed.connect(self._on_removed)
        self._bridge.recent_progress.connect(self._on_progress)
        self._bridge.recent_finished.connect(self._on_finished)
        self._bridge.recent_error.connect(self._on_error)
        self._bridge_connected = True
        self.retranslate_ui()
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

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))
        self._header_bar = DialogHeaderBar(
            symbol_name="history",
            title=tr("Recent Changes"),
            subtitle=tr("Find recently modified files and folders, sorted by disk usage."),
            parent=self,
        )
        self.description = self._header_bar.subtitle_label
        layout.addWidget(self._header_bar)

        self._controls_card = DialogCardFrame(self)
        controls_card_layout = QVBoxLayout(self._controls_card)
        controls_card_layout.setContentsMargins(*insets("md"))
        controls_card_layout.setSpacing(space("sm"))

        self.conditions = QWidget(self._controls_card)
        grid = QGridLayout(self.conditions)
        grid.setContentsMargins(*insets("none"))
        grid.setHorizontalSpacing(space("md"))
        grid.setVerticalSpacing(space("sm"))
        self.path_label = QLabel(self.conditions)
        bind_style(self.path_label, "color: {text}; font-weight: 600;")
        self.path_edit = QLineEdit(real_home(), self.conditions)
        self.path_label.setBuddy(self.path_edit)
        self.browse_button = QPushButton(self.conditions)
        self.browse_button.clicked.connect(self._browse)
        grid.addWidget(self.path_label, 0, 0)
        grid.addWidget(self.path_edit, 0, 1, 1, 4)
        grid.addWidget(self.browse_button, 0, 5)
        self.files_check = QCheckBox(self.conditions)
        self.folders_check = QCheckBox(self.conditions)
        self.files_check.setChecked(True)
        self.folders_check.setChecked(True)
        self.preset = QComboBox(self.conditions)
        for key in ("hour", "day", "week", "custom"):
            self.preset.addItem("", key)
        self.preset.setCurrentIndex(1)
        grid.addWidget(self.files_check, 1, 1)
        grid.addWidget(self.folders_check, 1, 2)
        grid.addWidget(self.preset, 1, 3, 1, 3)
        size_row = QWidget(self.conditions)
        size_layout = QHBoxLayout(size_row)
        size_layout.setContentsMargins(*insets("none"))
        size_layout.setSpacing(space("sm"))
        self.ignore_small_check = QCheckBox(size_row)
        self.size_preset = QComboBox(size_row)
        for value in (1024, 1024**2, 10 * 1024**2, "custom"):
            self.size_preset.addItem("", value)
        self.custom_size_controls = QWidget(size_row)
        custom_size_layout = QHBoxLayout(self.custom_size_controls)
        custom_size_layout.setContentsMargins(*insets("none"))
        custom_size_layout.setSpacing(space("xs"))
        self.custom_size = QDoubleSpinBox(self.custom_size_controls)
        self.custom_size.setDecimals(3)
        self.custom_size.setRange(0.001, 1_000_000_000)
        self.custom_size.setValue(1)
        self.size_unit = QComboBox(self.custom_size_controls)
        for power in range(4):
            self.size_unit.addItem("", 1024**power)
        self.size_unit.setCurrentIndex(2)
        custom_size_layout.addWidget(self.custom_size)
        custom_size_layout.addWidget(self.size_unit)
        size_layout.addWidget(self.ignore_small_check)
        size_layout.addWidget(self.size_preset)
        size_layout.addWidget(self.custom_size_controls)
        size_layout.addStretch()
        grid.addWidget(size_row, 2, 0, 1, 6)
        self.ignore_small_check.toggled.connect(self._size_filter_changed)
        self.size_preset.currentIndexChanged.connect(self._size_filter_changed)
        self.custom_size.lineEdit().textChanged.connect(self._validate)
        self.size_unit.currentIndexChanged.connect(self._validate)
        self.custom_range = QWidget(self.conditions)
        custom = QHBoxLayout(self.custom_range)
        custom.setContentsMargins(*insets("none"))
        custom.setSpacing(space("sm"))
        self.start_label, self.end_label = QLabel(self.custom_range), QLabel(self.custom_range)
        bind_style(self.start_label, "color: {secondary};")
        bind_style(self.end_label, "color: {secondary};")
        now = QDateTime.currentDateTime()
        self.start_time, self.end_time = QDateTimeEdit(now.addSecs(-86400)), QDateTimeEdit(now)
        for edit in (self.start_time, self.end_time):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
            edit.dateTimeChanged.connect(self._validate)
        self.start_label.setBuddy(self.start_time)
        self.end_label.setBuddy(self.end_time)
        self.start_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.end_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        for widget in (self.start_label, self.start_time, self.end_label, self.end_time):
            custom.addWidget(widget, 1 if isinstance(widget, QDateTimeEdit) else 0)
        grid.addWidget(self.custom_range, 3, 1, 1, 5)
        self.custom_range.hide()
        grid.setColumnStretch(4, 1)
        self.preset.currentIndexChanged.connect(self._preset_changed)
        self.path_edit.textChanged.connect(self._validate)
        self.files_check.toggled.connect(self._validate)
        self.folders_check.toggled.connect(self._validate)
        controls_card_layout.addWidget(self.conditions)

        self.rule_label = QLabel(self._controls_card)
        self.rule_label.setWordWrap(True)
        bind_style(self.rule_label, f"color: {{secondary}}; font-size: {font_px('caption')}px;")
        controls_card_layout.addWidget(self.rule_label)

        controls_card_layout.addWidget(make_hairline_divider(self._controls_card))

        self.search = QLineEdit(self._controls_card)
        self.search.setClearButtonEnabled(True)
        controls_card_layout.addWidget(self.search)
        layout.addWidget(self._controls_card)
        self.model = RecentResultsModel(self)
        self.proxy = RecentFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(RecentResultsModel.SORT_ROLE)
        self.proxy.setFilterKeyColumn(4)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.tree = QTableView(self)
        self.tree.setModel(self.proxy)
        self.tree.setShowGrid(False)
        self.tree.setWordWrap(False)
        self.tree.verticalHeader().hide()
        self.tree.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.tree.verticalHeader().setDefaultSectionSize(max(24, self.fontMetrics().height() + 8))
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.tree.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tree.horizontalHeader().setStretchLastSection(False)
        self.tree.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 170), (1, 65), (2, 105), (5, 100)):
            self.tree.setColumnWidth(column, width)
        self._fit_recent_time_column()
        self.tree.selectionModel().currentChanged.connect(self._selection_changed)
        self.tree.doubleClicked.connect(self._reveal_selected)
        layout.addWidget(self.tree, 1)
        progress_frame = DialogCardFrame(self)
        progress_layout = QVBoxLayout(progress_frame)
        progress_layout.setContentsMargins(*insets("md", "sm"))
        progress_layout.setSpacing(space("xs"))
        self.status_label = QLabel(progress_frame)
        self.status_label.setWordWrap(True)
        bind_style(self.status_label, "color: {text}; font-weight: 500;")
        progress_layout.addWidget(self.status_label)
        self.path_status = QLabel(progress_frame)
        self.path_status.setTextFormat(Qt.TextFormat.PlainText)
        self.path_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bind_style(self.path_status, f"color: {{secondary}}; font-size: {font_px('caption')}px;")
        progress_layout.addWidget(self.path_status)
        self.progress_bar = QProgressBar(progress_frame)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_bar)
        layout.addWidget(progress_frame)
        self.summary_label = QLabel(self)
        self.summary_label.setWordWrap(True)
        bind_style(self.summary_label, f"color: {{secondary}}; font-size: {font_px('footnote')}px;")
        layout.addWidget(self.summary_label)
        layout.addWidget(make_hairline_divider(self))
        actions = QHBoxLayout()
        actions.setSpacing(space("md"))
        self.permission_button = QPushButton(self)
        self.permission_button.clicked.connect(self._grant_access)
        self.permission_button.hide()
        actions.addWidget(self.permission_button)
        actions.addStretch()
        self.btn_reveal_finder = QPushButton(self)
        self.btn_reveal_finder.clicked.connect(self._reveal_selected)
        self.btn_move_trash = QPushButton(self)
        self.btn_move_trash.setAutoDefault(False)
        self.btn_move_trash.clicked.connect(self._move_to_trash)
        self.btn_open_in_panel = QPushButton(self)
        self.btn_open_in_panel.clicked.connect(self._open_in_panel)
        actions.addWidget(self.btn_reveal_finder)
        actions.addWidget(self.btn_move_trash)
        actions.addWidget(self.btn_open_in_panel)
        self.scan_button = QPushButton(self)
        self.scan_button.clicked.connect(self.start_scan)
        self.cancel_button = QPushButton(self)
        self.cancel_button.clicked.connect(self._cancel)
        self.cancel_button.setEnabled(False)
        self.close_button = QPushButton(self)
        self.close_button.clicked.connect(self.close)
        for widget in (self.scan_button, self.cancel_button, self.close_button):
            actions.addWidget(widget)
        layout.addLayout(actions)
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(150)
        self._flush_timer.timeout.connect(self._flush_rows)
        self._selection_changed()

    def build_query(self) -> RecentQuery:
        raw = self.path_edit.text().strip()
        if not raw or "://" in raw:
            raise ValueError("invalid root")
        root = os.path.abspath(expand_user(raw))
        if self.preset.currentData() == "custom":
            since = datetime.fromtimestamp(self.start_time.dateTime().toMSecsSinceEpoch() / 1000, timezone.utc)
            until = datetime.fromtimestamp(self.end_time.dateTime().toMSecsSinceEpoch() / 1000, timezone.utc)
        else:
            until = datetime.now(timezone.utc)
            since = until - timedelta(hours={"hour": 1, "day": 24, "week": 168}[self.preset.currentData()])
        minimum = 0
        if self.ignore_small_check.isChecked():
            selected_size = self.size_preset.currentData()
            if selected_size == "custom":
                if not self.custom_size.hasAcceptableInput():
                    raise ValueError("invalid minimum file size")
                size = Decimal(str(self.custom_size.value())) * self.size_unit.currentData()
                minimum = int(size.to_integral_value(rounding=ROUND_CEILING))
            else:
                minimum = selected_size
        query = RecentQuery(root, since, until, self.files_check.isChecked(), self.folders_check.isChecked(), minimum)
        query.arguments()
        return query

    def _validate(self) -> None:
        try:
            self.build_query()
            valid = True
        except ValueError:
            valid = False
        self.scan_button.setEnabled(valid and not self._scanning and not self._trash_busy)
        message = tr("Enter a valid minimum file size.") if self._invalid_custom_size() else tr("Please check the search directory, file types, and time range.")
        self.scan_button.setToolTip("" if valid else message)

    def _invalid_custom_size(self) -> bool:
        return (self.ignore_small_check.isChecked() and self.size_preset.currentData() == "custom"
                and not self.custom_size.hasAcceptableInput())

    def _size_filter_changed(self) -> None:
        enabled = self.ignore_small_check.isChecked()
        self.size_preset.setEnabled(enabled)
        self.custom_size_controls.setVisible(enabled and self.size_preset.currentData() == "custom")
        self._validate()

    def _preset_changed(self) -> None:
        self.custom_range.setVisible(self.preset.currentData() == "custom")
        self._validate()

    def start_scan(self) -> None:
        if self._closed or self._scanning or self._trash_busy:
            return
        try:
            query = self.build_query()
        except ValueError:
            self._on_error("invalid_size" if self._invalid_custom_size() else "invalid_query")
            return
        self.model.clear()
        self._pending.clear()
        self._summary = RecentSummary()
        self._phase = "scan"
        self._state, self._error_code, self._progress_path = "scanning", "", ""
        self._scanning = True
        self.conditions.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.permission_button.hide()
        self.progress_bar.setRange(0, 0)
        self._flush_timer.start()
        self._refresh_status()
        if not self._bridge.run_recent(query) and self._scanning:
            self._on_error("unavailable")

    def _on_items(self, entries: list[RecentEntry]) -> None:
        if self._scanning:
            self._pending.extend(entries)

    def _on_removed(self, paths: list[str]) -> None:
        if self._scanning:
            self._pending.extend(paths)

    def _flush_rows(self) -> None:
        if self._pending:
            changes: dict[str, RecentEntry | str] = {}
            for _ in range(min(512, len(self._pending))):
                change = self._pending.popleft()
                changes[change.path if isinstance(change, RecentEntry) else change] = change
            self.model.remove_paths([path for path, change in changes.items() if isinstance(change, str)])
            self.model.append_entries([change for change in changes.values() if isinstance(change, RecentEntry)])
            self._refresh_status()

    def _on_progress(self, progress: dict[str, Any]) -> None:
        if self._scanning:
            self._progress_path = progress["path"]
            self._phase = progress.get("phase", "scan")
            self._summary = RecentSummary(scanned=progress["scanned"])
            self._refresh_status()

    def _on_finished(self, summary: RecentSummary) -> None:
        if not self._scanning:
            return
        self._summary = summary
        self._state = "cancelled" if summary.cancelled else summary.scan_status
        self._error_code = summary.error_code
        self._end_scan()

    def _on_error(self, code: str) -> None:
        if self._closed or (self._trash_busy and not self._scanning):
            return
        self._state, self._error_code = "error", code
        self._end_scan()

    def _end_scan(self) -> None:
        if self._closed:
            return
        self.cancel_button.setEnabled(False)
        self._flush_timer.stop()
        self._flush_rows()
        if self._pending:
            QTimer.singleShot(0, self, self._end_scan)
            return
        self._scanning = False
        self.model.finish_scan()
        self.conditions.setEnabled(not self._trash_busy)
        self.cancel_button.setEnabled(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if self._state == "complete" else 0)
        self._validate()
        self._refresh_status()
        if self._trash_target is not None:
            self._start_trash()

    def _cancel(self) -> None:
        if self._scanning:
            self._state = "cancelling"
            self.cancel_button.setEnabled(False)
            self._bridge.cancel_recent()
            self._refresh_status()

    def _refresh_status(self) -> None:
        messages = {
            "ready": tr("Ready to scan"),
            "scanning": tr("Searching Spotlight...") if self._phase == "spotlight" else tr("Scanning..."),
            "cancelling": tr("Cancelling..."),
            "cancelled": tr("Search cancelled. Partial results are shown."),
            "partial": tr("Some items could not be read. Folder sizes are lower bounds."),
            "complete": tr("Scan complete") if self.model.rowCount() else tr("No files or folders match this time range."),
            "trashing": tr("Moving to Trash..."),
            "trashed": tr("Moved to Trash. Search again to refresh folder sizes."),
        }
        errors = {
            "invalid_size": tr("Enter a valid minimum file size."),
            "invalid_query": tr("Please check the search directory, file types, and time range."),
            "permission_denied": tr("Permission denied"), "not_found": tr("Directory not found"),
            "read_error": tr("Cannot access this item"),
            "unavailable": tr("System tools are unavailable. Install or update ATBCmder and try again."),
        }
        error = errors.get(self._error_code, tr("The scan could not finish. Update the system tools and try again."))
        self.status_label.setText(messages.get(self._state, error))
        if self._trash_busy and self._scanning:
            self.status_label.setText(tr("Stopping search before moving to Trash..."))
        self.path_status.setText(self._progress_path)
        self.path_status.setToolTip(self._progress_path)
        self.permission_button.setVisible(sys.platform == "darwin" and not self._scanning and self._error_code == "permission_denied")
        files = self.model.files
        folders = self.model.folders
        self.summary_label.setText(safe_tr("%d files, %d folders; %d scanned, %d skipped", files, folders, self._summary.scanned, self._summary.skipped))
        self.layout().activate()
        self.setMinimumWidth(max(720, self.layout().minimumSize().width()))

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Directory"), self.path_edit.text())
        if path:
            self.path_edit.setText(path)

    def _grant_access(self) -> None:
        from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
        dialog = PermissionOnboardingDialog(self, target_path=expand_user(self.path_edit.text().strip()))
        dialog.show()

    def _selection_changed(self, *_: object) -> None:
        enabled = self.tree.currentIndex().isValid()
        self.btn_reveal_finder.setEnabled(enabled)
        self.btn_open_in_panel.setEnabled(enabled)
        self.btn_move_trash.setEnabled(enabled and not self._trash_busy)

    def _move_to_trash(self) -> None:
        if self._closed or self._trash_busy:
            return
        path = self._selected_path()
        if not path:
            return
        try:
            target = TrashTarget.capture(path)
        except OSError as exc:
            QMessageBox.warning(self, tr("Trash Error"), tr("Failed to move to Trash: %1").replace("%1", str(exc)))
            return
        self._trash_busy = True
        self._selection_changed()
        self._validate()
        self.conditions.setEnabled(False)
        answer = QMessageBox.question(
            self, tr("Move to Trash"),
            tr("Are you sure you want to move '%1' to Trash?").replace("%1", os.path.basename(path)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if self._closed:
            return
        if answer != QMessageBox.StandardButton.Yes:
            self._trash_busy = False
            self.conditions.setEnabled(not self._scanning)
            self._selection_changed()
            self._validate()
            return
        self._trash_target = target
        if self._scanning:
            self._cancel()
        else:
            self._start_trash()

    def _start_trash(self) -> None:
        target, self._trash_target = self._trash_target, None
        if self._closed or target is None:
            return
        self._before_trash_state, self._state = self._state, "trashing"
        self._trash_worker = TrashWorker(target)
        self._trash_worker.finished.connect(self._on_trashed)
        self._progress_path = target.path
        self.progress_bar.setRange(0, 0)
        self._refresh_status()
        self._trash_worker.start()

    def _on_trashed(self) -> None:
        worker, self._trash_worker = self._trash_worker, None
        if self._closed or worker is None:
            return
        self._trash_busy = False
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.conditions.setEnabled(True)
        self._state = self._before_trash_state
        if worker.result.success:
            selected = self.tree.currentIndex().data(Qt.ItemDataRole.UserRole)
            self.model.remove_trashed(worker.target.path)
            if selected:
                self.tree.setCurrentIndex(self.proxy.mapFromSource(self.model.index_for_path(selected)))
            self._state, self._error_code = "trashed", ""
        self._selection_changed()
        self._validate()
        self._refresh_status()
        if not worker.result.success:
            detail = (tr("The item changed since it was selected. Search again and retry.")
                      if worker.changed else worker.result.message)
            QMessageBox.warning(self, tr("Trash Error"), tr("Failed to move to Trash: %1").replace("%1", detail))

    def _selected_path(self) -> str:
        path = self.tree.currentIndex().data(Qt.ItemDataRole.UserRole)
        if not path:
            return ""
        if not os.path.lexists(path):
            QMessageBox.warning(self, tr("Path Not Found"), safe_tr("The path no longer exists: %s", path))
            return ""
        return path

    def _open_in_panel(self) -> None:
        path = self._selected_path()
        if path:
            self.open_in_panel_requested.emit(path)
            if self.parentWidget():
                self.parentWidget().raise_()
                self.parentWidget().activateWindow()

    def _reveal_selected(self, *_: object) -> None:
        path = self._selected_path()
        if not path:
            return
        if sys.platform == "darwin":
            success, _pid = QProcess.startDetached("/usr/bin/open", ["-R", path])
        elif sys.platform == "win32":
            success, _pid = QProcess.startDetached("explorer.exe", [f"/select,{os.path.normpath(path)}"])
        else:
            target = os.path.dirname(path) if os.path.isfile(path) else path
            success = QDesktopServices.openUrl(QUrl.fromLocalFile(target))
        if not success:
            QMessageBox.warning(self, tr("Error"), safe_tr("Could not open the file manager for: %s", path))

    def _fit_recent_time_column(self) -> None:
        """Keep the Matched modification time header unclipped across languages."""
        fm = self.tree.horizontalHeader().fontMetrics()
        needed = max(200, fm.horizontalAdvance(tr("Matched modification time")) + 32)
        if self.tree.columnWidth(3) < needed:
            self.tree.setColumnWidth(3, needed)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Recent Changes"))
        self._header_bar.set_title(tr("Recent Changes"))
        self._header_bar.set_subtitle(tr("Find recently modified files and folders, sorted by disk usage."))
        self.rule_label.setText(tr("Folders match their own timestamp or directly contained files. Sizes include all contents."))
        self.path_label.setText(tr("Path:"))
        self.browse_button.setText(tr("Browse..."))
        self.files_check.setText(tr("Files"))
        self.folders_check.setText(tr("Folders"))
        self.ignore_small_check.setText(tr("Ignore files smaller than:"))
        self.ignore_small_check.setToolTip(tr("Smaller files do not match; folder sizes still include all contents. 1 KB = 1024 bytes."))
        for index, text in enumerate((tr("1 KB"), tr("1 MB"), tr("10 MB"), tr("Custom size"))):
            self.size_preset.setItemText(index, text)
        for index, text in enumerate((tr("B"), tr("KB"), tr("MB"), tr("GB"))):
            self.size_unit.setItemText(index, text)
        self.custom_size.setAccessibleName(tr("Minimum file size"))
        self.size_unit.setAccessibleName(tr("Size unit"))
        self._size_filter_changed()
        for index, text in enumerate((tr("Last hour"), tr("Last day"), tr("Last week"), tr("Custom time range"))):
            self.preset.setItemText(index, text)
        self.start_label.setText(tr("Start time:"))
        self.end_label.setText(tr("End time:"))
        self.search.setPlaceholderText(tr("Filter results by name or path; display only, scan scope unchanged"))
        self.search.setToolTip(tr("Enter part of a name or path (e.g. .zip or Downloads) to filter results instantly.\nMatching is case-insensitive. Clear the text to show all results.\nThis only filters the displayed list; it does not start a new scan or narrow the scan scope."))
        self.search.setAccessibleName(tr("Filter results by name or path"))
        self.search.setAccessibleDescription(self.search.toolTip())
        self.scan_button.setText(tr("Search"))
        self.cancel_button.setText(tr("Cancel"))
        self.close_button.setText(tr("Close"))
        self.btn_reveal_finder.setText(tr("Reveal in Finder") if sys.platform == "darwin" else tr("Open in File Manager"))
        self.btn_open_in_panel.setText(tr("Open in ATBCmder Panel"))
        self.btn_move_trash.setText(tr("Move to Trash"))
        self.permission_button.setText(tr("Grant Filesystem Access"))
        self.model.retranslate_ui()
        self._fit_recent_time_column()
        self._validate()
        self._refresh_status()

    def _cleanup(self) -> None:
        self._cleanup_i18n()
        if self._closed:
            return
        self._closed = True
        self._trash_target = None
        if self._trash_worker is not None:
            safe_disconnect(self._trash_worker.finished, self._on_trashed)
            self._trash_worker.requestInterruption()
            self._trash_worker = None
        self._flush_timer.stop()
        if self._scanning:
            self._bridge.cancel_recent(discard=True)
        if self._bridge_connected:
            self._bridge_connected = False
            for signal, slot in ((self._bridge.recent_items, self._on_items),
                                 (self._bridge.recent_removed, self._on_removed),
                                 (self._bridge.recent_progress, self._on_progress),
                                 (self._bridge.recent_finished, self._on_finished),
                                 (self._bridge.recent_error, self._on_error)):
                safe_disconnect(signal, slot)
        self._pending.clear()
        self.model.clear()

    def done(self, result: int) -> None:
        self._cleanup()
        super().done(result)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._cleanup()
        super().closeEvent(event)
