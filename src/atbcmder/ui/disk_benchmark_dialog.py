"""
Disk Benchmark dialog (cm_DiskBenchmark).

Measures sequential write/read speed and random 4 KiB read/write IOPS in a chosen local
folder. The test file lives in that folder for the length of the run and is always removed,
also on Stop, failure or closing the dialog.
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QSize, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space
from atbcmder.tool.benchmark_tool import TEST_TYPES, BenchmarkResult, BenchmarkWorker, check_target
from atbcmder.utils.qt_utils import retire_cancelled_thread
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style

_SIZES_MB = (64, 256, 1024)
_BLOCKS_KB = (64, 1024)
_STOP_WAIT_MS = 3000
_DEFAULT_WIDTH = 560


class BenchmarkThread(QThread):
    """Run :meth:`BenchmarkWorker.run_all` off the GUI thread."""

    failed = Signal(str)

    def __init__(self, folder: str, size_mb: float, buffer_kb: int) -> None:
        super().__init__()
        self.worker = BenchmarkWorker()
        self._args = (folder, size_mb, buffer_kb)

    def cancel(self) -> None:
        self.worker.cancel()

    def run(self) -> None:
        try:
            self.worker.run_all(*self._args)
        except OSError as exc:
            self.failed.emit(str(exc))


def _test_names() -> dict[str, str]:
    return {
        "seq_write": tr("Sequential write"),
        "seq_read": tr("Sequential read"),
        "random_read": tr("Random read (4 KiB)"),
        "random_write": tr("Random write (4 KiB)"),
    }


def _size_label(size_mb: int) -> str:
    return f"{size_mb // 1024} GB" if size_mb >= 1024 else f"{size_mb} MB"


class _ResultTable(QTableWidget):
    """A short table that is never laid out smaller than its header and all of its rows."""

    _fitting = False

    def updateGeometries(self) -> None:
        """Qt calls this whenever the header, rows, font or style change the table's metrics."""
        super().updateGeometries()
        if self._fitting:
            return
        self._fitting = True
        try:
            self._fit_height()
        finally:
            self._fitting = False

    def _fit_height(self) -> None:
        rows = self.verticalHeader()
        for row in range(self.rowCount()):
            self.setRowHeight(row, max(rows.defaultSectionSize(), self.sizeHintForRow(row)))
        height = self.horizontalHeader().sizeHint().height() + rows.length() + 2 * self.frameWidth()
        if self.horizontalScrollBar().maximum() > 0:
            height += self.horizontalScrollBar().sizeHint().height()
        if height != self.minimumHeight():
            self.setMinimumHeight(height)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self.minimumHeight())


