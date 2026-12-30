"""
Directory Synchronizer Dialog (cm_SyncDirs / fsyncdirsdlg.pas).
Compares left and right paths, highlights differences, and synchronizes them.
"""
from __future__ import annotations

import csv
import os
import sys

from PySide6.QtCore import QEvent, Qt, QItemSelection, QItemSelectionModel, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QCheckBox, QTableWidget, QProgressBar, QGroupBox,
    QMessageBox, QHeaderView, QDialogButtonBox, QFileDialog, QMenu, QComboBox,
    QSizePolicy
)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QKeySequence

from ..core.config import Config
from ..core.i18n import tr, safe_tr
from ..core.operation_log import LogCategory, LogStatus, log_operation
from ..core.theme_manager import ThemeManager
from ..core.theme_tokens import ensure_contrast
from .diff_viewer import DiffViewerDialog
from .universal_viewer import UniversalViewerDialog

# Re-exports keep the historical ``atbcmder.ui.sync_dirs_dlg`` import paths working.
from ..core.sync_dirs_common import (  # noqa: F401
    _MTIME_TOLERANCE_SECS,
    OP_EQUAL,
    OP_COPY_RIGHT,
    OP_COPY_LEFT,
    OP_DELETE_RIGHT,
    OP_DELETE_LEFT,
    OP_DELETE_BOTH,
    OP_CONFLICT,
    OP_DO_NOTHING,
    SyncDiffItem,
    _stat_fingerprint,
    _stat_metadata,
    _directory_identity,
    _SnapshotCancelledError,
    _path_snapshot,
    _directories_overlap,
    _path_parent_within_root,
    _StaleSyncActionError,
)
from ..core.sync_dirs_workers import (
    SyncCompareWorker,
    SyncExecuteWorker,
)
from .sync_dirs_common import (
    SyncTableWidgetItem,
    _format_file_size,
    _format_mtime,
    _reveal_in_finder,
)
from .sync_dirs_subdialogs import (
    OverwriteConfirmDialog,
    SyncPerformDialog,
    SyncErrorsDialog,
)
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogCardFrame, FilterPillCheckBox, make_hairline_divider
from .main_window_support import _safe_delete_later
from .in_window_feedback import notify_in_window
from .theme_binding import bind_style


