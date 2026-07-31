"""
Directory Synchronizer Dialog (cm_SyncDirs / fsyncdirsdlg.pas).
Compares left and right paths, highlights differences, and synchronizes them.
"""
from __future__ import annotations

import os
import shutil
import filecmp

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QTableWidget, QTableWidgetItem, QProgressBar, QGroupBox,
    QMessageBox, QHeaderView, QDialogButtonBox
)

from ..core.i18n import ntr, tr
from ..core.operation_log import LogCategory, LogStatus, log_operation


class SyncCompareWorker(QThread):
    """Background worker that compares two directories."""
    progress = Signal(str)
    finished_compare = Signal(list)  # list of differences (tuples)

    def __init__(self, left_dir: str, right_dir: str, recursive: bool, by_content: bool, ignore_date: bool) -> None:
        super().__init__()
        self.left_dir = left_dir
        self.right_dir = right_dir
        self.recursive = recursive
        self.by_content = by_content
        self.ignore_date = ignore_date
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        results = []
        self._compare_recursive(self.left_dir, self.right_dir, "", results)
        if self._cancelled:
            self.finished_compare.emit([])
        else:
            self.finished_compare.emit(results)

    def _compare_recursive(self, left_base: str, right_base: str, rel_path: str, results: list) -> None:
        if self._cancelled:
            return
            
        l_dir = os.path.join(left_base, rel_path)
        r_dir = os.path.join(right_base, rel_path)
        
        try:
            self.progress.emit(tr("Comparing: %s") % (rel_path or "/"))
        except (TypeError, ValueError):
            self.progress.emit(f"Comparing: {rel_path or '/'}")
        
        # Gather all items
        try:
            l_items = set(os.listdir(l_dir)) if os.path.exists(l_dir) else set()
        except OSError:
            l_items = set()
            
        try:
            r_items = set(os.listdir(r_dir)) if os.path.exists(r_dir) else set()
        except OSError:
            r_items = set()
            
        all_items = l_items.union(r_items)
        
        for item in sorted(all_items):
            if self._cancelled:
                return
                
            item_rel = os.path.join(rel_path, item)
            l_path = os.path.join(left_base, item_rel)
            r_path = os.path.join(right_base, item_rel)
            
            l_exists = os.path.exists(l_path)
            r_exists = os.path.exists(r_path)
            
            l_is_dir = os.path.isdir(l_path) if l_exists else False
            r_is_dir = os.path.isdir(r_path) if r_exists else False
            
            if l_exists and r_exists:
                if l_is_dir and r_is_dir:
                    if self.recursive:
                        self._compare_recursive(left_base, right_base, item_rel, results)
                elif not l_is_dir and not r_is_dir:
                    # Compare files
                    equal = False
                    if self.by_content:
                        try:
                            equal = filecmp.cmp(l_path, r_path, shallow=False)
                        except OSError:
                            pass
                    else:
                        try:
                            l_stat = os.stat(l_path)
                            r_stat = os.stat(r_path)
                            size_eq = l_stat.st_size == r_stat.st_size
                            date_eq = abs(l_stat.st_mtime - r_stat.st_mtime) < 2.0  # 2 seconds tolerance
                            equal = size_eq and (self.ignore_date or date_eq)
                        except OSError:
                            pass
                            
                    if equal:
                        results.append((item_rel, "=", tr("Equal"), l_path, r_path))
                    else:
                        # Decide direction based on mtime
                        try:
                            l_mtime = os.path.getmtime(l_path)
                            r_mtime = os.path.getmtime(r_path)
                            if l_mtime > r_mtime:
                                results.append((item_rel, "->", tr("Left is newer"), l_path, r_path))
                            else:
                                results.append((item_rel, "<-", tr("Right is newer"), l_path, r_path))
                        except OSError:
                            results.append((item_rel, "!=", tr("Conflict"), l_path, r_path))
                else:
                    results.append((item_rel, "!=", tr("Dir/File Conflict"), l_path, r_path))
            elif l_exists:
                if l_is_dir:
                    if self.recursive:
                        # Direct subfolder comparison
                        results.append((item_rel, "->", tr("New Directory"), l_path, ""))
                        self._compare_recursive(left_base, right_base, item_rel, results)
                    else:
                        results.append((item_rel, "->", tr("New Directory"), l_path, ""))
                else:
                    results.append((item_rel, "->", tr("Right missing"), l_path, ""))
            else:
                if r_is_dir:
                    if self.recursive:
                        results.append((item_rel, "<-", tr("New Directory"), "", r_path))
                        self._compare_recursive(left_base, right_base, item_rel, results)
                    else:
                        results.append((item_rel, "<-", tr("New Directory"), "", r_path))
                else:
                    results.append((item_rel, "<-", tr("Left missing"), "", r_path))


