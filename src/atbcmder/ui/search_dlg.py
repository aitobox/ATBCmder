"""
Advanced File Search Dialog (F7 Search / cm_Search).
Allows finding files by pattern, size, date, content search, and feeds results back to main panels.
"""
from __future__ import annotations

import os
import re
import fnmatch
import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QCheckBox, QListWidget, QProgressBar, QGroupBox,
    QFormLayout, QFileDialog, QSpinBox, QComboBox, QMessageBox,
    QSplitter, QListWidgetItem, QWidget
)

from ..core.i18n import ntr, tr
from ..core.search_backends import (
    BaseSearchWorker,
    DeepScanWorker,
    SpotlightSearchWorker,
    compile_search_regex,
)


class SearchDialog(QDialog):
    """
    Advanced File Search Dialog mimicking fFindDlg.pas features.
    """
    go_to_file_requested = Signal(str)        # Emitted when user selects file and clicks Go To / Enter
    view_file_requested = Signal(str)         # Emitted to view file (F3)
    edit_file_requested = Signal(str)         # Emitted to edit file (F4)
    feed_to_listbox_requested = Signal(list)  # Emitted with list of filepaths to open in panel tab

    _last_pattern: str = ""
    _last_is_regex: bool = False

    def __init__(self, initial_path: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Find Files"))
        self.resize(750, 550)
        self.initial_path = initial_path
        self.worker: BaseSearchWorker | None = None
        
        from PySide6.QtCore import QTimer
        self.instant_search_timer = QTimer(self)
        self.instant_search_timer.setSingleShot(True)
        self.instant_search_timer.setInterval(300)
        self.instant_search_timer.timeout.connect(self._start_instant_search)

        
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
        self.path_input.textChanged.connect(self.instant_search_timer.start)
        self.path_input.returnPressed.connect(self._trigger_enter_search)
        self.browse_btn = QPushButton("...", self.gen_group)
        self.browse_btn.clicked.connect(self._browse_dir)
        path_layout = QHBoxLayout()
        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_btn)
        self.label_search_in = QLabel(tr("Search in directory:"))
        gen_form.addRow(self.label_search_in, path_layout)
        
        self.pattern_input = QLineEdit(self._last_pattern, self.gen_group)
        self.pattern_input.textChanged.connect(self.instant_search_timer.start)
        self.pattern_input.returnPressed.connect(self._trigger_enter_search)
        self.regex_cb = QCheckBox(tr("Regular Expression"), self.gen_group)
        self.regex_cb.setChecked(self._last_is_regex)
        self.regex_cb.toggled.connect(self._on_regex_toggled)
        self._update_pattern_placeholder()

        pattern_layout = QHBoxLayout()
        pattern_layout.addWidget(self.pattern_input)
        pattern_layout.addWidget(self.regex_cb)
        self.label_pattern = QLabel(tr("File names pattern:"))
        gen_form.addRow(self.label_pattern, pattern_layout)
        
        options_layout.addWidget(self.gen_group)
        
        # Group 2: Advanced Search (Content / Size / Date)
        self.adv_group = QGroupBox(tr("Advanced Filters"), self)
        adv_form = QFormLayout(self.adv_group)
        
        self.content_input = QLineEdit(self.adv_group)
        self.content_input.textChanged.connect(self.instant_search_timer.start)
        self.content_input.returnPressed.connect(self._trigger_enter_search)
        self.content_input.setPlaceholderText(tr("Find text inside files..."))
        self.case_sensitive_cb = QCheckBox(tr("Case sensitive content search"), self.adv_group)
        self.case_sensitive_cb.stateChanged.connect(self.instant_search_timer.start)
        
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
        self.min_size_spin.valueChanged.connect(self.instant_search_timer.start)
        self.max_size_spin = QSpinBox(self.adv_group)
        self.max_size_spin.setRange(0, 999999999)
        self.max_size_spin.setValue(0)
        self.max_size_spin.setSuffix(" KB")
        self.max_size_spin.valueChanged.connect(self.instant_search_timer.start)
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
        self.days_spin.valueChanged.connect(self.instant_search_timer.start)
        self.label_modified = QLabel(tr("Modified within last:"))
        adv_form.addRow(self.label_modified, self.days_spin)
        
        options_layout.addWidget(self.adv_group)
        splitter.addWidget(options_widget)
        
        # Results Widget
        results_widget = QWidget(self)
        results_layout = QVBoxLayout(results_widget)
        results_layout.setContentsMargins(0, 0, 0, 0)
        
        self.results_list = QListWidget(results_widget)
        self.results_list.itemActivated.connect(self._on_item_activated)
        self.results_list.itemSelectionChanged.connect(self._update_item_buttons)
        results_layout.addWidget(self.results_list)
        
        # Progress and status bars
        self.progress_bar = QProgressBar(results_widget)
        self.progress_bar.setVisible(False)
        self.status_label = QLabel(tr("Ready."), results_widget)
        
        results_layout.addWidget(self.progress_bar)
        results_layout.addWidget(self.status_label)
        
        # Search / Control Action buttons
        btn_layout = QHBoxLayout()
        self.deep_scan_btn = QPushButton(tr("Deep Scan"), results_widget)
        self.deep_scan_btn.clicked.connect(self._start_deep_scan)
        self.stop_btn = QPushButton(tr("Stop"), results_widget)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._stop_search)

        self.view_btn = QPushButton(tr("View (F3)"), results_widget)
        self.view_btn.setEnabled(False)
        self.view_btn.clicked.connect(self._view_selected)

        self.edit_btn = QPushButton(tr("Edit (F4)"), results_widget)
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._edit_selected)

        self.go_to_btn = QPushButton(tr("Go To File"), results_widget)
        self.go_to_btn.setEnabled(False)
        self.go_to_btn.clicked.connect(self._go_to_selected)

        self.feed_to_listbox_btn = QPushButton(tr("Feed to listbox"), results_widget)
        self.feed_to_listbox_btn.setEnabled(False)
        self.feed_to_listbox_btn.clicked.connect(self._feed_to_listbox)
        
        btn_layout.addWidget(self.deep_scan_btn)
        btn_layout.addWidget(self.stop_btn)
        btn_layout.addWidget(self.view_btn)
        btn_layout.addWidget(self.edit_btn)
        btn_layout.addWidget(self.go_to_btn)
        btn_layout.addWidget(self.feed_to_listbox_btn)
        btn_layout.addStretch()
        
        results_layout.addLayout(btn_layout)
        splitter.addWidget(results_widget)

        # Keyboard shortcuts for F3 and F4
        self.f3_shortcut = QShortcut(QKeySequence("F3"), self)
        self.f3_shortcut.activated.connect(self._view_selected)
        self.f4_shortcut = QShortcut(QKeySequence("F4"), self)
        self.f4_shortcut.activated.connect(self._edit_selected)
        
        # Set splitter sizes
        splitter.setSizes([300, 250])

    def _on_regex_toggled(self, checked: bool) -> None:
        self._update_pattern_placeholder()
        self.instant_search_timer.start()

    def _update_pattern_placeholder(self) -> None:
        if hasattr(self, "regex_cb") and self.regex_cb.isChecked():
            self.pattern_input.setPlaceholderText(tr("e.g. ^test_.*\\.py$, \\d+ (regular expression)"))
        else:
            self.pattern_input.setPlaceholderText(tr("e.g. txt, test, *.py (wildcards & substrings)"))

    def _trigger_enter_search(self) -> None:
        import sys
        if sys.platform == "darwin":
            self._start_instant_search()
        else:
            self._start_deep_scan()

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Search Start Directory"), self.path_input.text())
        if path:
            self.path_input.setText(path)

    def _start_instant_search(self) -> None:
        import sys
        if sys.platform != "darwin":
            return
            
        self._start_search(SpotlightSearchWorker)
        self.status_label.setText(tr("⚡️ Spotlight searching..."))

    def _start_deep_scan(self) -> None:
        self._start_search(DeepScanWorker)
        
    def _start_search(self, worker_cls: type[BaseSearchWorker]) -> None:
        self._stop_search()
        
        is_regex = self.regex_cb.isChecked()
        pattern = self.pattern_input.text().strip()

        # Remember session settings
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = is_regex

        # Check regex validity before launching search
        if is_regex:
            _, err = compile_search_regex(pattern)
            if err:
                self.results_list.clear()
                self.progress_bar.setVisible(False)
                self.deep_scan_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                self.feed_to_listbox_btn.setEnabled(False)
                self.status_label.setText(tr("Invalid regular expression: %s") % err)
                return

        self.results_list.clear()
        self.deep_scan_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.go_to_btn.setEnabled(False)
        self.view_btn.setEnabled(False)
        self.edit_btn.setEnabled(False)
        self.feed_to_listbox_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        
        min_bytes = self.min_size_spin.value() * 1024
        max_bytes = self.max_size_spin.value() * 1024 if self.max_size_spin.value() > 0 else -1
        days_old = self.days_spin.value() if self.days_spin.value() > 0 else -1
        
        self.worker = worker_cls(
            start_dir=self.path_input.text(),
            pattern=pattern,
            content_text=self.content_input.text(),
            case_sensitive=self.case_sensitive_cb.isChecked(),
            min_size=min_bytes,
            max_size=max_bytes,
            days_old=days_old,
            is_regex=is_regex,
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
        self.feed_to_listbox_btn.setEnabled(True)
        self.status_label.setText(
            tr("Found %d item(s)...") % self.results_list.count()
        )

    def _on_finished(self, total_count: int, cancelled: bool = False) -> None:
        self.deep_scan_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.feed_to_listbox_btn.setEnabled(total_count > 0)
        self._update_item_buttons()
        
        noun = ntr("file", "files", total_count)
        if cancelled:
            self.status_label.setText(
                tr("Search stopped. %d %s found.") % (total_count, noun)
            )
        elif total_count == 0 and isinstance(self.worker, SpotlightSearchWorker):
            self.status_label.setText(
                tr("0 files found. Try Deep Scan for full directory traversal.")
            )
        else:
            self.status_label.setText(
                tr("Search finished. %d %s found.") % (total_count, noun)
            )

    def _get_selected_filepath(self) -> str | None:
        item = self.results_list.currentItem()
        if item:
            return item.data(Qt.ItemDataRole.UserRole)
        return None

    def _update_item_buttons(self) -> None:
        has_sel = self._get_selected_filepath() is not None
        self.go_to_btn.setEnabled(has_sel)
        self.view_btn.setEnabled(has_sel)
        self.edit_btn.setEnabled(has_sel)

    def _go_to_selected(self) -> None:
        filepath = self._get_selected_filepath()
        if filepath:
            self.go_to_file_requested.emit(filepath)
            self.accept()

    def _view_selected(self) -> None:
        filepath = self._get_selected_filepath()
        if filepath:
            self.view_file_requested.emit(filepath)

    def _edit_selected(self) -> None:
        filepath = self._get_selected_filepath()
        if filepath:
            self.edit_file_requested.emit(filepath)

    def _feed_to_listbox(self) -> None:
        filepaths: list[str] = []
        for i in range(self.results_list.count()):
            item = self.results_list.item(i)
            fp = item.data(Qt.ItemDataRole.UserRole)
            if fp:
                filepaths.append(fp)
        if filepaths:
            self.feed_to_listbox_requested.emit(filepaths)
            self.accept()

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        filepath = item.data(Qt.ItemDataRole.UserRole)
        if filepath:
            self.go_to_file_requested.emit(filepath)
            self.accept()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        self._on_item_activated(item)

    def done(self, result: int) -> None:
        self._stop_search()
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = self.regex_cb.isChecked()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._stop_search()
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = self.regex_cb.isChecked()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Find Files"))
        self.gen_group.setTitle(tr("General"))
        self._update_pattern_placeholder()
        self.regex_cb.setText(tr("Regular Expression"))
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
        self.deep_scan_btn.setText(tr("Deep Scan"))
        self.stop_btn.setText(tr("Stop"))
        self.view_btn.setText(tr("View (F3)"))
        self.edit_btn.setText(tr("Edit (F4)"))
        self.go_to_btn.setText(tr("Go To File"))
        self.feed_to_listbox_btn.setText(tr("Feed to listbox"))
