"""
Advanced File Search Dialog (F7 Search / cm_Search).
Allows finding files by pattern, size, date, content search, and feeds results back to main panels.
"""
from __future__ import annotations

import os
import time
import warnings
import weakref
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtCore import QEvent, Qt, Signal, QCoreApplication
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QListWidget, QProgressBar, QGroupBox,
    QFormLayout, QFileDialog, QSpinBox, QSplitter, QListWidgetItem, QWidget
)

from ..core.i18n import ntr, on_language_changed, safe_tr, tr
from ..core.search_backends import (
    BaseSearchWorker,
    DeepScanWorker,
    SpotlightSearchWorker,
    compile_search_regex,
)
from ..core.theme_metrics import insets, space
from ..utils.qt_utils import retire_cancelled_thread
from .dialog_chrome import DialogHeaderBar, FilterPillCheckBox, make_hairline_divider

# How long Stop may block the GUI thread before the worker is left to finish
# on its own (issue #231). Most workers stop well within this.
_STOP_WAIT_MS = 250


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
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.initial_path = initial_path
        self.worker: BaseSearchWorker | None = None
        # A cancelled worker that has not finished yet; Start stays disabled
        # until its native finished() so two scans never overlap (issue #231).
        self._stopping_worker: BaseSearchWorker | None = None
        self._stopped_status: str = ""
        self._is_searching: bool = False
        self._found_filepaths: list[str] = []
        self._last_status_update: float = 0.0
        self._status_state: tuple[str, object] = ("ready", "")
        dlg_ref = weakref.ref(self)
        active = [True]

        def _on_lang(_lang: str) -> None:
            dlg = dlg_ref()
            if dlg is not None and shiboken_is_valid(dlg):
                dlg.retranslate_ui()

        unsub = on_language_changed(_on_lang)

        def _disconnect_i18n(*_args: object) -> None:
            if active[0]:
                active[0] = False
                unsub()

        self._unsubscribe_i18n = _disconnect_i18n
        self.destroyed.connect(_disconnect_i18n)

        screen = self.screen() or QGuiApplication.primaryScreen()
        screen_w = screen.availableGeometry().width() if screen and screen.availableGeometry().width() > 0 else 1920
        max_w = min(1000, max(650, int(screen_w * 0.7))) if screen_w >= 650 else screen_w
        min_w = min(650, max_w)
        self.setMinimumSize(min_w, 480)
        self.setMaximumWidth(max_w)
        self.resize(min(750, max_w), 700)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            symbol_name="search",
            title=tr("Find Files"),
            parent=self,
        )
        layout.addWidget(self._header_bar)

        # Splitter to divide Search options vs Results
        splitter = QSplitter(Qt.Orientation.Vertical, self)
        layout.addWidget(splitter, 1)
        
        # Options Widget
        options_widget = QWidget(self)
        options_layout = QVBoxLayout(options_widget)
        options_layout.setContentsMargins(*insets("none"))
        options_layout.setSpacing(space("md"))
        
        # Group 1: General Parameters
        self.gen_group = QGroupBox(tr("General"), self)
        gen_form = QFormLayout(self.gen_group)
        from .typography import configure_form
        configure_form(gen_form)
        
        self.path_input = QLineEdit(initial_path, self.gen_group)
        self.path_input.setToolTip(initial_path)
        self.path_input.textChanged.connect(self.path_input.setToolTip)
        self.path_input.returnPressed.connect(self._trigger_enter_search)
        self.browse_btn = QPushButton("...", self.gen_group)
        self.browse_btn.setAutoDefault(False)
        self.browse_btn.setDefault(False)
        self.browse_btn.clicked.connect(self._browse_dir)
        path_layout = QHBoxLayout()
        path_layout.addWidget(self.path_input)
        path_layout.addWidget(self.browse_btn)
        self.label_search_in = QLabel(tr("Search in directory:"))
        gen_form.addRow(self.label_search_in, path_layout)
        
        self.pattern_input = QLineEdit(self._last_pattern, self.gen_group)
        self.pattern_input.returnPressed.connect(self._trigger_enter_search)
        self.regex_cb = FilterPillCheckBox(tr("Regular Expression"), parent=self.gen_group)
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
        from .typography import configure_form
        configure_form(adv_form)
        
        self.content_input = QLineEdit(self.adv_group)
        self.content_input.returnPressed.connect(self._trigger_enter_search)
        self.content_input.setPlaceholderText(tr("Find text inside files..."))
        self.case_sensitive_cb = FilterPillCheckBox(tr("Case sensitive content search"), parent=self.adv_group)
        
        self.label_search_text = QLabel(tr("Search for text:"))
        adv_form.addRow(self.label_search_text, self.content_input)
        adv_form.addRow("", self.case_sensitive_cb)
        
        # Size filter
        size_layout = QHBoxLayout()
        self.min_size_spin = QSpinBox(self.adv_group)
        self.min_size_spin.setRange(0, 999999999)
        self.min_size_spin.setSuffix(" " + tr("KB"))
        self.max_size_spin = QSpinBox(self.adv_group)
        self.max_size_spin.setRange(0, 999999999)
        self.max_size_spin.setValue(0)
        self.max_size_spin.setSuffix(" " + tr("KB"))
        self.label_min_size = QLabel(tr("Min size:"), self.adv_group)
        self.label_max_size = QLabel(tr("Max size (0=unlimited):"), self.adv_group)
        size_layout.addWidget(self.label_min_size)
        size_layout.addWidget(self.min_size_spin)
        size_layout.addSpacing(space("lg"))
        size_layout.addWidget(self.label_max_size)
        size_layout.addWidget(self.max_size_spin)
        self.label_file_size = QLabel(tr("File size:"))
        adv_form.addRow(self.label_file_size, size_layout)
        
        # Date filter
        self.days_spin = QSpinBox(self.adv_group)
        self.days_spin.setRange(0, 3650)
        self.days_spin.setSuffix(f" {tr('days')}")
        self.label_modified = QLabel(tr("Modified within last:"))
        adv_form.addRow(self.label_modified, self.days_spin)
        
        options_layout.addWidget(self.adv_group)
        splitter.addWidget(options_widget)
        
        # Results Widget
        results_widget = QWidget(self)
        results_layout = QVBoxLayout(results_widget)
        results_layout.setContentsMargins(*insets("none"))
        results_layout.setSpacing(space("md"))

        self.results_list = QListWidget(results_widget)
        self.results_list.setAlternatingRowColors(True)
        self.results_list.itemActivated.connect(self._on_item_activated)
        self.results_list.itemSelectionChanged.connect(self._update_item_buttons)
        results_layout.addWidget(self.results_list)
        
        # Pinned footer (outside the splitter): progress, status and actions
        footer_widget = QWidget(self)
        footer_layout = QVBoxLayout(footer_widget)
        footer_layout.setContentsMargins(*insets("none"))
        footer_layout.setSpacing(space("md"))

        self.progress_bar = QProgressBar(footer_widget)
        self.progress_bar.setVisible(False)
        self.status_label = QLabel(tr("Ready."), footer_widget)

        footer_layout.addWidget(self.progress_bar)
        footer_layout.addWidget(self.status_label)

        # Search / Control Action buttons
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(*insets("none"))
        btn_layout.setSpacing(space("xs"))
        self.search_btn = QPushButton(tr("&Start Search"), footer_widget)
        self.search_btn.setObjectName("primaryButton")
        self.search_btn.setDefault(False)
        self.search_btn.setAutoDefault(False)
        self.search_btn.clicked.connect(self._on_search_btn_clicked)
        self.stop_btn = self.search_btn  # Backward-compatible alias

        self.deep_scan_btn = QPushButton(tr("&Deep Scan"), footer_widget)
        self.deep_scan_btn.setAutoDefault(False)
        self.deep_scan_btn.setDefault(False)
        self.deep_scan_btn.clicked.connect(self._start_deep_scan)

        self.view_btn = QPushButton(tr("View (F3)"), footer_widget)
        self.view_btn.setAutoDefault(False)
        self.view_btn.setDefault(False)
        self.view_btn.setEnabled(False)
        self.view_btn.clicked.connect(self._view_selected)

        self.edit_btn = QPushButton(tr("Edit (F4)"), footer_widget)
        self.edit_btn.setAutoDefault(False)
        self.edit_btn.setDefault(False)
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._edit_selected)

        self.go_to_btn = QPushButton(tr("&Go to File"), footer_widget)
        self.go_to_btn.setAutoDefault(False)
        self.go_to_btn.setDefault(False)
        self.go_to_btn.setEnabled(False)
        self.go_to_btn.clicked.connect(self._go_to_selected)

        self.feed_to_listbox_btn = QPushButton(tr("Feed to &listbox"), footer_widget)
        self.feed_to_listbox_btn.setAutoDefault(False)
        self.feed_to_listbox_btn.setDefault(False)
        self.feed_to_listbox_btn.setEnabled(False)
        self.feed_to_listbox_btn.clicked.connect(self._feed_to_listbox)
        
        btn_layout.addWidget(self.search_btn)
        btn_layout.addWidget(self.deep_scan_btn)
        btn_layout.addWidget(self.view_btn)
        btn_layout.addWidget(self.edit_btn)
        btn_layout.addWidget(self.go_to_btn)
        btn_layout.addWidget(self.feed_to_listbox_btn)
        btn_layout.addStretch()

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.search_btn, "dlg_search_start")
        attach_rich_tooltip(self.deep_scan_btn, "dlg_search_deep")
        attach_rich_tooltip(self.view_btn, "fkey_F3")
        attach_rich_tooltip(self.edit_btn, "fkey_F4")
        attach_rich_tooltip(self.feed_to_listbox_btn, "dlg_search_feed")

        
        footer_layout.addLayout(btn_layout)
        splitter.addWidget(results_widget)
        layout.addWidget(make_hairline_divider(self))
        layout.addWidget(footer_widget)

        # Keyboard shortcuts for F3 and F4
        self.f3_shortcut = QShortcut(QKeySequence("F3"), self)
        self.f3_shortcut.activated.connect(self._view_selected)
        self.f4_shortcut = QShortcut(QKeySequence("F4"), self)
        self.f4_shortcut.activated.connect(self._edit_selected)
        
        # Set splitter sizes
        splitter.setChildrenCollapsible(False)
        splitter.setSizes([380, 220])

        # Configure tab order starting with pattern_input
        self.setTabOrder(self.pattern_input, self.regex_cb)
        self.setTabOrder(self.regex_cb, self.path_input)
        self.setTabOrder(self.path_input, self.browse_btn)
        self.setTabOrder(self.browse_btn, self.content_input)
        self.setTabOrder(self.content_input, self.case_sensitive_cb)
        self.setTabOrder(self.case_sensitive_cb, self.min_size_spin)
        self.setTabOrder(self.min_size_spin, self.max_size_spin)
        self.setTabOrder(self.max_size_spin, self.days_spin)
        self.setTabOrder(self.days_spin, self.search_btn)
        self.setTabOrder(self.search_btn, self.deep_scan_btn)
        self.setTabOrder(self.deep_scan_btn, self.results_list)
        self.setTabOrder(self.results_list, self.view_btn)
        self.setTabOrder(self.view_btn, self.edit_btn)
        self.setTabOrder(self.edit_btn, self.go_to_btn)
        self.setTabOrder(self.go_to_btn, self.feed_to_listbox_btn)

    def _on_regex_toggled(self, checked: bool) -> None:
        self._update_pattern_placeholder()

    def _update_pattern_placeholder(self) -> None:
        if hasattr(self, "regex_cb") and self.regex_cb.isChecked():
            self.pattern_input.setPlaceholderText(tr("e.g. ^test_.*\\.py$, \\d+ (regular expression)"))
        else:
            self.pattern_input.setPlaceholderText(tr("e.g. txt, test, *.py (wildcards & substrings)"))

    def _on_search_btn_clicked(self) -> None:
        if self._is_searching:
            self._stop_search()
        else:
            self._start_default_search()

    def _start_default_search(self) -> None:
        if self._stopping_worker is not None:
            return  # the previous scan is still winding down
        import sys
        if sys.platform == "darwin":
            self._start_search(SpotlightSearchWorker)
            if self._is_searching:
                self._set_status_state("spotlight")
        else:
            self._start_deep_scan()

    def _trigger_enter_search(self) -> None:
        if not self._is_searching:
            self._start_default_search()

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Search Start Directory"), self.path_input.text())
        if path:
            self.path_input.setText(path)

    def _start_instant_search(self) -> None:
        self._start_default_search()

    def _start_deep_scan(self) -> None:
        self._start_search(DeepScanWorker)
        
    def _start_search(self, worker_cls: type[BaseSearchWorker]) -> None:
        self._stop_search()
        if self._stopping_worker is not None:
            return  # the previous scan is still winding down

        start_dir = self.path_input.text().strip()
        if not start_dir or not os.path.isdir(start_dir):
            self.results_list.setUpdatesEnabled(False)
            self.results_list.clear()
            self.results_list.setUpdatesEnabled(True)
            self._found_filepaths.clear()
            self.progress_bar.setVisible(False)
            self._is_searching = False
            self.search_btn.setText(tr("&Start Search"))
            self.deep_scan_btn.setEnabled(True)
            self.feed_to_listbox_btn.setEnabled(False)
            self._set_status_state("dir_not_found", start_dir or "''")
            return
        
        is_regex = self.regex_cb.isChecked()
        pattern = self.pattern_input.text().strip()

        # Remember session settings
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = is_regex

        # Check regex validity before launching search
        if is_regex:
            _, err = compile_search_regex(pattern)
            if err:
                self.results_list.setUpdatesEnabled(False)
                self.results_list.clear()
                self.results_list.setUpdatesEnabled(True)
                self._found_filepaths.clear()
                self.progress_bar.setVisible(False)
                self._is_searching = False
                self.search_btn.setText(tr("&Start Search"))
                self.deep_scan_btn.setEnabled(True)
                self.feed_to_listbox_btn.setEnabled(False)
                self._set_status_state("invalid_regex", err)
                return

        self.results_list.setUpdatesEnabled(False)
        self.results_list.clear()
        self.results_list.setUpdatesEnabled(True)
        self._found_filepaths.clear()
        self._last_status_update = 0.0
        self._is_searching = True
        self.search_btn.setText(tr("&Stop Search"))
        self.deep_scan_btn.setEnabled(False)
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
            start_dir=start_dir,
            pattern=pattern,
            content_text=self.content_input.text(),
            case_sensitive=self.case_sensitive_cb.isChecked(),
            min_size=min_bytes,
            max_size=max_bytes,
            days_old=days_old,
            is_regex=is_regex,
        )
        
        self.worker.batch_found.connect(self._on_batch_found)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_search.connect(self._on_finished)
        self.worker.start()

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def _set_status_state(self, state: str, payload: object = "") -> None:
        self._status_state = (state, payload)
        self._apply_status_text()

    def _apply_status_text(self) -> None:
        state, payload = self._status_state
        if state == "spotlight":
            self.status_label.setText(tr("⚡️ Spotlight searching..."))
        elif state == "dir_not_found":
            self.status_label.setText(safe_tr("Directory not found: %s", str(payload)))
        elif state == "invalid_regex":
            self.status_label.setText(safe_tr("Invalid regular expression: %s", str(payload)))
        elif state == "progress_found":
            msg, count = payload
            self.status_label.setText(f"{msg} ({safe_tr('Found %d item(s)...', count)})")
        elif state == "found_count":
            self.status_label.setText(safe_tr("Found %d item(s)...", int(payload)))
        elif state == "stopping":
            self.status_label.setText(tr("Stopping search..."))
        elif state == "stopped":
            count = int(payload)
            noun = ntr("file", "files", count)
            self.status_label.setText(safe_tr("Search stopped. %d %s found.", count, noun))
        elif state == "spotlight_empty":
            self.status_label.setText(
                tr("0 files found. Try Deep Scan for full directory traversal.")
            )
        elif state == "finished":
            count = int(payload)
            noun = ntr("file", "files", count)
            self.status_label.setText(safe_tr("Search finished. %d %s found.", count, noun))
        elif state == "raw":
            self.status_label.setText(str(payload))
        else:
            self.status_label.setText(tr("Ready."))

    def _on_progress(self, msg: str) -> None:
        if not self._is_searching:
            return
        if self._found_filepaths:
            self._set_status_state("progress_found", (msg, len(self._found_filepaths)))
        else:
            self._set_status_state("raw", msg)

    def _detach_worker(self, worker: BaseSearchWorker) -> None:
        """Disconnect *worker* from this dialog's slots (safe to call twice)."""
        for signal, slot in (
            (worker.batch_found, self._on_batch_found),
            (worker.progress, self._on_progress),
            (worker.finished_search, self._on_finished),
        ):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass

    def _retire_worker(self) -> None:
        """Cancel the current worker and stop referencing it.

        A worker that does not stop within ``_STOP_WAIT_MS`` keeps running in
        the background, anchored until its native ``finished()`` so it is never
        destroyed while running; Start stays disabled until then.
        """
        worker = self.worker
        if worker is None:
            return
        self.worker = None
        self._detach_worker(worker)
        worker.cancel()
        if retire_cancelled_thread(worker, _STOP_WAIT_MS, self._on_stopped_worker_finished):
            self._stopping_worker = worker
            self.search_btn.setEnabled(False)
            self.deep_scan_btn.setEnabled(False)

    def _on_stopped_worker_finished(self) -> None:
        if self._stopping_worker is None:
            return
        self._stopping_worker = None
        self.search_btn.setEnabled(True)
        self.deep_scan_btn.setEnabled(True)
        stopped_state = getattr(self, "_stopped_status_state", None)
        if stopped_state:
            self._status_state = stopped_state
            self._apply_status_text()
        elif self._stopped_status:
            self._set_status_state("raw", self._stopped_status)

    def _stop_search(self) -> None:
        was_searching = self._is_searching
        self._is_searching = False
        self._retire_worker()
        if not was_searching:
            return
        self._on_finished(len(self._found_filepaths), cancelled=True)
        self._stopped_status_state = ("ready", "")
        if self._stopping_worker is not None:
            # _on_finished re-enabled the buttons; keep them off until the
            # cancelled worker has really exited.
            self.search_btn.setEnabled(False)
            self.deep_scan_btn.setEnabled(False)
            self._stopped_status_state = self._status_state
            self._stopped_status = self.status_label.text()
            self._set_status_state("stopping")

    def _on_batch_found(self, filepaths: list[str]) -> None:
        if not filepaths:
            return
        if not self._is_searching and self.worker is not None:
            return
        self._found_filepaths.extend(filepaths)
        base_dir = self.path_input.text()
        self.results_list.setUpdatesEnabled(False)
        for fp in filepaths:
            try:
                rel_path = os.path.relpath(fp, base_dir)
            except ValueError:
                rel_path = fp
            item = QListWidgetItem(f"{rel_path} ({fp})")
            item.setData(Qt.ItemDataRole.UserRole, fp)
            self.results_list.addItem(item)
        self.results_list.setUpdatesEnabled(True)
        self.feed_to_listbox_btn.setEnabled(True)

        now = time.time()
        if now - self._last_status_update >= 0.1:
            self._set_status_state("found_count", len(self._found_filepaths))
            self._last_status_update = now
            QCoreApplication.processEvents()

    def _on_file_found(self, filepath: str) -> None:
        self._on_batch_found([filepath])

    def _on_finished(self, total_count: int, cancelled: bool = False) -> None:
        self._is_searching = False
        self.search_btn.setText(tr("&Start Search"))
        self.deep_scan_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        count = len(self._found_filepaths) if self._found_filepaths else total_count
        self.feed_to_listbox_btn.setEnabled(count > 0)
        self._update_item_buttons()
        
        if cancelled:
            self._set_status_state("stopped", count)
        elif count == 0 and isinstance(self.worker, SpotlightSearchWorker):
            self._set_status_state("spotlight_empty")
        else:
            self._set_status_state("finished", count)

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
        self._stop_search()
        filepaths = list(self._found_filepaths) if self._found_filepaths else [
            self.results_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.results_list.count())
            if self.results_list.item(i).data(Qt.ItemDataRole.UserRole)
        ]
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

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self._is_searching:
            self._stop_search()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "pattern_input") and self.pattern_input.isVisible() and self.pattern_input.isEnabled():
            self.pattern_input.setFocus()
            self.pattern_input.selectAll()

    def done(self, result: int) -> None:
        self._stop_search()
        self._cleanup_i18n()
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = self.regex_cb.isChecked()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._stop_search()
        self._cleanup_i18n()
        SearchDialog._last_pattern = self.pattern_input.text()
        SearchDialog._last_is_regex = self.regex_cb.isChecked()
        self.results_list.clear()
        self._found_filepaths.clear()
        super().closeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Find Files"))
        self._header_bar.set_title(tr("Find Files"))
        self.gen_group.setTitle(tr("General"))
        self._update_pattern_placeholder()
        self.regex_cb.setText(tr("Regular Expression"))
        self.label_search_in.setText(tr("Search in directory:"))
        self.label_pattern.setText(tr("File names pattern:"))
        self.adv_group.setTitle(tr("Advanced Filters"))
        self.min_size_spin.setSuffix(" " + tr("KB"))
        self.max_size_spin.setSuffix(" " + tr("KB"))
        self.content_input.setPlaceholderText(tr("Find text inside files..."))
        self.case_sensitive_cb.setText(tr("Case sensitive content search"))
        self.label_search_text.setText(tr("Search for text:"))
        self.label_min_size.setText(tr("Min size:"))
        self.label_max_size.setText(tr("Max size (0=unlimited):"))
        self.label_file_size.setText(tr("File size:"))
        self.label_modified.setText(tr("Modified within last:"))
        self.days_spin.setSuffix(f" {tr('days')}")
        self._apply_status_text()
        self.search_btn.setText(tr("&Stop Search") if self._is_searching else tr("&Start Search"))
        self.deep_scan_btn.setText(tr("&Deep Scan"))
        self.view_btn.setText(tr("View (F3)"))
        self.edit_btn.setText(tr("Edit (F4)"))
        self.go_to_btn.setText(tr("&Go to File"))
        self.feed_to_listbox_btn.setText(tr("Feed to &listbox"))