class SyncDirsDialog(QDialog):
    """
    Directory synchronization tool window (cm_SyncDirs).
    Provides side-by-side directory diffing, inspection, and synchronization.
    """
    # Allowed operations cycling order for user overrides
    _OP_CYCLE = [OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH]

    def __init__(
        self,
        left_dir: str,
        right_dir: str,
        selected_items: list[str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.left_dir = left_dir if "://" in left_dir else os.path.abspath(left_dir)
        self.right_dir = right_dir if "://" in right_dir else os.path.abspath(right_dir)
        self.selected_items = list(selected_items) if selected_items else []
        self.has_synced = False  # Track whether sync succeeded for parent refresh
        self._comparison_complete = False
        self._active_compare_signature: tuple[object, ...] | None = None
        self._compared_signature: tuple[object, ...] | None = None
        self._stopping = False
        self._pending_close_result: int | None = None
        self._needs_recompare_after_sync = False
        self._theme_connected = False
        self.setWindowTitle(tr("Synchronize Directories"))
        self.resize(1020, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.diffs: list[SyncDiffItem] = []
        self._diff_index: dict[str, int] = {}

        self.comp_worker: SyncCompareWorker | None = None
        self.exec_worker: SyncExecuteWorker | None = None
        self._worker_finalize_timer = QTimer(self)
        self._worker_finalize_timer.setSingleShot(True)
        self._worker_finalize_timer.timeout.connect(self._finalize_worker_state)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("xl"))
        layout.setSpacing(space("md"))

        # -- Directories display and editing --
        self.dir_card = DialogCardFrame(self)
        dir_layout = QHBoxLayout(self.dir_card)
        dir_layout.setContentsMargins(*insets("md"))
        dir_layout.setSpacing(space("sm"))

        # Left directory box
        self.left_label = QLabel(tr("Left:"), self)
        dir_layout.addWidget(self.left_label)
        self.left_dir_edit = QLineEdit(self.left_dir, self)
        self.left_browse_btn = QPushButton("...", self)
        self.left_browse_btn.setToolTip(tr("Select the source directory on the left"))
        self.left_browse_btn.setMinimumWidth(34)
        self.left_browse_btn.setProperty("variant", "inline")
        self.left_browse_btn.setAutoDefault(False)
        self.left_browse_btn.setDefault(False)
        self.left_browse_btn.clicked.connect(self._browse_left_dir)
        dir_layout.addWidget(self.left_dir_edit)
        dir_layout.addWidget(self.left_browse_btn)

        # Swap button
        self.swap_btn = QPushButton("⇄", self)
        self.swap_btn.setToolTip(tr("Swap Left and Right directories and re-compare"))
        self.swap_btn.setMinimumWidth(34)
        self.swap_btn.setProperty("variant", "inline")
        self.swap_btn.setAutoDefault(False)
        self.swap_btn.setDefault(False)
        self.swap_btn.clicked.connect(self._on_swap_dirs)
        dir_layout.addWidget(self.swap_btn)

        # Right directory box
        self.right_label = QLabel(tr("Right:"), self)
        dir_layout.addWidget(self.right_label)
        self.right_dir_edit = QLineEdit(self.right_dir, self)
        self.right_browse_btn = QPushButton("...", self)
        self.right_browse_btn.setToolTip(tr("Select the target directory on the right"))
        self.right_browse_btn.setMinimumWidth(34)
        self.right_browse_btn.setProperty("variant", "inline")
        self.right_browse_btn.setAutoDefault(False)
        self.right_browse_btn.setDefault(False)
        self.right_browse_btn.clicked.connect(self._browse_right_dir)
        dir_layout.addWidget(self.right_dir_edit)
        dir_layout.addWidget(self.right_browse_btn)

        layout.addWidget(self.dir_card)

        # -- Settings group --
        self.settings_group = QGroupBox(tr("Synchronize Settings"), self)
        settings_layout = QHBoxLayout(self.settings_group)
        settings_layout.setSpacing(space("xl"))

        self.recursive_cb = QCheckBox(tr("Compare subdirectories"), self.settings_group)
        self.recursive_cb.setToolTip(tr("Recursively dive into all subdirectories to compare files across every nested level"))
        self.recursive_cb.setChecked(True)

        self.content_cb = QCheckBox(tr("Compare by content"), self.settings_group)
        self.content_cb.setToolTip(tr("Perform byte-by-byte content comparison; slower, but catches differing files even if dates match"))
        self.ignore_date_cb = QCheckBox(tr("Ignore date"), self.settings_group)
        self.ignore_date_cb.setToolTip(tr("Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones"))
        self.asymmetric_cb = QCheckBox(
            tr("Asymmetric (Left -> Right Mirror)"), self.settings_group
        )
        self.asymmetric_cb.setToolTip(tr("Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left"))
        self.asymmetric_cb.stateChanged.connect(self._on_asymmetric_changed)

        self.only_selected_cb = QCheckBox(tr("Only selected"), self.settings_group)
        if self.selected_items:
            self.only_selected_cb.setChecked(True)
            self.only_selected_cb.setEnabled(True)
            self.only_selected_cb.setText(safe_tr("Only selected (%d)", len(self.selected_items)))
            self.only_selected_cb.setToolTip(tr("Limit comparison only to the files and folders selected in the main panel"))
        else:
            self.only_selected_cb.setChecked(False)
            self.only_selected_cb.setEnabled(False)
            self.only_selected_cb.setToolTip(
                tr("Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)")
            )
        self.only_selected_cb.stateChanged.connect(self._on_only_selected_changed)

        self.filter_label = QLabel(tr("Filter:"), self.settings_group)
        self.filter_edit = QComboBox(self.settings_group)
        self.filter_edit.setEditable(True)
        self.filter_edit.setInsertPolicy(QComboBox.InsertPolicy.InsertAtTop)
        self.filter_edit.setFixedWidth(140)
        self.filter_edit.setToolTip(
            tr("Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.")
        )

        settings_layout.addWidget(self.recursive_cb)
        settings_layout.addWidget(self.content_cb)
        settings_layout.addWidget(self.ignore_date_cb)
        settings_layout.addWidget(self.asymmetric_cb)
        settings_layout.addWidget(self.only_selected_cb)
        settings_layout.addStretch()
        settings_layout.addWidget(self.filter_label)
        settings_layout.addWidget(self.filter_edit)

        layout.addWidget(self.settings_group)

        # -- Display filter pill buttons --
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(space("sm"))
        self.show_label = QLabel(tr("Show:"), self)
        filter_bar.addWidget(self.show_label)

        self.show_copy_right_cb = FilterPillCheckBox(tr("→ Copy Right"), "success", self)
        self.show_copy_right_cb.setToolTip(tr("Show files that need to be copied or updated from Left to Right"))
        self.show_copy_right_cb.setChecked(True)

        self.show_copy_left_cb = FilterPillCheckBox(tr("← Copy Left"), "accent", self)
        self.show_copy_left_cb.setToolTip(tr("Show files that need to be copied or updated from Right to Left"))
        self.show_copy_left_cb.setChecked(True)

        self.show_delete_cb = FilterPillCheckBox(tr("✕ Delete"), "danger", self)
        self.show_delete_cb.setToolTip(tr("Show files marked for deletion on either or both sides"))
        self.show_delete_cb.setChecked(True)

        self.show_equal_cb = FilterPillCheckBox(tr("= Equal"), "secondary", self)
        self.show_equal_cb.setToolTip(tr("Show files that are completely identical on both sides"))
        self.show_equal_cb.setChecked(False)

        self.show_conflict_cb = FilterPillCheckBox(tr("≠ Conflict / Skip"), "warning", self)
        self.show_conflict_cb.setToolTip(tr("Show items with conflicts (like file vs directory) or manually skipped entries"))
        self.show_conflict_cb.setChecked(True)

        self.show_duplicates_cb = FilterPillCheckBox(tr("Duplicates"), "secondary", self)
        self.show_duplicates_cb.setToolTip(tr("Show files that exist on both sides, whether identical or different"))
        self.show_duplicates_cb.setChecked(True)

        self.show_singles_cb = FilterPillCheckBox(tr("Singles"), "secondary", self)
        self.show_singles_cb.setToolTip(tr("Show orphan files that exist on one side only"))
        self.show_singles_cb.setChecked(True)

        for cb in (
            self.show_copy_right_cb,
            self.show_copy_left_cb,
            self.show_delete_cb,
            self.show_equal_cb,
            self.show_conflict_cb,
            self.show_duplicates_cb,
            self.show_singles_cb,
        ):
            cb.stateChanged.connect(self._apply_display_filter)
            filter_bar.addWidget(cb)

        filter_bar.addStretch()
        layout.addLayout(filter_bar)

        # -- Comparison table (Classic 7-Column Layout) --
        self.table = QTableWidget(self)
        self.table.setObjectName("SyncDiffTable")
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            tr("Relative Path"),
            tr("Left Size"),
            tr("Left Date"),
            tr("Direction"),
            tr("Right Date"),
            tr("Right Size"),
            tr("Status"),
        ])
        dir_header = self.table.horizontalHeaderItem(3)
        if dir_header:
            dir_header.setToolTip(tr("Double-click to change sync action"))
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        default_widths = [0, 90, 150, 100, 150, 90, 160]
        for col in range(1, 7):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(col, default_widths[col])
        self._ensure_direction_column_width()

        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)

        layout.addWidget(self.table)

        # -- Progress bar and status label --
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_lbl = QLabel(tr("Ready. Click 'Compare' to inspect directories."), self)
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bind_style(self.status_lbl, "color: {secondary};")

        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_lbl)

        layout.addWidget(make_hairline_divider(self))

        # -- Action buttons --
        btn_layout = QHBoxLayout()
        self.compare_btn = QPushButton(tr("Compare"), self)
        self.compare_btn.setToolTip(tr("Scan both directories and list all differences between them"))
        self.compare_btn.setDefault(True)
        self.compare_btn.clicked.connect(self._on_compare)

        self.sync_btn = QPushButton(tr("Synchronize"), self)
        self.sync_btn.setToolTip(tr("Open pre-flight dialog to preview and execute the file copy and delete operations"))
        self.sync_btn.setAutoDefault(False)
        self.sync_btn.setDefault(False)
        self.sync_btn.setEnabled(False)
        self.sync_btn.clicked.connect(self._on_sync)

        self.stop_btn = QPushButton(tr("Stop"), self)
        self.stop_btn.setToolTip(tr("Immediately cancel the ongoing directory comparison or file synchronization"))
        self.stop_btn.setAutoDefault(False)
        self.stop_btn.setDefault(False)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)

        # Convenience aliases for programmatic access & demo automation
        self.btn_compare = self.compare_btn
        self.btn_sync = self.sync_btn
        self.btn_stop = self.stop_btn

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.compare_btn, "dlg_sync_compare")
        attach_rich_tooltip(self.sync_btn, "dlg_sync_sync")


        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close_btn = self.btn_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setToolTip(tr("Close the directory synchronization dialog"))
            close_btn.setAutoDefault(False)
            close_btn.setDefault(False)
        self.btn_box.rejected.connect(self.close)

        btn_layout.addWidget(self.compare_btn)
        btn_layout.addWidget(self.sync_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_box)

        layout.addLayout(btn_layout)

        # Constrain maximum width to avoid horizontal ballooning beyond screen geometry
        screen = self.screen() or QGuiApplication.primaryScreen()
        screen_w = screen.availableGeometry().width() if screen else 1920
        base_min_w = max(1200, self.minimumSizeHint().width())
        max_w = min(1600, max(base_min_w, int(screen_w * 0.9)))
        self.setMaximumWidth(max_w)

        self._load_settings()
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._theme_connected = True
        for control in (self.recursive_cb, self.content_cb, self.ignore_date_cb):
            control.toggled.connect(self._on_comparison_setting_changed)
        self.filter_edit.currentTextChanged.connect(self._on_comparison_setting_changed)
        self.left_dir_edit.textChanged.connect(self._on_comparison_setting_changed)
        self.right_dir_edit.textChanged.connect(self._on_comparison_setting_changed)

    def _set_diffs(self, diffs: list[SyncDiffItem]) -> None:
        self.diffs = diffs
        self._diff_index = {item.rel_path: index for index, item in enumerate(diffs)}

    def _find_diff(self, rel_path: str) -> SyncDiffItem | None:
        index = self._diff_index.get(rel_path)
        return self.diffs[index] if index is not None else None

    def _replace_diff(self, rel_path: str, item: SyncDiffItem) -> None:
        index = self._diff_index.get(rel_path)
        if index is not None:
            self.diffs[index] = item

    # ------------------------------------------------------------------
    # Settings Persistence
    # ------------------------------------------------------------------

    def _load_settings(self) -> None:
        """Load sync dialog settings and filter history from Config."""
        cfg = Config()

        def _get_bool(key: str, default: bool) -> bool:
            val = cfg.get("sync_dirs", key, default=default)
            if isinstance(val, bool):
                return val
            if isinstance(val, str):
                return val.lower() in ("true", "1", "yes")
            if isinstance(val, (int, float)):
                return bool(val)
            return default

        self.recursive_cb.setChecked(_get_bool("recursive", True))
        self.asymmetric_cb.setChecked(_get_bool("asymmetric", False))
        self.content_cb.setChecked(_get_bool("by_content", False))
        self.ignore_date_cb.setChecked(_get_bool("ignore_date", False))
        self.ignore_date_cb.setEnabled(True)

        self.show_copy_right_cb.setChecked(_get_bool("show_copy_right", True))
        self.show_copy_left_cb.setChecked(_get_bool("show_copy_left", True))
        self.show_delete_cb.setChecked(_get_bool("show_delete", True))
        self.show_equal_cb.setChecked(_get_bool("show_equal", False))
        self.show_conflict_cb.setChecked(_get_bool("show_conflict", True))
        self.show_duplicates_cb.setChecked(_get_bool("show_duplicates", True))
        self.show_singles_cb.setChecked(_get_bool("show_singles", True))

        raw_history = cfg.get("sync_dirs", "filter_history", default=["*.*"])
        if isinstance(raw_history, list):
            history = [str(x) for x in raw_history if str(x).strip()]
        elif isinstance(raw_history, str):
            history = [x.strip() for x in raw_history.split("|") if x.strip()]
        else:
            history = []
        if not history:
            history = ["*.*"]

        last_filter = str(cfg.get("sync_dirs", "last_filter", default="*.*")).strip() or "*.*"
        if last_filter not in history:
            history.insert(0, last_filter)

        self.filter_edit.clear()
        for item in history[:15]:
            self.filter_edit.addItem(item)
        self.filter_edit.setCurrentText(last_filter)

        win_w = cfg.get("sync_dirs", "window_width", default=1020)
        win_h = cfg.get("sync_dirs", "window_height", default=600)
        if isinstance(win_w, int) and isinstance(win_h, int) and win_w > 400 and win_h > 300:
            win_w = min(win_w, self.maximumWidth())
            self.resize(win_w, win_h)

        col_widths = cfg.get("sync_dirs", "col_widths", default=[])
        if isinstance(col_widths, list) and len(col_widths) == 7:
            for col in range(1, 7):
                if isinstance(col_widths[col], int) and col_widths[col] > 10:
                    self.table.setColumnWidth(col, col_widths[col])
        self._ensure_direction_column_width()

    def _save_settings(self) -> None:
        """Save sync dialog settings, window geometry, column widths, and filter history to Config."""
        cfg = Config()
        cfg.set("sync_dirs", "recursive", self.recursive_cb.isChecked())
        cfg.set("sync_dirs", "by_content", self.content_cb.isChecked())
        cfg.set("sync_dirs", "ignore_date", self.ignore_date_cb.isChecked())
        cfg.set("sync_dirs", "asymmetric", self.asymmetric_cb.isChecked())
        cfg.set("sync_dirs", "show_copy_right", self.show_copy_right_cb.isChecked())
        cfg.set("sync_dirs", "show_copy_left", self.show_copy_left_cb.isChecked())
        cfg.set("sync_dirs", "show_delete", self.show_delete_cb.isChecked())
        cfg.set("sync_dirs", "show_equal", self.show_equal_cb.isChecked())
        cfg.set("sync_dirs", "show_conflict", self.show_conflict_cb.isChecked())
        cfg.set("sync_dirs", "show_duplicates", self.show_duplicates_cb.isChecked())
        cfg.set("sync_dirs", "show_singles", self.show_singles_cb.isChecked())

        cfg.set("sync_dirs", "window_width", min(self.width(), self.maximumWidth()))
        cfg.set("sync_dirs", "window_height", self.height())
        col_widths = [self.table.columnWidth(i) for i in range(7)]
        cfg.set("sync_dirs", "col_widths", col_widths)

        current_filter = self.filter_edit.currentText().strip() or "*.*"
        cfg.set("sync_dirs", "last_filter", current_filter)

        # Build history list: current_filter first, then combo items deduplicated, max 15
        history: list[str] = [current_filter]
        for i in range(self.filter_edit.count()):
            item = self.filter_edit.itemText(i).strip()
            if item and item not in history:
                history.append(item)
        if "*.*" not in history:
            history.append("*.*")
        history = history[:15]
        cfg.set("sync_dirs", "filter_history", history)
        cfg.save()

    # ------------------------------------------------------------------
    # Directory Browsing
    # ------------------------------------------------------------------

    def _browse_left_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Left Directory"), self.left_dir_edit.text())
        if path:
            self.left_dir_edit.setText(os.path.abspath(path))

    def _browse_right_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Right Directory"), self.right_dir_edit.text())
        if path:
            self.right_dir_edit.setText(os.path.abspath(path))

    def _on_swap_dirs(self) -> None:
        """Swap left and right directories and automatically re-compare."""
        left_val = self.left_dir_edit.text()
        right_val = self.right_dir_edit.text()
        self.left_dir_edit.setText(right_val)
        self.right_dir_edit.setText(left_val)
        self._on_compare()

    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Comparison Workflow
    # ------------------------------------------------------------------

    def _on_only_selected_changed(self, _state: int) -> None:
        """Trigger re-compare when 'Only selected' checkbox state is changed."""
        self._on_compare()

    def _current_compare_signature(self) -> tuple[object, ...]:
        left_text = self.left_dir_edit.text().strip()
        right_text = self.right_dir_edit.text().strip()
        left = left_text if "://" in left_text else os.path.abspath(left_text)
        right = right_text if "://" in right_text else os.path.abspath(right_text)
        selected = tuple(self.selected_items) if self.only_selected_cb.isChecked() else ()
        return (
            left,
            right,
            self.recursive_cb.isChecked(),
            self.content_cb.isChecked(),
            self.ignore_date_cb.isChecked(),
            self.asymmetric_cb.isChecked(),
            self.filter_edit.currentText().strip(),
            selected,
        )

    def _on_comparison_setting_changed(self, *_args: object) -> None:
        self._update_status_bar()

    def _on_compare(self) -> None:
        left_text = self.left_dir_edit.text().strip()
        right_text = self.right_dir_edit.text().strip()
        for path in (left_text, right_text):
            if "://" in path:
                QMessageBox.warning(
                    self,
                    tr("Unsupported Path Type"),
                    safe_tr("Directory synchronization currently supports local filesystem paths only:\n%s", path),
                )
                return

        self.left_dir = os.path.abspath(left_text)
        self.right_dir = os.path.abspath(right_text)

        cur_filter = self.filter_edit.currentText().strip()
        if cur_filter:
            idx = self.filter_edit.findText(cur_filter)
            if idx != -1:
                self.filter_edit.removeItem(idx)
            self.filter_edit.insertItem(0, cur_filter)
            self.filter_edit.setCurrentIndex(0)
            while self.filter_edit.count() > 15:
                self.filter_edit.removeItem(self.filter_edit.count() - 1)

        if not os.path.isdir(self.left_dir):
            QMessageBox.warning(self, tr("Invalid Directory"), safe_tr("Left directory does not exist:\n%s", self.left_dir))
            return
        if not os.path.isdir(self.right_dir):
            QMessageBox.warning(self, tr("Invalid Directory"), safe_tr("Right directory does not exist:\n%s", self.right_dir))
            return
        if _directories_overlap(self.left_dir, self.right_dir):
            QMessageBox.warning(
                self,
                tr("Overlapping Directories"),
                tr("The left and right directories must be separate trees. Neither directory may contain the other."),
            )
            return

        self._comparison_complete = False
        self._compared_signature = None
        self._active_compare_signature = self._current_compare_signature()

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self._set_diffs([])
        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.settings_group.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)

        sel_items = self.selected_items if self.only_selected_cb.isChecked() else None
        self.comp_worker = SyncCompareWorker(
            left_dir=self.left_dir,
            right_dir=self.right_dir,
            recursive=self.recursive_cb.isChecked(),
            by_content=self.content_cb.isChecked(),
            ignore_date=self.ignore_date_cb.isChecked(),
            asymmetric=self.asymmetric_cb.isChecked(),
            file_filter=self.filter_edit.currentText(),
            selected_items=sel_items,
        )
        self.comp_worker.progress.connect(self.status_lbl.setText)
        self.comp_worker.progress_bytes.connect(self._on_compare_byte_progress)
        self.comp_worker.finished_compare.connect(self._on_compare_finished)
        self.comp_worker.finished.connect(self._on_worker_thread_finished)
        self.comp_worker.start()

    def _on_compare_finished(self, diffs: list[SyncDiffItem]) -> None:
        self._set_diffs(diffs)
        self._comparison_complete = not bool(
            self.comp_worker
            and (self.comp_worker.scan_errors or self.comp_worker.cancelled)
        )
        self._compared_signature = self._active_compare_signature
        self._active_compare_signature = None
        if self.comp_worker and self.comp_worker.scan_errors:
            log_operation(
                "Sync comparison could not read these paths:\n" + "\n".join(self.comp_worker.scan_errors),
                [LogCategory.COPY_MOVE_LINK],
                LogStatus.ERROR,
            )
        if self.comp_worker and self.comp_worker.scan_errors:
            QMessageBox.warning(
                self,
                tr("Comparison Incomplete"),
                safe_tr(
                    "Could not read %d path(s). Synchronization is disabled until a complete comparison succeeds.",
                    len(self.comp_worker.scan_errors),
                ),
            )
        elif self.comp_worker and self.comp_worker.cancelled:
            self.status_lbl.setText(tr("Cancelled."))

        self._apply_display_filter()
        self._update_status_bar()
        if not self.comp_worker or not self.comp_worker.isRunning():
            self._finalize_worker_state()

    # ------------------------------------------------------------------
    # Display and Filtering
    # ------------------------------------------------------------------

    def _ensure_direction_column_width(self) -> None:
        """Keep column 3 wide enough for the Direction header across translations."""
        header = self.table.horizontalHeader()
        item = self.table.horizontalHeaderItem(3)
        text = item.text() if item else tr("Direction")
        needed = max(96, header.fontMetrics().horizontalAdvance(text) + 28)
        if self.table.columnWidth(3) < needed:
            self.table.setColumnWidth(3, needed)

    @staticmethod
    def _color_for_op(op: str) -> QColor:
        """Return theme-aware foreground color for operation type."""
        manager = ThemeManager.instance()
        if manager.is_dark():
            tokens = manager.tokens()
            surface = tokens.surface
            if op == OP_COPY_RIGHT:
                return QColor(ensure_contrast(tokens.success, surface))
            elif op == OP_COPY_LEFT:
                return QColor(ensure_contrast(tokens.accent, surface))
            elif op in (OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH):
                return QColor(ensure_contrast(tokens.danger, surface))
            elif op == OP_CONFLICT:
                return QColor(ensure_contrast(tokens.warning, surface))
            elif op == OP_DO_NOTHING:
                return QColor(ensure_contrast(tokens.secondary, surface))
            elif op == OP_EQUAL:
                return QColor(ensure_contrast(tokens.secondary, surface))
            return QColor(tokens.text)

        if op == OP_COPY_RIGHT:
            return QColor(0, 128, 0)
        elif op == OP_COPY_LEFT:
            return QColor(0, 102, 204)
        elif op in (OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH):
            return QColor(204, 0, 0)
        elif op == OP_CONFLICT:
            return QColor(255, 69, 0)
        elif op == OP_DO_NOTHING:
            return QColor(128, 128, 128)
        elif op == OP_EQUAL:
            return QColor(100, 100, 100)
        return QColor(0, 0, 0)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._refresh_row_colors()

    def _refresh_row_colors(self) -> None:
        """Re-apply foreground colors for all existing rows on theme polarity changes."""
        for row in range(self.table.rowCount()):
            rel_item = self.table.item(row, 0)
            dir_item = self.table.item(row, 3)
            op = ""
            if rel_item is not None:
                rel_p = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                diff = self._find_diff(rel_p)
                if diff is not None:
                    op = diff.operation
            if not op and dir_item is not None:
                op = dir_item.data(Qt.ItemDataRole.UserRole) or dir_item.text()
            row_color = self._color_for_op(op)
            for col_idx in range(self.table.columnCount()):
                item_col = self.table.item(row, col_idx)
                if item_col is not None:
                    item_col.setForeground(row_color)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.PaletteChange):
            self._refresh_row_colors()
        super().changeEvent(event)

    def _update_status_bar(self) -> None:
        """Dynamically recalculate status bar statistics and sync button state."""
        diffs = self.diffs
        total = len(diffs)
        equal_cnt = sum(1 for d in diffs if d.operation == OP_EQUAL)
        copy_r_cnt = sum(1 for d in diffs if d.operation == OP_COPY_RIGHT)
        copy_l_cnt = sum(1 for d in diffs if d.operation == OP_COPY_LEFT)
        del_r_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_RIGHT)
        del_l_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_LEFT)
        del_b_cnt = sum(1 for d in diffs if d.operation == OP_DELETE_BOTH)
        conflict_cnt = sum(1 for d in diffs if d.operation in (OP_CONFLICT, OP_DO_NOTHING))

        status_text = safe_tr(
            "Files found: %d  (Equal: %d, → Right: %d, ← Left: %d, Delete Right: %d, Delete Left: %d, Delete Both: %d, Conflict/Skip: %d)",
            total,
            equal_cnt,
            copy_r_cnt,
            copy_l_cnt,
            del_r_cnt,
            del_l_cnt,
            del_b_cnt,
            conflict_cnt,
        )
        if self.comp_worker and self.comp_worker.permission_errors:
            status_text += " " + safe_tr("[Warning: %d paths permission denied]", len(self.comp_worker.permission_errors))
        if self.comp_worker and self.comp_worker.scan_errors:
            status_text += " " + safe_tr("[Comparison incomplete: %d paths could not be read]", len(self.comp_worker.scan_errors))

        # Selected items live statistics
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if selected_rows:
            sel_l_bytes = 0
            sel_r_bytes = 0
            for r in selected_rows:
                item_0 = self.table.item(r, 0)
                if item_0:
                    rel_p = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    diff_match = self._find_diff(rel_p)
                    if diff_match:
                        if diff_match.left_size > 0:
                            sel_l_bytes += diff_match.left_size
                        if diff_match.right_size > 0:
                            sel_r_bytes += diff_match.right_size
            status_text += "  " + safe_tr(
                "[Selected: %d / %d items, Left: %s, Right: %s]",
                len(selected_rows),
                total,
                _format_file_size(sel_l_bytes),
                _format_file_size(sel_r_bytes),
            )

        self.status_lbl.setText(status_text)

        actionable = [
            d for d in diffs
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)
        ]
        comparison_is_current = self._compared_signature == self._current_compare_signature()
        is_worker_running = (
            (self.comp_worker is not None and self.comp_worker.isRunning())
            or (self.exec_worker is not None and self.exec_worker.isRunning())
        )
        if not is_worker_running:
            self.sync_btn.setEnabled(
                self._comparison_complete and comparison_is_current and len(actionable) > 0
            )

    def _on_table_selection_changed(self) -> None:
        """Update status bar when table row selection changes."""
        self._update_status_bar()

    def _detail_for_item(self, item: SyncDiffItem) -> str:
        """Return human-readable description for table status column."""
        if item.operation == OP_COPY_RIGHT:
            return tr("Copy to Right")
        elif item.operation == OP_COPY_LEFT:
            return tr("Copy to Left")
        elif item.operation == OP_DELETE_RIGHT:
            return tr("Delete from Right")
        elif item.operation == OP_DELETE_LEFT:
            return tr("Delete from Left")
        elif item.operation == OP_DELETE_BOTH:
            return tr("Delete on Both")
        elif item.operation == OP_CONFLICT:
            return safe_tr("Conflict (%s)", item.description)
        elif item.operation == OP_DO_NOTHING:
            return safe_tr("Skip (%s)", item.description)
        elif item.operation == OP_EQUAL:
            return tr("Equal")
        return item.description

    def _apply_display_filter(self, _state: int = 0) -> None:
        """Rebuild table rows matching the display filter checkboxes, preserving selection and scroll position."""
        # Preserve selection and scroll position
        selected_paths: set[str] = set()
        for idx in self.table.selectedIndexes():
            if idx.column() == 0:
                item_0 = self.table.item(idx.row(), 0)
                if item_0:
                    val = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    selected_paths.add(val)
        v_scroll = self.table.verticalScrollBar().value()

        show_ops: set[str] = set()
        if self.show_copy_right_cb.isChecked():
            show_ops.add(OP_COPY_RIGHT)
        if self.show_copy_left_cb.isChecked():
            show_ops.add(OP_COPY_LEFT)
        if self.show_delete_cb.isChecked():
            show_ops.update({OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH})
        if self.show_equal_cb.isChecked():
            show_ops.add(OP_EQUAL)
        if self.show_conflict_cb.isChecked():
            show_ops.update({OP_CONFLICT, OP_DO_NOTHING})

        visible: list[SyncDiffItem] = []
        for d in self.diffs:
            if d.operation not in show_ops:
                continue
            is_dup = (d.left_size >= 0 or d.left_is_dir) and (d.right_size >= 0 or d.right_is_dir)
            if is_dup and not self.show_duplicates_cb.isChecked():
                continue
            if not is_dup and not self.show_singles_cb.isChecked():
                continue
            visible.append(d)

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(visible))

        bold_font = QFont()
        bold_font.setBold(True)

        for idx, diff in enumerate(visible):
            row_color = self._color_for_op(diff.operation)

            # 0: Relative Path
            p_item = SyncTableWidgetItem(diff.rel_path)
            p_item.setData(Qt.ItemDataRole.UserRole, diff.rel_path)
            self.table.setItem(idx, 0, p_item)

            # 1: Left Size
            ls_item = SyncTableWidgetItem(_format_file_size(diff.left_size))
            ls_item.setData(Qt.ItemDataRole.UserRole, diff.left_size)
            ls_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(idx, 1, ls_item)

            # 2: Left Date
            ld_item = SyncTableWidgetItem(_format_mtime(diff.left_mtime))
            ld_item.setData(Qt.ItemDataRole.UserRole, diff.left_mtime)
            self.table.setItem(idx, 2, ld_item)

            # 3: Direction
            dir_item = SyncTableWidgetItem(diff.operation)
            dir_item.setData(Qt.ItemDataRole.UserRole, diff.operation)
            dir_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            dir_item.setFont(bold_font)
            dir_item.setToolTip(tr("Double-click to change sync action"))
            self.table.setItem(idx, 3, dir_item)

            # 4: Right Date
            rd_item = SyncTableWidgetItem(_format_mtime(diff.right_mtime))
            rd_item.setData(Qt.ItemDataRole.UserRole, diff.right_mtime)
            self.table.setItem(idx, 4, rd_item)

            # 5: Right Size
            rs_item = SyncTableWidgetItem(_format_file_size(diff.right_size))
            rs_item.setData(Qt.ItemDataRole.UserRole, diff.right_size)
            rs_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(idx, 5, rs_item)

            # 6: Status
            st_item = SyncTableWidgetItem(self._detail_for_item(diff))
            st_item.setData(Qt.ItemDataRole.UserRole, self._detail_for_item(diff))
            self.table.setItem(idx, 6, st_item)

            for col_item in (p_item, ls_item, ld_item, dir_item, rd_item, rs_item, st_item):
                col_item.setForeground(row_color)

        self.table.setSortingEnabled(True)

        # Restore selection and scroll position
        if selected_paths and self.table.model():
            selection = QItemSelection()
            for r in range(self.table.rowCount()):
                item_0 = self.table.item(r, 0)
                if item_0:
                    val = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    if val in selected_paths:
                        selection.select(
                            self.table.model().index(r, 0),
                            self.table.model().index(r, self.table.columnCount() - 1),
                        )
            self.table.selectionModel().select(
                selection,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        self.table.verticalScrollBar().setValue(v_scroll)

    def _on_asymmetric_changed(self, _state: int) -> None:
        """Update items in self.diffs when asymmetric checkbox is toggled (no disk I/O)."""
        asymmetric = self.asymmetric_cb.isChecked()
        ignore_date = self.ignore_date_cb.isChecked()
        updated = []
        for d in self.diffs:
            base_op = d.original_operation or d.operation
            # Right-only item: left_size < 0 and not a left-side directory
            if d.left_size < 0 and not getattr(d, "left_is_dir", False):
                if d.operation == OP_EQUAL or base_op in (OP_EQUAL, OP_CONFLICT):
                    updated.append(d)
                    continue
                new_op = OP_DELETE_RIGHT if asymmetric else OP_COPY_LEFT
                new_desc = tr("Left missing")
                current_is_default = not d.user_overridden
                updated.append(d._replace(
                    operation=new_op if current_is_default else d.operation,
                    description=new_desc if current_is_default else d.description,
                    original_operation=new_op,
                ))
            elif (
                d.left_size >= 0
                and d.right_size >= 0
                and not getattr(d, "left_is_dir", False)
                and not getattr(d, "right_is_dir", False)
                and d.operation != OP_EQUAL
                and base_op not in (OP_EQUAL, OP_CONFLICT)
                and not ignore_date
                and (d.right_mtime - d.left_mtime) >= _MTIME_TOLERANCE_SECS
            ):
                new_op = OP_DO_NOTHING if asymmetric else OP_COPY_LEFT
                new_desc = (
                    tr("Right is newer (skipped in asymmetric)") if asymmetric
                    else tr("Right is newer")
                )
                current_is_default = not d.user_overridden
                updated.append(d._replace(
                    operation=new_op if current_is_default else d.operation,
                    description=new_desc if current_is_default else d.description,
                    original_operation=new_op,
                ))
            else:
                updated.append(d)
        self._set_diffs(updated)
        if self._compared_signature is not None:
            signature = list(self._compared_signature)
            signature[5] = asymmetric
            self._compared_signature = tuple(signature)
        self._apply_display_filter()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # User Actions: Double Click, Space, Context Menu
    # ------------------------------------------------------------------

    def _on_cell_double_clicked(self, row: int, col: int) -> None:
        """
        Handle cell double click:
        - Direction column (col 3): Cycle operation direction.
        - Other columns: Open DiffViewerDialog or UniversalViewerDialog.
        """
        if row < 0 or row >= self.table.rowCount():
            return

        rel_item = self.table.item(row, 0)
        if not rel_item:
            return
        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()

        diff_item = self._find_diff(rel_path)
        if not diff_item:
            return

        if col == 3:
            # Cycle direction
            self._cycle_operation(diff_item, row)
        else:
            # View / Diff
            self._open_diff_or_view(diff_item)

    def _allowed_ops_for_item(self, item: SyncDiffItem) -> list[str]:
        """Return allowed sync operations for *item* given which side(s) exist."""
        has_left = (item.left_size >= 0 or getattr(item, "left_is_dir", False))
        has_right = (item.right_size >= 0 or getattr(item, "right_is_dir", False))

        if has_left and not has_right:
            return [OP_COPY_RIGHT, OP_DO_NOTHING, OP_DELETE_LEFT]
        if has_right and not has_left:
            if self.asymmetric_cb.isChecked():
                return [OP_DELETE_RIGHT, OP_DO_NOTHING]
            return [OP_COPY_LEFT, OP_DO_NOTHING, OP_DELETE_RIGHT]
        return [
            OP_COPY_RIGHT, OP_COPY_LEFT, OP_DO_NOTHING,
            OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH,
        ]

    def _cycle_operation(self, item: SyncDiffItem, row: int) -> None:
        """Cycle operation among allowed choices based on left/right side existence."""
        if item.operation == OP_EQUAL:
            return

        allowed_cycle = self._allowed_ops_for_item(item)

        try:
            cur_idx = allowed_cycle.index(item.operation)
            next_op = allowed_cycle[(cur_idx + 1) % len(allowed_cycle)]
        except ValueError:
            next_op = allowed_cycle[0]

        # Update model
        new_item = item._replace(operation=next_op, user_overridden=True)
        self._replace_diff(item.rel_path, new_item)

        # Pause sorting while mutating row cells so sort keys never shift rows mid-update.
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        try:
            dir_item = self.table.item(row, 3)
            if dir_item:
                dir_item.setText(next_op)
                dir_item.setData(Qt.ItemDataRole.UserRole, next_op)
                bold_font = dir_item.font()
                bold_font.setBold(True)
                dir_item.setFont(bold_font)

            st_item = self.table.item(row, 6)
            if st_item:
                detail_text = self._detail_for_item(new_item)
                st_item.setText(detail_text)
                st_item.setData(Qt.ItemDataRole.UserRole, detail_text)

            row_color = self._color_for_op(next_op)
            for col_idx in range(self.table.columnCount()):
                item_col = self.table.item(row, col_idx)
                if item_col:
                    item_col.setForeground(row_color)
        finally:
            self.table.setSortingEnabled(was_sorting)

        self._update_status_bar()

    def _open_diff_or_view(self, item: SyncDiffItem) -> None:
        """Launch DiffViewerDialog/UniversalViewerDialog for files, or reveal directory in file manager."""
        if item.is_directory or getattr(item, "left_is_dir", False) or getattr(item, "right_is_dir", False):
            if os.path.lexists(item.left_path):
                _reveal_in_finder(item.left_path)
            elif os.path.lexists(item.right_path):
                _reveal_in_finder(item.right_path)
            return

        l_exists = os.path.lexists(item.left_path) and not item.is_directory
        r_exists = os.path.lexists(item.right_path) and not item.is_directory

        if l_exists and r_exists:
            dlg = DiffViewerDialog(item.left_path, item.right_path, self)
            dlg.exec()
        elif l_exists:
            viewer = UniversalViewerDialog(item.left_path, self)
            viewer.show()
        elif r_exists:
            viewer = UniversalViewerDialog(item.right_path, self)
            viewer.show()

    def _get_active_diff(self) -> SyncDiffItem | None:
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return None
        r = selected_rows[0]
        item = self.table.item(r, 0)
        if not item:
            return None
        rel_path = item.data(Qt.ItemDataRole.UserRole) or item.text()
        return self._find_diff(rel_path)

    def _view_left_file(self) -> None:
        diff = self._get_active_diff()
        if diff and os.path.lexists(diff.left_path) and not getattr(diff, "left_is_dir", diff.is_directory):
            UniversalViewerDialog(diff.left_path, self).show()

    def _view_right_file(self) -> None:
        diff = self._get_active_diff()
        if diff and os.path.lexists(diff.right_path) and not getattr(diff, "right_is_dir", diff.is_directory):
            UniversalViewerDialog(diff.right_path, self).show()

    def _compare_active_diff(self) -> None:
        diff = self._get_active_diff()
        if diff:
            self._open_diff_or_view(diff)

    def _copy_selection_to_clipboard(self) -> None:
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return
        lines = []
        for r in selected_rows:
            item = self.table.item(r, 0)
            if not item:
                continue
            rel_path = item.data(Qt.ItemDataRole.UserRole) or item.text()
            diff = self._find_diff(rel_path)
            if diff:
                lines.append(
                    f"{diff.rel_path}\t{diff.operation}\t{_format_file_size(diff.left_size)}\t{_format_mtime(diff.left_mtime)}\t{_format_file_size(diff.right_size)}\t{_format_mtime(diff.right_mtime)}\t{diff.description}"
                )
        if lines:
            QApplication.clipboard().setText("\n".join(lines))

    def _copy_all_to_clipboard(self) -> None:
        """Copy all visible comparison table items to clipboard as TSV."""
        lines = []
        headers = [self.table.horizontalHeaderItem(col).text() for col in range(self.table.columnCount())]
        lines.append("\t".join(headers))
        for row in range(self.table.rowCount()):
            row_vals = []
            for col in range(self.table.columnCount()):
                item = self.table.item(row, col)
                row_vals.append(item.text() if item else "")
            lines.append("\t".join(row_vals))
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)
        self.status_lbl.setText(safe_tr("All %d comparison items copied to clipboard.", self.table.rowCount()))

    def _export_to_csv(self) -> None:
        """Export comparison results to a CSV file."""
        if self.table.rowCount() == 0:
            notify_in_window(self, tr("The comparison list is currently empty."))
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Export Comparison to CSV"),
            "",
            tr("CSV Files (*.csv);;All Files (*)"),
        )
        if not file_path:
            return

        try:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                headers = [self.table.horizontalHeaderItem(col).text() for col in range(self.table.columnCount())]
                writer.writerow(headers)
                for row in range(self.table.rowCount()):
                    row_vals = []
                    for col in range(self.table.columnCount()):
                        item = self.table.item(row, col)
                        row_vals.append(item.text() if item else "")
                    writer.writerow(row_vals)
            notify_in_window(self, safe_tr("Exported %d items successfully to:\n%s", self.table.rowCount(), file_path))
        except Exception as e:
            QMessageBox.critical(self, tr("Export Failed"), str(e))

    def _select_all(self) -> None:
        """Select all rows in the comparison table."""
        self.table.selectAll()

    def _invert_selection(self) -> None:
        """Invert selection across table rows."""
        sel_model = self.table.selectionModel()
        new_sel = QItemSelection()
        for r in range(self.table.rowCount()):
            if not sel_model.isRowSelected(r, self.table.rootIndex()):
                new_sel.select(
                    self.table.model().index(r, 0),
                    self.table.model().index(r, self.table.columnCount() - 1),
                )
        sel_model.select(new_sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _reverse_directions(self, selected_rows: list[int]) -> None:
        reverse_map = {
            OP_COPY_RIGHT: OP_COPY_LEFT,
            OP_COPY_LEFT: OP_COPY_RIGHT,
            OP_DELETE_RIGHT: OP_DELETE_LEFT,
            OP_DELETE_LEFT: OP_DELETE_RIGHT,
        }
        for r in selected_rows:
            ri = self.table.item(r, 0)
            if ri:
                rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                item = self._find_diff(rp)
                if item and item.operation in reverse_map:
                    new_op = reverse_map[item.operation]
                    new_item = item._replace(operation=new_op, user_overridden=True)
                    self._replace_diff(rp, new_item)
        self._apply_display_filter()
        self._update_status_bar()

    def _restore_default_directions(self, selected_rows: list[int]) -> None:
        for r in selected_rows:
            ri = self.table.item(r, 0)
            if ri:
                rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                item = self._find_diff(rp)
                if item and getattr(item, "original_operation", ""):
                    new_item = item._replace(
                        operation=item.original_operation,
                        user_overridden=False,
                    )
                    self._replace_diff(rp, new_item)
        self._apply_display_filter()
        self._update_status_bar()

    def keyPressEvent(self, event) -> None:
        """Handle keyboard navigation: Space (cycle), Enter (diff), F3 (view), F2 (diff), Ctrl+C (clipboard), F5/Ctrl+R (compare), Del (delete), Esc (stop/close)."""
        if event.key() == Qt.Key.Key_Space:
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            targets: list[tuple[int, str]] = []
            for row in selected_rows:
                rel_item = self.table.item(row, 0)
                if rel_item:
                    targets.append((row, rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()))
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            try:
                for row, rel_path in targets:
                    item = self._find_diff(rel_path)
                    if item:
                        self._cycle_operation(item, row)
            finally:
                self.table.setSortingEnabled(was_sorting)
            return
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            if selected_rows:
                rel_item = self.table.item(selected_rows[0], 0)
                if rel_item:
                    rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                    item = self._find_diff(rel_path)
                    if item:
                        self._open_diff_or_view(item)
            return
        elif event.key() == Qt.Key.Key_F3:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._view_right_file()
            else:
                self._view_left_file()
            return
        elif event.key() == Qt.Key.Key_F2 or (
            event.key() == Qt.Key.Key_D
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            self._compare_active_diff()
            return
        elif event.matches(QKeySequence.StandardKey.Copy) or (
            event.key() == Qt.Key.Key_C
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            self._copy_selection_to_clipboard()
            return
        elif event.key() == Qt.Key.Key_F5 or (
            event.key() == Qt.Key.Key_R
            and event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        ):
            if self.compare_btn.isEnabled():
                self._on_compare()
            return
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
            if selected_rows:
                asymmetric = self.asymmetric_cb.isChecked()
                for row in selected_rows:
                    rel_item = self.table.item(row, 0)
                    if rel_item:
                        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
                        item = self._find_diff(rel_path)
                        if item and item.operation != OP_EQUAL:
                            if asymmetric:
                                target_op = OP_DELETE_RIGHT
                            else:
                                if item.left_size >= 0 and item.right_size >= 0:
                                    target_op = OP_DELETE_BOTH
                                elif item.left_size >= 0:
                                    target_op = OP_DELETE_LEFT
                                else:
                                    target_op = OP_DELETE_RIGHT
                            new_item = item._replace(operation=target_op, user_overridden=True)
                            self._replace_diff(rel_path, new_item)
                self._apply_display_filter()
                self._update_status_bar()
            return
        elif event.key() == Qt.Key.Key_Asterisk:
            self._invert_selection()
            return
        elif event.key() == Qt.Key.Key_Escape:
            is_worker_running = (
                (self.comp_worker is not None and self.comp_worker.isRunning())
                or (self.exec_worker is not None and self.exec_worker.isRunning())
            )
            if is_worker_running:
                self._on_stop()
            else:
                self.reject()
            return

        super().keyPressEvent(event)

    def _show_context_menu(self, pos) -> None:
        """Show contextual menu on table items."""
        selected_rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not selected_rows:
            return

        first_row = selected_rows[0]
        rel_item = self.table.item(first_row, 0)
        if not rel_item:
            return
        rel_path = rel_item.data(Qt.ItemDataRole.UserRole) or rel_item.text()
        first_diff = self._find_diff(rel_path)

        menu = QMenu(self)

        # Diff / View actions
        diff_action = menu.addAction(tr("Compare by Content (Diff Viewer)") + " (F2)")
        left_is_dir = bool(first_diff and getattr(first_diff, "left_is_dir", first_diff.is_directory))
        right_is_dir = bool(first_diff and getattr(first_diff, "right_is_dir", first_diff.is_directory))
        l_exists = bool(first_diff and os.path.lexists(first_diff.left_path) and not left_is_dir)
        r_exists = bool(first_diff and os.path.lexists(first_diff.right_path) and not right_is_dir)
        diff_action.setEnabled(bool(l_exists and r_exists))
        diff_action.triggered.connect(lambda: self._open_diff_or_view(first_diff))

        view_left = menu.addAction(tr("View Left File") + " (F3)")
        view_left.setEnabled(bool(l_exists))
        view_left.triggered.connect(lambda: UniversalViewerDialog(first_diff.left_path, self).show())

        view_right = menu.addAction(tr("View Right File") + " (Shift+F3)")
        view_right.setEnabled(bool(r_exists))
        view_right.triggered.connect(lambda: UniversalViewerDialog(first_diff.right_path, self).show())

        menu.addSeparator()

        # Bulk direction setting actions
        act_cr = menu.addAction(tr("Copy Left -> Right (->)"))
        act_cl = menu.addAction(tr("Copy Right -> Left (<-)"))
        act_dr = menu.addAction(tr("Delete on Right (X-)"))
        act_dl = menu.addAction(tr("Delete on Left (-X)"))
        act_db = menu.addAction(tr("Delete on Both (X-X)"))
        act_reverse = menu.addAction(tr("Reverse Directions"))
        act_default = menu.addAction(tr("Default Directions"))
        act_dn = menu.addAction(tr("Skip / Do Nothing (--)"))

        def apply_op(op_code: str):
            for r in selected_rows:
                ri = self.table.item(r, 0)
                if ri:
                    rp = ri.data(Qt.ItemDataRole.UserRole) or ri.text()
                    item = self._find_diff(rp)
                    if item and item.operation != OP_EQUAL and (op_code in self._allowed_ops_for_item(item) or op_code == OP_DELETE_BOTH):
                        new_item = item._replace(operation=op_code, user_overridden=True)
                        self._replace_diff(rp, new_item)
            self._apply_display_filter()
            self._update_status_bar()

        act_cr.triggered.connect(lambda: apply_op(OP_COPY_RIGHT))
        act_cl.triggered.connect(lambda: apply_op(OP_COPY_LEFT))
        act_dr.triggered.connect(lambda: apply_op(OP_DELETE_RIGHT))
        act_dl.triggered.connect(lambda: apply_op(OP_DELETE_LEFT))
        act_db.triggered.connect(lambda: apply_op(OP_DELETE_BOTH))
        act_reverse.triggered.connect(lambda: self._reverse_directions(selected_rows))
        act_default.triggered.connect(lambda: self._restore_default_directions(selected_rows))
        act_dn.triggered.connect(lambda: apply_op(OP_DO_NOTHING))

        menu.addSeparator()
        rev_left_label = tr("Reveal Left in Finder") if sys.platform == "darwin" else tr("Show Left in File Manager")
        act_rev_l = menu.addAction(rev_left_label)
        act_rev_l.setEnabled(bool(l_exists))
        act_rev_l.triggered.connect(lambda: _reveal_in_finder(first_diff.left_path))

        rev_right_label = tr("Reveal Right in Finder") if sys.platform == "darwin" else tr("Show Right in File Manager")
        act_rev_r = menu.addAction(rev_right_label)
        act_rev_r.setEnabled(bool(r_exists))
        act_rev_r.triggered.connect(lambda: _reveal_in_finder(first_diff.right_path))

        menu.addSeparator()

        # Selection helpers submenu
        ctrl_a = " (⌘A)" if sys.platform == "darwin" else " (Ctrl+A)"
        ctrl_c = " (⌘C)" if sys.platform == "darwin" else " (Ctrl+C)"
        sel_menu = menu.addMenu(tr("Selection"))
        sel_menu.addAction(tr("Select All") + ctrl_a).triggered.connect(self._select_all)
        sel_menu.addAction(tr("Invert Selection") + " (*)").triggered.connect(self._invert_selection)

        # Export & Copy submenu
        export_menu = menu.addMenu(tr("Export / Copy"))
        export_menu.addAction(tr("Copy Selected to Clipboard") + ctrl_c).triggered.connect(self._copy_selection_to_clipboard)
        export_menu.addAction(tr("Copy All to Clipboard")).triggered.connect(self._copy_all_to_clipboard)
        export_menu.addAction(tr("Export to CSV...")).triggered.connect(self._export_to_csv)

        act_copy = menu.addAction(tr("Copy to Clipboard") + ctrl_c)
        act_copy.triggered.connect(self._copy_selection_to_clipboard)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------
    # Synchronization Execution
    # ------------------------------------------------------------------

    def _on_sync(self) -> None:
        if not self._comparison_complete or (self.comp_worker and self.comp_worker.scan_errors):
            QMessageBox.warning(
                self,
                tr("Comparison Incomplete"),
                tr("Run a complete comparison before synchronizing."),
            )
            return
        if self._compared_signature != self._current_compare_signature():
            QMessageBox.warning(
                self,
                tr("Comparison Needs Refresh"),
                tr("The paths or comparison settings changed. Compare again before synchronizing."),
            )
            return

        actionable = [
            d for d in self.diffs
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT, OP_DELETE_RIGHT, OP_DELETE_LEFT, OP_DELETE_BOTH)
        ]

        if not actionable:
            notify_in_window(self, tr("No files are marked for copying or deletion."))
            return

        skipped_count = sum(1 for d in self.diffs if d.operation in (OP_CONFLICT, OP_DO_NOTHING))
        perform_dlg = SyncPerformDialog(
            actionable, self.left_dir, self.right_dir, self, skipped_count=skipped_count
        )
        try:
            if perform_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            enabled_ops = perform_dlg.enabled_operations()
        finally:
            _safe_delete_later(perform_dlg)
        to_execute = [d for d in actionable if d.operation in enabled_ops]
        if not to_execute:
            notify_in_window(self, tr("No operational directions were selected."))
            return

        # Check for heterogeneous collisions
        has_het_conflict = any(
            (getattr(d, "left_is_dir", False) != getattr(d, "right_is_dir", False))
            for d in to_execute
            if d.operation in (OP_COPY_RIGHT, OP_COPY_LEFT) and os.path.lexists(d.left_path) and os.path.lexists(d.right_path)
        )
        if has_het_conflict:
            res = QMessageBox.warning(
                self,
                tr("Dir/File Conflict Warning"),
                tr("One or more operations replace a directory with a file or a file with a directory.\nExisting target items will be replaced. Do you want to continue?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return

        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.settings_group.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)

        self.exec_worker = SyncExecuteWorker(
            to_execute,
            left_dir=self.left_dir,
            right_dir=self.right_dir,
            confirm_overwrites=perform_dlg.confirm_overwrites(),
            allow_type_replacement=has_het_conflict,
        )
        self.exec_worker.progress.connect(self._on_sync_progress)
        self.exec_worker.progress_bytes.connect(self._on_sync_byte_progress)
        self.exec_worker.finished_sync.connect(self._on_sync_finished)
        self.exec_worker.request_overwrite_confirm.connect(self._handle_overwrite_confirm)
        self.exec_worker.finished.connect(self._on_worker_thread_finished)
        self.exec_worker.start()

    def _handle_overwrite_confirm(
        self,
        src: str,
        dst: str,
        src_size: int,
        src_mtime: float,
        dst_size: int,
        dst_mtime: float,
        event,
        resp_container,
    ) -> None:
        dlg = OverwriteConfirmDialog(src, dst, src_size, src_mtime, dst_size, dst_mtime, self)
        try:
            dlg.exec()
            resp_container[0] = dlg.decision
        finally:
            _safe_delete_later(dlg)
            event.set()

    def _on_sync_progress(self, filename: str, idx: int, total: int) -> None:
        self.status_lbl.setText(safe_tr("Synchronizing: %s", filename))
        if total > 0:
            self.progress_bar.setValue(int(((idx + 1) / total) * 100))

    def _on_compare_byte_progress(self, filename: str, completed: int, total: int) -> None:
        self.status_lbl.setText(safe_tr(
            "Comparing: %s (%s / %s)",
            os.path.basename(filename),
            _format_file_size(completed),
            _format_file_size(total),
        ))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if total <= 0 else min(100, int(completed * 100 / total)))

    def _on_sync_byte_progress(self, filename: str, completed: int, total: int) -> None:
        self.status_lbl.setText(safe_tr(
            "Synchronizing: %s (%s / %s)",
            os.path.basename(filename),
            _format_file_size(completed),
            _format_file_size(total),
        ))
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if total <= 0 else min(100, int(completed * 100 / total)))

    def _on_sync_finished(self, success: bool, message: str, error_count: int) -> None:
        if success:
            self.has_synced = True
            if error_count == 0:
                notify_in_window(self, message)
            self._needs_recompare_after_sync = True
        else:
            if error_count > 0 and self.exec_worker and self.exec_worker.errors:
                errors_dlg = SyncErrorsDialog(self.exec_worker.errors, message, self)
                try:
                    errors_dlg.exec()
                finally:
                    _safe_delete_later(errors_dlg)
            else:
                QMessageBox.warning(self, tr("Synchronization Results"), message)
            self.status_lbl.setText(tr("Ready."))
            if self.exec_worker and getattr(self.exec_worker, "success_count", 0) > 0:
                self.has_synced = True
                self._needs_recompare_after_sync = True
            if self.exec_worker and self.exec_worker.stale_detected:
                self._needs_recompare_after_sync = True

        if not self.exec_worker or not self.exec_worker.isRunning():
            self._finalize_worker_state()

    def _workers_running(self) -> bool:
        return bool(
            (self.comp_worker is not None and self.comp_worker.isRunning())
            or (self.exec_worker is not None and self.exec_worker.isRunning())
        )

    def _on_worker_thread_finished(self) -> None:
        # Keep deferred UI cleanup owned by this dialog. A static singleShot
        # can outlive a WA_DeleteOnClose dialog when multiple worker signals
        # queue duplicate callbacks.
        self._worker_finalize_timer.start(0)

    def _finalize_worker_state(self) -> None:
        if self._workers_running():
            return
        self._stopping = False
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.settings_group.setEnabled(True)
        self.progress_bar.setVisible(False)

        if self._pending_close_result is not None:
            result = self._pending_close_result
            self._pending_close_result = None
            self._save_settings()
            self._disconnect_theme()
            super().done(result)
            return

        self._update_status_bar()
        if self._needs_recompare_after_sync:
            self._needs_recompare_after_sync = False
            self._on_compare()

    def _on_stop(self) -> None:
        if self.comp_worker and self.comp_worker.isRunning():
            self.comp_worker.cancel()
        if self.exec_worker and self.exec_worker.isRunning():
            self.exec_worker.cancel()
        if self._workers_running():
            self._stopping = True
            self.compare_btn.setEnabled(False)
            self.sync_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.settings_group.setEnabled(False)
            self.status_lbl.setText(tr("Stopping operation…"))
            return
        self._finalize_worker_state()
        self.status_lbl.setText(tr("Operation stopped."))

    def _disconnect_theme(self) -> None:
        if self._theme_connected:
            try:
                ThemeManager.instance().theme_changed.disconnect(self._on_theme_changed)
            except (RuntimeError, TypeError):
                pass
            self._theme_connected = False

    def done(self, result: int) -> None:
        self._disconnect_theme()
        super().done(result)

    def closeEvent(self, event) -> None:
        if self._workers_running():
            self._pending_close_result = int(
                QDialog.DialogCode.Accepted if self.has_synced else QDialog.DialogCode.Rejected
            )
            event.ignore()
            self._on_stop()
            return
        self._save_settings()
        self._disconnect_theme()
        self.setResult(int(QDialog.DialogCode.Accepted if self.has_synced else QDialog.DialogCode.Rejected))
        super().closeEvent(event)

    def reject(self) -> None:
        if self._workers_running():
            self._pending_close_result = int(QDialog.DialogCode.Rejected)
            self._on_stop()
            return
        self._save_settings()
        self._disconnect_theme()
        super().reject()

    def accept(self) -> None:
        if self._workers_running():
            self._pending_close_result = int(QDialog.DialogCode.Accepted)
            self._on_stop()
            return
        self._save_settings()
        self._disconnect_theme()
        super().accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Synchronize Directories"))
        self.left_label.setText(tr("Left:"))
        self.right_label.setText(tr("Right:"))
        self.left_browse_btn.setToolTip(tr("Select the source directory on the left"))
        self.right_browse_btn.setToolTip(tr("Select the target directory on the right"))
        self.swap_btn.setToolTip(tr("Swap Left and Right directories and re-compare"))
        self.settings_group.setTitle(tr("Synchronize Settings"))
        self.recursive_cb.setText(tr("Compare subdirectories"))
        self.recursive_cb.setToolTip(tr("Recursively dive into all subdirectories to compare files across every nested level"))
        self.content_cb.setText(tr("Compare by content"))
        self.content_cb.setToolTip(tr("Perform byte-by-byte content comparison; slower, but catches differing files even if dates match"))
        self.ignore_date_cb.setText(tr("Ignore date"))
        self.ignore_date_cb.setToolTip(tr("Compare by file size only and ignore timestamps; ideal for FAT drives or files copied across timezones"))
        self.asymmetric_cb.setText(tr("Asymmetric (Left -> Right Mirror)"))
        self.asymmetric_cb.setToolTip(tr("Strict mirror from Left to Right: right-only files will be deleted, and newer right files will not overwrite left"))
        if self.selected_items:
            self.only_selected_cb.setText(safe_tr("Only selected (%d)", len(self.selected_items)))
            self.only_selected_cb.setToolTip(tr("Limit comparison only to the files and folders selected in the main panel"))
        else:
            self.only_selected_cb.setText(tr("Only selected"))
            self.only_selected_cb.setToolTip(
                tr("Limit comparison only to the files and folders selected in the main panel (disabled because no files were selected in the panel)")
            )
        self.filter_label.setText(tr("Filter:"))
        self.filter_edit.setToolTip(
            tr("Wildcard filter: patterns before '|' are included, and patterns after '|' are excluded from comparison. For example, '*.*|*.tmp;*.bak' compares all files while completely skipping any *.tmp and *.bak files.")
        )
        self.show_label.setText(tr("Show:"))
        self.show_copy_right_cb.setText(tr("→ Copy Right"))
        self.show_copy_right_cb.setToolTip(tr("Show files that need to be copied or updated from Left to Right"))
        self.show_copy_left_cb.setText(tr("← Copy Left"))
        self.show_copy_left_cb.setToolTip(tr("Show files that need to be copied or updated from Right to Left"))
        self.show_delete_cb.setText(tr("✕ Delete"))
        self.show_delete_cb.setToolTip(tr("Show files marked for deletion on either or both sides"))
        self.show_equal_cb.setText(tr("= Equal"))
        self.show_equal_cb.setToolTip(tr("Show files that are completely identical on both sides"))
        self.show_conflict_cb.setText(tr("≠ Conflict / Skip"))
        self.show_conflict_cb.setToolTip(tr("Show items with conflicts (like file vs directory) or manually skipped entries"))
        self.show_duplicates_cb.setText(tr("Duplicates"))
        self.show_duplicates_cb.setToolTip(tr("Show files that exist on both sides, whether identical or different"))
        self.show_singles_cb.setText(tr("Singles"))
        self.show_singles_cb.setToolTip(tr("Show orphan files that exist on one side only"))
        self.table.setHorizontalHeaderLabels([
            tr("Relative Path"),
            tr("Left Size"),
            tr("Left Date"),
            tr("Direction"),
            tr("Right Date"),
            tr("Right Size"),
            tr("Status"),
        ])
        dir_header = self.table.horizontalHeaderItem(3)
        if dir_header:
            dir_header.setToolTip(tr("Double-click to change sync action"))
        self._ensure_direction_column_width()
        self.compare_btn.setText(tr("Compare"))
        from .rich_tooltip import update_rich_tooltip
        update_rich_tooltip(self.compare_btn, "dlg_sync_compare")
        self.sync_btn.setText(tr("Synchronize"))
        update_rich_tooltip(self.sync_btn, "dlg_sync_sync")
        self.stop_btn.setText(tr("Stop"))
        self.stop_btn.setToolTip(tr("Immediately cancel the ongoing directory comparison or file synchronization"))
        close_btn = self.btn_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setText(tr("Close"))
            close_btn.setToolTip(tr("Close the directory synchronization dialog"))

        # Retranslate direction tooltip and status column in existing table rows
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                dir_item = self.table.item(row, 3)
                if dir_item:
                    dir_item.setToolTip(tr("Double-click to change sync action"))
                item_0 = self.table.item(row, 0)
                if item_0:
                    rel_p = item_0.data(Qt.ItemDataRole.UserRole) or item_0.text()
                    diff_match = self._find_diff(rel_p)
                    if diff_match:
                        st_item = self.table.item(row, 6)
                        if st_item:
                            detail_text = self._detail_for_item(diff_match)
                            st_item.setText(detail_text)
                            st_item.setData(Qt.ItemDataRole.UserRole, detail_text)
        finally:
            self.table.setSortingEnabled(was_sorting)

        self._update_status_bar()
