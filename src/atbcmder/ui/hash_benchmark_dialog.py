"""
Hash Benchmark dialog (cm_Benchmark, DC ``fbenchmark.pas``).

Runs :func:`atbcmder.core.hash_benchmark.run_benchmark` off the GUI thread as soon as it opens
and lists each checksum algorithm's time and speed, fastest first.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHeaderView, QLabel, QProgressBar, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from atbcmder.core import hash_benchmark
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import insets, space
from atbcmder.utils.qt_utils import retire_cancelled_thread
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style

_STOP_WAIT_MS = 3000


class HashBenchmarkThread(QThread):
    progress = Signal(str, int)
    results_ready = Signal(list)

    def __init__(self, data_size: int) -> None:
        super().__init__()
        self._data_size = data_size
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        results = hash_benchmark.run_benchmark(
            data_size=self._data_size,
            on_progress=self.progress.emit,
            is_cancelled=lambda: self.cancelled or self.isInterruptionRequested(),
        )
        if not self.cancelled:
            self.results_ready.emit(results)


class HashBenchmarkDialog(QDialog):
    """Show how fast each checksum algorithm hashes data on this Mac."""

    def __init__(self, parent: Optional[QWidget] = None, data_size: int = hash_benchmark.DATA_SIZE) -> None:
        super().__init__(parent)
        self._data_size = data_size
        self._thread: Optional[HashBenchmarkThread] = None
        self.results: list[hash_benchmark.HashResult] = []
        self.resize(460, 320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Hash Benchmark"),
            symbol_name="lock",
            parent=self,
        )
        self.size_label = self._header_bar.subtitle_label
        layout.addWidget(self._header_bar)

        self.table = QTableWidget(0, 3, self)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)

        prog_card = DialogCardFrame(self)
        prog_layout = QVBoxLayout(prog_card)
        prog_layout.setContentsMargins(*insets("lg", "md"))
        prog_layout.setSpacing(space("xs"))
        self.progress = QProgressBar(prog_card)
        self.progress.setRange(0, 100)
        prog_layout.addWidget(self.progress)
        self.status_label = QLabel(prog_card)
        bind_style(self.status_label, "color: {secondary};")
        prog_layout.addWidget(self.status_label)
        layout.addWidget(prog_card)

        layout.addWidget(make_hairline_divider(self))
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        title = tr("Hash Benchmark")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        self._header_bar.set_subtitle(safe_tr("Benchmark data size: %d MB", self._data_size // (1024 * 1024)))
        self.table.setHorizontalHeaderLabels([tr("Algorithm"), tr("Time (ms)"), tr("Speed (MB/s)")])
        self.button_box.button(QDialogButtonBox.StandardButton.Close).setText(tr("Close"))

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start(self) -> None:
        if self._thread is not None:
            return
        self.results = []
        self.table.setRowCount(0)
        self.progress.setValue(0)
        thread = HashBenchmarkThread(self._data_size)
        thread.progress.connect(self._on_progress)
        thread.results_ready.connect(self._on_results)
        thread.finished.connect(self._on_finished)
        self._thread = thread
        thread.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.start()

    def _on_progress(self, name: str, percent: int) -> None:
        self.progress.setValue(percent)
        if name:
            self.status_label.setText(safe_tr("Testing: %s", name))

    def _on_results(self, results: list) -> None:
        self.results = list(results)
        self.table.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            self.table.setItem(row, 0, QTableWidgetItem(result.name))
            self.table.setItem(row, 1, QTableWidgetItem(f"{result.time_ms:,.0f}"))
            self.table.setItem(row, 2, QTableWidgetItem(f"{result.speed_mbps:,.1f}"))

    def _on_finished(self) -> None:
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.deleteLater()
        self.progress.setValue(100)
        self.status_label.setText(tr("Benchmark finished."))

    def done(self, result: int) -> None:
        """Every way of closing the dialog stops a running benchmark."""
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.cancel()
            for signal in (thread.progress, thread.results_ready, thread.finished):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
            retire_cancelled_thread(thread, _STOP_WAIT_MS)
        super().done(result)
