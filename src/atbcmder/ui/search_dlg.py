"""
Advanced File Search Dialog (F7 Search / cm_Search).
Allows finding files by pattern, size, date, content search, and feeds results back to main panels.
"""
from __future__ import annotations

import os
import fnmatch
import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QCheckBox, QListWidget, QProgressBar, QGroupBox,
    QFormLayout, QFileDialog, QSpinBox, QComboBox, QMessageBox,
    QSplitter, QListWidgetItem, QWidget
)

from ..core.i18n import ntr, tr


class SearchWorker(QThread):
    """Background worker for recursive directory search."""
    file_found = Signal(str)  # filepath
    progress = Signal(str)    # status message
    finished_search = Signal(int)    # total count

    def __init__(
        self,
        start_dir: str,
        pattern: str,
        content_text: str = "",
        case_sensitive: bool = False,
        min_size: int = 0,
        max_size: int = -1,
        days_old: int = -1,
    ) -> None:
        super().__init__()
        self.start_dir = start_dir
        self.pattern = pattern
        self.content_text = content_text
        self.case_sensitive = case_sensitive
        self.min_size = min_size
        self.max_size = max_size
        self.days_old = days_old
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        count = 0
        now = datetime.datetime.now()
        
        for root, dirs, files in os.walk(self.start_dir):
            if self._cancelled:
                break
                
            self.progress.emit(tr("Scanning: %s") % root)
            
            for filename in files:
                if self._cancelled:
                    break
                    
                # Match pattern
                if self.pattern and not fnmatch.fnmatch(filename, self.pattern):
                    continue
                    
                filepath = os.path.join(root, filename)
                
                try:
                    st = os.stat(filepath)
                    # Size filter
                    if self.min_size > 0 and st.st_size < self.min_size:
                        continue
                    if self.max_size >= 0 and st.st_size > self.max_size:
                        continue
                        
                    # Date filter
                    if self.days_old > 0:
                        file_date = datetime.datetime.fromtimestamp(st.st_mtime)
                        if (now - file_date).days > self.days_old:
                            continue
                            
                    # Content text filter
                    if self.content_text:
                        found_content = False
                        try:
                            # Search first 1MB of the file for text matches
                            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                                chunk = f.read(1024 * 1024)
                                if self.case_sensitive:
                                    if self.content_text in chunk:
                                        found_content = True
                                else:
                                    if self.content_text.lower() in chunk.lower():
                                        found_content = True
                        except OSError:
                            pass
                        if not found_content:
                            continue
                            
                    self.file_found.emit(filepath)
                    count += 1
                    
                except OSError:
                    pass
                    
        self.finished_search.emit(count)