class SyncExecuteWorker(QThread):
    """Background worker that applies synchronizations."""
    progress = Signal(str, int, int)
    finished_sync = Signal(bool, str)

    def __init__(self, diffs: list, asymmetric: bool) -> None:
        super().__init__()
        self.diffs = diffs
        self.asymmetric = asymmetric
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        total = len(self.diffs)
        success_count = 0
        
        for idx, diff in enumerate(self.diffs):
            if self._cancelled:
                break
                
            rel, op, desc, l_path, r_path = diff
            self.progress.emit(rel, idx, total)
            
            try:
                if op == "->":
                    # Copy left to right
                    dest_dir = os.path.dirname(r_path)
                    os.makedirs(dest_dir, exist_ok=True)
                    if os.path.isdir(l_path):
                        shutil.copytree(l_path, r_path, dirs_exist_ok=True)
                    else:
                        shutil.copy2(l_path, r_path)
                    log_operation(
                        f"Copy file {l_path} -> {r_path}",
                        [LogCategory.COPY_MOVE_LINK],
                        LogStatus.SUCCESS,
                    )
                    success_count += 1
                elif op == "<-":
                    # Copy right to left
                    if not self.asymmetric:
                        dest_dir = os.path.dirname(l_path)
                        os.makedirs(dest_dir, exist_ok=True)
                        if os.path.isdir(r_path):
                            shutil.copytree(r_path, l_path, dirs_exist_ok=True)
                        else:
                            shutil.copy2(r_path, l_path)
                        log_operation(
                            f"Copy file {r_path} -> {l_path}",
                            [LogCategory.COPY_MOVE_LINK],
                            LogStatus.SUCCESS,
                        )
                        success_count += 1
                    else:
                        # Asymmetric sync deletes files in target (right) that don't exist in source (left)
                        if r_path and os.path.exists(r_path):
                            is_directory = os.path.isdir(r_path)
                            if is_directory:
                                shutil.rmtree(r_path)
                            else:
                                os.unlink(r_path)
                            action = "Remove directory" if is_directory else "Delete file"
                            categories = [LogCategory.DELETE]
                            if is_directory:
                                categories.append(LogCategory.DIRECTORY_OPERATIONS)
                            log_operation(
                                f"{action} {r_path}",
                                categories,
                                LogStatus.SUCCESS,
                            )
                            success_count += 1
                elif op == "!=":
                    # Conflict: skip or prompt. We just skip for bulk sync safety
                    pass
            except Exception as e:
                if op == "->":
                    action = f"Copy file {l_path} -> {r_path}"
                    categories = [LogCategory.COPY_MOVE_LINK]
                elif op == "<-" and not self.asymmetric:
                    action = f"Copy file {r_path} -> {l_path}"
                    categories = [LogCategory.COPY_MOVE_LINK]
                else:
                    is_directory = bool(r_path) and os.path.isdir(r_path)
                    action_name = "Remove directory" if is_directory else "Delete file"
                    action = f"{action_name} {r_path}"
                    categories = [LogCategory.DELETE]
                    if is_directory:
                        categories.append(LogCategory.DIRECTORY_OPERATIONS)
                log_operation(f"{action}: {e}", categories, LogStatus.ERROR)
                
        if self._cancelled:
            self.finished_sync.emit(False, tr("Cancelled."))
        else:
            noun = ntr("item", "items", success_count)
            self.finished_sync.emit(
                True, tr("Synchronized %d %s successfully.") % (success_count, noun)
            )