class DiskBenchmarkDialog(QDialog):
    """Choose a folder and test size, run the four tests, show speed, IOPS and latency."""

    def __init__(self, parent: Optional[QWidget] = None, folder: str = "") -> None:
        super().__init__(parent)
        self._thread: Optional[BenchmarkThread] = None
        self._stage_index = 0
        self._error = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Disk Benchmark"),
            symbol_name="drive",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        config_card = DialogCardFrame(self)
        form = QFormLayout(config_card)
        form.setContentsMargins(*insets("lg"))
        form.setSpacing(space("sm"))
        self.folder_edit = QLineEdit(folder, config_card)
        self.browse_btn = QPushButton(config_card)
        self.browse_btn.clicked.connect(self._on_browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(self.browse_btn)
        self._folder_label = QLabel(config_card)
        form.addRow(self._folder_label, folder_row)

        self.size_combo = QComboBox(config_card)
        for size in _SIZES_MB:
            self.size_combo.addItem(_size_label(size), size)
        self.size_combo.setCurrentIndex(1)
        self._size_label = QLabel(config_card)
        form.addRow(self._size_label, self.size_combo)

        self.block_combo = QComboBox(config_card)
        for block in _BLOCKS_KB:
            self.block_combo.addItem(f"{block // 1024} MiB" if block >= 1024 else f"{block} KiB", block)
        self.block_combo.setCurrentIndex(1)
        self._block_label = QLabel(config_card)
        form.addRow(self._block_label, self.block_combo)
        layout.addWidget(config_card)

        self.table = _ResultTable(len(TEST_TYPES), 4, self)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        bind_style(self.status_label, "color: {secondary};")
        layout.addWidget(self.status_label)

        layout.addWidget(make_hairline_divider(self))
        self.button_box = QDialogButtonBox(self)
        self.start_btn = self.button_box.addButton("", QDialogButtonBox.ButtonRole.AcceptRole)
        self.start_btn.setDefault(True)
        self.close_btn = self.button_box.addButton(QDialogButtonBox.StandardButton.Close)
        self.start_btn.clicked.connect(self._on_start_stop)
        self.close_btn.clicked.connect(self.reject)
        layout.addWidget(self.button_box)

        self.retranslate_ui()
        self.resize(_DEFAULT_WIDTH, self.sizeHint().height())

    # --- i18n ---------------------------------------------------------------

    def retranslate_ui(self) -> None:
        title = tr("Disk Benchmark")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        self._folder_label.setText(tr("Folder:"))
        self.browse_btn.setText(tr("Browse..."))
        self._size_label.setText(tr("Test size:"))
        self._block_label.setText(tr("Block size:"))
        self.table.setHorizontalHeaderLabels([tr("Test"), tr("Speed"), "IOPS", tr("Latency")])
        for row, name in enumerate(_test_names()[t] for t in TEST_TYPES):
            self.table.setItem(row, 0, QTableWidgetItem(name))
        self.start_btn.setText(tr("Stop") if self.is_running else tr("Start"))
        self.close_btn.setText(tr("Close"))

    # --- state --------------------------------------------------------------

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def _set_running(self, running: bool) -> None:
        for widget in (self.folder_edit, self.browse_btn, self.size_combo, self.block_combo):
            widget.setEnabled(not running)
        self.start_btn.setText(tr("Stop") if running else tr("Start"))

    def _set_status(self, text: str) -> None:
        """Show ``text``, growing the dialog when it wraps onto more lines than fit."""
        self.status_label.setText(text)
        needed = self.layout().totalHeightForWidth(self.width())
        if needed > self.height():
            self.resize(self.width(), needed)

    def _on_browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Select Directory"), self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def _on_start_stop(self) -> None:
        if self._thread is not None:
            self._thread.cancel()
            self.start_btn.setEnabled(False)
            return
        self.start()

    def start(self) -> bool:
        """Validate the folder and start the run; returns False (with a message) when it can't."""
        folder = os.path.expanduser(self.folder_edit.text().strip())
        size_mb = int(self.size_combo.currentData())
        problem = check_target(folder, size_mb)
        if problem == "missing":
            self._set_status(tr("Choose an existing local folder to test."))
            return False
        if problem == "read_only":
            self._set_status(tr("This folder is read-only. Choose a folder you can write to."))
            return False
        if problem == "no_space":
            self._set_status(safe_tr("Not enough free space: the test needs about %s.",
                                     _size_label(size_mb)))
            return False

        for row in range(self.table.rowCount()):
            for col in (1, 2, 3):
                self.table.setItem(row, col, QTableWidgetItem(""))
        self._stage_index = 0
        self._error = ""
        self.progress.setValue(0)
        thread = BenchmarkThread(folder, size_mb, int(self.block_combo.currentData()))
        thread.worker.stage.connect(self._on_stage)
        thread.worker.progress.connect(self._on_progress)
        thread.worker.result_ready.connect(self._on_result)
        thread.failed.connect(self._on_failed)
        thread.finished.connect(self._on_finished)
        self._thread = thread
        self._set_running(True)
        thread.start()
        return True

    # --- worker signals (queued onto the GUI thread) ------------------------

    def _on_stage(self, test_type: str) -> None:
        self._stage_index = TEST_TYPES.index(test_type) if test_type in TEST_TYPES else 0
        self._set_status(safe_tr("Testing: %s", _test_names().get(test_type, test_type)))
        self._on_progress(0)

    def _on_progress(self, percent: int) -> None:
        share = 100 / len(TEST_TYPES)
        self.progress.setValue(int(self._stage_index * share + max(0, min(percent, 100)) * share / 100))

    def _on_result(self, result: BenchmarkResult) -> None:
        if result.errors:
            self._error = result.errors[0]
        if self._thread is not None and self._thread.worker.cancelled:
            return
        if result.test_type not in TEST_TYPES or result.errors:
            return
        row = TEST_TYPES.index(result.test_type)
        speed = f"{result.throughput_mbps:,.1f} MB/s" if result.throughput_mbps else "—"
        iops = f"{result.iops:,.0f}" if result.iops else "—"
        self.table.setItem(row, 1, QTableWidgetItem(speed))
        self.table.setItem(row, 2, QTableWidgetItem(iops))
        self.table.setItem(row, 3, QTableWidgetItem(f"{result.avg_latency_ms:.3f} ms"))

    def _on_failed(self, message: str) -> None:
        self._error = message

    def _on_finished(self) -> None:
        thread, self._thread = self._thread, None
        cancelled = thread is not None and thread.worker.cancelled
        if thread is not None:
            thread.deleteLater()
        self.start_btn.setEnabled(True)
        self._set_running(False)
        if cancelled:
            self._set_status(tr("Benchmark stopped. The test file was removed."))
        elif self._error:
            self._set_status(safe_tr("Benchmark failed: %s", self._error))
        else:
            self.progress.setValue(100)
            self._set_status(tr("Benchmark finished."))

    # --- closing ------------------------------------------------------------

    def _stop_thread(self) -> None:
        thread, self._thread = self._thread, None
        if thread is None:
            return
        thread.cancel()
        for signal in (thread.finished, thread.failed):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass
        for signal in (thread.worker.stage, thread.worker.progress, thread.worker.result_ready):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass
        retire_cancelled_thread(thread, _STOP_WAIT_MS)

    def done(self, result: int) -> None:
        """Every way of closing the dialog (Close, Esc, the title bar) ends here."""
        self._stop_thread()
        super().done(result)