class SearchDialog(QDialog):
    """
    Advanced File Search Dialog mimicking fFindDlg.pas features.
    """
    go_to_file_requested = Signal(str)  # Emitted when user selects file and clicks Go To

    def __init__(self, initial_path: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Find Files"))
        self.resize(750, 550)
        self.initial_path = initial_path
        self.worker: SearchWorker | None = None
        
        layout = QVBoxLayout(self)
        
        # Splitter to divide Search options vs Results
        splitter = QSplitter(Qt.Orientation.Vertical, self)
        layout.addWidget(splitter)
        
        # Options Widget
        options_widget = QWidget(self)
        options_layout = QVBoxLayout(options_widget)
        options_layout.setContentsMargins(0, 0, 0, 0)
        
        # Group 1: General Parameters
        self.gen_group = QGroupBox(tr("General"), self)
        gen_form = QFormLayout(self.gen_group)
        
        self.path_input = QLineEdit(initial_path, self.gen_group)
        self.browse_btn = QPushButton("...", self.gen_group)
        self.browse_btn.clicked.connect(self._browse_dir)
        path_layout = QHBoxLayout()
        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_btn)
        self.label_search_in = QLabel(tr("Search in directory:"))
        gen_form.addRow(self.label_search_in, path_layout)
        
        self.pattern_input = QLineEdit("*", self.gen_group)
        self.pattern_input.setPlaceholderText(tr("e.g. *.txt; *.py (semicolon separated)"))
        self.label_pattern = QLabel(tr("File names pattern:"))
        gen_form.addRow(self.label_pattern, self.pattern_input)
        
        options_layout.addWidget(self.gen_group)
        
        # Group 2: Advanced Search (Content / Size / Date)
        self.adv_group = QGroupBox(tr("Advanced Filters"), self)
        adv_form = QFormLayout(self.adv_group)
        
        self.content_input = QLineEdit(self.adv_group)
        self.content_input.setPlaceholderText(tr("Find text inside files..."))
        self.case_sensitive_cb = QCheckBox(tr("Case sensitive content search"), self.adv_group)
        
        content_layout = QVBoxLayout()
        content_layout.addWidget(self.content_input)
        content_layout.addWidget(self.case_sensitive_cb)
        self.label_search_text = QLabel(tr("Search for text:"))
        adv_form.addRow(self.label_search_text, content_layout)
        
        # Size filter
        size_layout = QHBoxLayout()
        self.min_size_spin = QSpinBox(self.adv_group)
        self.min_size_spin.setRange(0, 999999999)
        self.min_size_spin.setSuffix(" KB")
        self.max_size_spin = QSpinBox(self.adv_group)
        self.max_size_spin.setRange(0, 999999999)
        self.max_size_spin.setValue(0)
        self.max_size_spin.setSuffix(" KB")
        self.label_min_size = QLabel(tr("Min size:"), self.adv_group)
        self.label_max_size = QLabel(tr("Max size (0=unlimited):"), self.adv_group)
        size_layout.addWidget(self.label_min_size)
        size_layout.addWidget(self.min_size_spin)
        size_layout.addWidget(self.label_max_size)
        size_layout.addWidget(self.max_size_spin)
        self.label_file_size = QLabel(tr("File size:"))
        adv_form.addRow(self.label_file_size, size_layout)
        
        # Date filter
        self.days_spin = QSpinBox(self.adv_group)
        self.days_spin.setRange(0, 3650)
        self.days_spin.setSuffix(" days")
        self.label_modified = QLabel(tr("Modified within last:"))
        adv_form.addRow(self.label_modified, self.days_spin)
        
        options_layout.addWidget(self.adv_group)
        splitter.addWidget(options_widget)
        
        # Results Widget
        results_widget = QWidget(self)
        results_layout = QVBoxLayout(results_widget)
        results_layout.setContentsMargins(0, 0, 0, 0)
        
        self.results_list = QListWidget(results_widget)
        self.results_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        results_layout.addWidget(self.results_list)
        
        # Progress and status bars
        self.progress_bar = QProgressBar(results_widget)
        self.progress_bar.setVisible(False)
        self.status_label = QLabel(tr("Ready."), results_widget)
        
        results_layout.addWidget(self.progress_bar)
        results_layout.addWidget(self.status_label)
        
        # Search / Control Action buttons
        btn_layout = QHBoxLayout()
        self.start_btn = QPushButton(tr("Start Search"), results_widget)
        self.start_btn.clicked.connect(self._start_search)
        self.stop_btn = QPushButton(tr("Stop"), results_widget)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_search)
        self.go_to_btn = QPushButton(tr("Go To File"), results_widget)
        self.go_to_btn.setEnabled(False)
        self.go_to_btn.clicked.connect(self._go_to_selected)
        
        btn_layout.addWidget(self.start_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addWidget(self.go_to_btn)
        btn_layout.addStretch()
        
        results_layout.addLayout(btn_layout)
        splitter.addWidget(results_widget)
        
        # Set splitter sizes
        splitter.setSizes([300, 250])

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Search Start Directory"), self.path_input.text())
        if path:
            self.path_input.setText(path)

    def _start_search(self) -> None:
        self.results_list.clear()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.go_to_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        min_bytes = self.min_size_spin.value() * 1024
        max_bytes = self.max_size_spin.value() * 1024 if self.max_size_spin.value() > 0 else -1
        days_old = self.days_spin.value() if self.days_spin.value() > 0 else -1
        
        self.worker = SearchWorker(
            start_dir=self.path_input.text(),
            pattern=self.pattern_input.text().strip(),
            content_text=self.content_input.text(),
            case_sensitive=self.case_sensitive_cb.isChecked(),
            min_size=min_bytes,
            max_size=max_bytes,
            days_old=days_old
        )
        
        self.worker.file_found.connect(self._on_file_found)
        self.worker.progress.connect(self.status_label.setText)
        self.worker.finished_search.connect(self._on_finished)
        self.worker.start()

    def _stop_search(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.worker.wait()
        self._on_finished(self.results_list.count(), cancelled=True)

    def _on_file_found(self, filepath: str) -> None:
        rel_path = os.path.relpath(filepath, self.path_input.text())
        item = QListWidgetItem(f"{rel_path} ({filepath})")
        item.setData(Qt.ItemDataRole.UserRole, filepath)
        self.results_list.addItem(item)
        self.status_label.setText(
            tr("Found %d item(s)...") % self.results_list.count()
        )

    def _on_finished(self, total_count: int, cancelled: bool = False) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        
        noun = ntr("file", "files", total_count)
        if cancelled:
            self.status_label.setText(
                tr("Search stopped. %d %s found.") % (total_count, noun)
            )
        else:
            self.status_label.setText(
                tr("Search finished. %d %s found.") % (total_count, noun)
            )
            
        if total_count > 0:
            self.go_to_btn.setEnabled(True)

    def _go_to_selected(self) -> None:
        item = self.results_list.currentItem()
        if item:
            filepath = item.data(Qt.ItemDataRole.UserRole)
            if filepath:
                self.go_to_file_requested.emit(filepath)
                self.accept()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        filepath = item.data(Qt.ItemDataRole.UserRole)
        if filepath:
            self.go_to_file_requested.emit(filepath)
            self.accept()

    def closeEvent(self, event) -> None:
        self._stop_search()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Find Files"))
        self.gen_group.setTitle(tr("General"))
        self.pattern_input.setPlaceholderText(tr("e.g. *.txt; *.py (semicolon separated)"))
        self.label_search_in.setText(tr("Search in directory:"))
        self.label_pattern.setText(tr("File names pattern:"))
        self.adv_group.setTitle(tr("Advanced Filters"))
        self.content_input.setPlaceholderText(tr("Find text inside files..."))
        self.case_sensitive_cb.setText(tr("Case sensitive content search"))
        self.label_search_text.setText(tr("Search for text:"))
        self.label_min_size.setText(tr("Min size:"))
        self.label_max_size.setText(tr("Max size (0=unlimited):"))
        self.label_file_size.setText(tr("File size:"))
        self.label_modified.setText(tr("Modified within last:"))
        self.status_label.setText(tr("Ready."))
        self.start_btn.setText(tr("Start Search"))
        self.stop_btn.setText(tr("Stop"))
        self.go_to_btn.setText(tr("Go To File"))