class SyncDirsDialog(QDialog):
    """
    Directory synchronization tool window.
    """
    def __init__(self, left_dir: str, right_dir: str, parent=None) -> None:
        super().__init__(parent)
        self.left_dir = left_dir
        self.right_dir = right_dir
        self.setWindowTitle(tr("Synchronize Directories"))
        self.resize(850, 500)
        self.diffs = []
        
        self.comp_worker: SyncCompareWorker | None = None
        self.exec_worker: SyncExecuteWorker | None = None
        
        layout = QVBoxLayout(self)
        
        # Directories display
        dir_layout = QHBoxLayout()
        self.label_left_dir = QLabel(tr("Left Directory: <b>%s</b>") % left_dir)
        self.label_right_dir = QLabel(tr("Right Directory: <b>%s</b>") % right_dir)
        dir_layout.addWidget(self.label_left_dir)
        dir_layout.addWidget(self.label_right_dir)
        layout.addLayout(dir_layout)
        
        # Filters & Settings
        self.settings_group = QGroupBox(tr("Synchronize Settings"), self)
        settings_layout = QHBoxLayout(self.settings_group)
        
        self.recursive_cb = QCheckBox(tr("Compare subdirectories"), self.settings_group)
        self.recursive_cb.setChecked(True)
        
        self.content_cb = QCheckBox(tr("Compare by content"), self.settings_group)
        self.ignore_date_cb = QCheckBox(tr("Ignore date"), self.settings_group)
        self.asymmetric_cb = QCheckBox(
            tr("Asymmetric (Delete target if missing in source)"), self.settings_group
        )
        
        settings_layout.addWidget(self.recursive_cb)
        settings_layout.addWidget(self.content_cb)
        settings_layout.addWidget(self.ignore_date_cb)
        settings_layout.addWidget(self.asymmetric_cb)
        
        layout.addWidget(self.settings_group)
        
        # Comparison table grid
        self.table = QTableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(
            [tr("Relative Path"), tr("Operation"), tr("Reason"), tr("Details")]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        
        # Progress and status bars
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_lbl = QLabel(tr("Ready."), self)
        
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_lbl)
        
        # Control actions layout
        btn_layout = QHBoxLayout()
        self.compare_btn = QPushButton(tr("Compare"), self)
        self.compare_btn.clicked.connect(self._on_compare)
        
        self.sync_btn = QPushButton(tr("Synchronize"), self)
        self.sync_btn.setEnabled(False)
        self.sync_btn.clicked.connect(self._on_sync)
        
        self.stop_btn = QPushButton(tr("Stop"), self)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        
        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_box.rejected.connect(self.reject)
        
        btn_layout.addWidget(self.compare_btn)
        btn_layout.addWidget(self.sync_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_box)
        
        layout.addLayout(btn_layout)

    def _on_compare(self) -> None:
        self.table.setRowCount(0)
        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        self.comp_worker = SyncCompareWorker(
            left_dir=self.left_dir,
            right_dir=self.right_dir,
            recursive=self.recursive_cb.isChecked(),
            by_content=self.content_cb.isChecked(),
            ignore_date=self.ignore_date_cb.isChecked()
        )
        self.comp_worker.progress.connect(self.status_lbl.setText)
        self.comp_worker.finished_compare.connect(self._on_compare_finished)
        self.comp_worker.start()

    def _on_compare_finished(self, diffs: list) -> None:
        self.diffs = diffs
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        
        # Filter out "Equal" files if we only want to show differences
        non_equal_diffs = [d for d in diffs if d[1] != "="]
        
        self.table.setRowCount(len(non_equal_diffs))
        for idx, diff in enumerate(non_equal_diffs):
            rel, op, desc, l_path, r_path = diff
            self.table.setItem(idx, 0, QTableWidgetItem(rel))
            self.table.setItem(idx, 1, QTableWidgetItem(op))
            self.table.setItem(idx, 2, QTableWidgetItem(desc))
            
            detail_str = ""
            if op == "->":
                detail_str = tr("Copy to Right")
            elif op == "<-":
                detail_str = (
                    tr("Delete from Right") if self.asymmetric_cb.isChecked()
                    else tr("Copy to Left")
                )
            elif op == "!=":
                detail_str = tr("Conflict")
            self.table.setItem(idx, 3, QTableWidgetItem(detail_str))
            
        self.status_lbl.setText(
            tr("Comparison finished. Found %d differences.") % len(non_equal_diffs)
        )
        if non_equal_diffs:
            self.sync_btn.setEnabled(True)

    def _on_sync(self) -> None:
        res = QMessageBox.question(
            self, tr("Confirm Synchronization"),
            tr("Are you sure you want to synchronize the directories?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if res != QMessageBox.StandardButton.Yes:
            return
            
        self.compare_btn.setEnabled(False)
        self.sync_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        
        non_equal_diffs = [d for d in self.diffs if d[1] != "="]
        
        self.exec_worker = SyncExecuteWorker(non_equal_diffs, self.asymmetric_cb.isChecked())
        self.exec_worker.progress.connect(self._on_sync_progress)
        self.exec_worker.finished_sync.connect(self._on_sync_finished)
        self.exec_worker.start()

    def _on_sync_progress(self, filename: str, idx: int, total: int) -> None:
        self.status_lbl.setText(tr("Synchronizing: %s") % filename)
        if total > 0:
            self.progress_bar.setValue(int((idx / total) * 100))

    def _on_sync_finished(self, success: bool, message: str) -> None:
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        
        if success:
            QMessageBox.information(self, tr("Success"), message)
            self.table.setRowCount(0)
            self.sync_btn.setEnabled(False)
        else:
            QMessageBox.critical(self, tr("Failed"), message)
        self.status_lbl.setText(tr("Ready."))

    def _on_stop(self) -> None:
        if self.comp_worker:
            self.comp_worker.cancel()
            self.comp_worker.wait()
        if self.exec_worker:
            self.exec_worker.cancel()
            self.exec_worker.wait()
        self.compare_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText(tr("Operation stopped."))

    def closeEvent(self, event) -> None:
        self._on_stop()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Synchronize Directories"))
        self.label_left_dir.setText(tr("Left Directory: <b>%s</b>") % self.left_dir)
        self.label_right_dir.setText(tr("Right Directory: <b>%s</b>") % self.right_dir)
        self.settings_group.setTitle(tr("Synchronize Settings"))
        self.recursive_cb.setText(tr("Compare subdirectories"))
        self.content_cb.setText(tr("Compare by content"))
        self.ignore_date_cb.setText(tr("Ignore date"))
        self.asymmetric_cb.setText(tr("Asymmetric (Delete target if missing in source)"))
        self.table.setHorizontalHeaderLabels(
            [tr("Relative Path"), tr("Operation"), tr("Reason"), tr("Details")]
        )
        self.status_lbl.setText(tr("Ready."))
        self.compare_btn.setText(tr("Compare"))
        self.sync_btn.setText(tr("Synchronize"))
        self.stop_btn.setText(tr("Stop"))
