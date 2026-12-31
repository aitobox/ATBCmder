"""
File Splitter and Combiner Dialog (cm_FileSpliter, cm_FileLinker / fsplitter.pas, flinker.pas).
Splits a large file into smaller chunks, or combines chunks (.001, .002, etc.) back into a single file.
"""
from __future__ import annotations

import math
import os
import stat
import tempfile
import warnings
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QComboBox, QProgressBar, QGroupBox,
    QMessageBox, QFileDialog, QFormLayout, QDialogButtonBox,
    QSpinBox
)

from ..core.i18n import safe_tr, tr
from ..utils.qt_utils import is_thread_running, retire_cancelled_thread
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .in_window_feedback import notify_in_window
from .theme_binding import bind_style

_IO_BLOCK_SIZE: int = 65536


def _disconnect_quietly(signal, slot) -> None:
    if signal is None:
        return
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            signal.disconnect(slot)
        except (RuntimeError, TypeError):
            pass


class SplitWorker(QThread):
    """Background worker for splitting a file."""
    progress = Signal(int)       # percentage (0-100)
    finished_split = Signal(bool, str)  # success, message

    def __init__(self, filepath: str, dest_dir: str, chunk_size: int) -> None:
        super().__init__()
        self.filepath = filepath
        self.dest_dir = dest_dir
        self.chunk_size = chunk_size
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self.requestInterruption()

    def _is_cancelled(self) -> bool:
        return self._cancelled or self.isInterruptionRequested()

    @staticmethod
    def _cleanup_artifacts(tmp_path: str | None, created_parts: list[str]) -> None:
        for path in ([tmp_path] if tmp_path else []) + created_parts:
            try:
                os.unlink(path)
            except OSError:  # best-effort cleanup; the operation's own result is already reported
                pass

    def run(self) -> None:
        created_parts: list[str] = []
        active_tmp_path: str | None = None
        try:
            if self._is_cancelled():
                self.finished_split.emit(False, tr("Cancelled."))
                return

            if isinstance(self.chunk_size, bool) or not isinstance(self.chunk_size, int) or self.chunk_size <= 0:
                raise ValueError("chunk_size must be positive")

            st = os.stat(self.filepath)
            if not stat.S_ISREG(st.st_mode):
                self.finished_split.emit(
                    False,
                    safe_tr("Skipped special file '%s': not a regular file", self.filepath),
                )
                return

            dest_dir = self.dest_dir or "."
            os.makedirs(dest_dir, exist_ok=True)

            total_size = st.st_size
            if total_size == 0:
                self.progress.emit(100)
                self.finished_split.emit(
                    True, safe_tr("Successfully split into %d parts.", 0)
                )
                return

            filename = os.path.basename(self.filepath)
            part_num = 1
            bytes_written = 0
            last_pct = -1

            with open(self.filepath, "rb") as src:
                while bytes_written < total_size:
                    if self._is_cancelled():
                        break

                    part_name = f"{filename}.{part_num:03d}"
                    part_path = os.path.join(dest_dir, part_name)
                    target_part_bytes = min(self.chunk_size, total_size - bytes_written)
                    part_written = 0

                    tmp_fd, tmp_path = tempfile.mkstemp(
                        prefix=".atb_split_", dir=dest_dir
                    )
                    active_tmp_path = tmp_path
                    eof_reached = False

                    try:
                        dest_file = os.fdopen(tmp_fd, "wb")
                    except BaseException:
                        os.close(tmp_fd)
                        raise

                    with dest_file as dest:
                        while part_written < target_part_bytes:
                            if self._is_cancelled():
                                break
                            to_read = min(
                                _IO_BLOCK_SIZE, target_part_bytes - part_written
                            )
                            chunk = src.read(to_read)
                            if not chunk:
                                eof_reached = True
                                break
                            dest.write(chunk)
                            chunk_len = len(chunk)
                            part_written += chunk_len
                            bytes_written += chunk_len

                            pct = min(100, int((bytes_written / total_size) * 100))
                            if pct > last_pct:
                                last_pct = pct
                                self.progress.emit(pct)

                    if self._is_cancelled():
                        break

                    if part_written == 0:
                        os.unlink(tmp_path)
                        active_tmp_path = None
                        break

                    mode = 0o644
                    try:
                        mode = stat.S_IMODE(os.stat(part_path).st_mode)
                    except OSError:  # Keep the default 0o644 mode.
                        pass
                    try:
                        os.chmod(tmp_path, mode)
                    except OSError:  # metadata/preallocation is best-effort; the data itself was written
                        pass

                    os.replace(tmp_path, part_path)
                    active_tmp_path = None
                    created_parts.append(part_path)
                    part_num += 1

                    if eof_reached:
                        break

            if self._is_cancelled():
                self._cleanup_artifacts(active_tmp_path, created_parts)
                active_tmp_path = None
                self.finished_split.emit(False, tr("Cancelled."))
            else:
                self.finished_split.emit(
                    True, safe_tr("Successfully split into %d parts.", len(created_parts))
                )
        except Exception as e:
            self._cleanup_artifacts(active_tmp_path, created_parts)
            self.finished_split.emit(False, str(e))


class CombineWorker(QThread):
    """Background worker for combining file chunks."""
    progress = Signal(int)
    finished_combine = Signal(bool, str)

    def __init__(self, first_part_path: str, dest_filepath: str) -> None:
        super().__init__()
        self.first_part_path = first_part_path
        self.dest_filepath = dest_filepath
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            # First part path must end with .001
            base_path, ext = os.path.splitext(self.first_part_path)
            if ext != ".001":
                self.finished_combine.emit(
                    False, tr("First split file must end with .001 extension.")
                )
                return
                
            # Count total parts
            part_num = 1
            parts = []
            while True:
                part_path = f"{base_path}.{part_num:03d}"
                if os.path.exists(part_path):
                    parts.append(part_path)
                    part_num += 1
                else:
                    break
                    
            if not parts:
                self.finished_combine.emit(False, tr("No matching split parts found."))
                return
                
            total_parts = len(parts)

            # Never let the destination overlap with an input part: opening it
            # for writing would truncate the very data we are about to read.
            dest_abs = os.path.abspath(self.dest_filepath)
            for part_path in parts:
                try:
                    same = os.path.exists(self.dest_filepath) and os.path.samefile(part_path, self.dest_filepath)
                except OSError:
                    same = False
                if same or os.path.abspath(part_path) == dest_abs:
                    self.finished_combine.emit(
                        False,
                        safe_tr("The output file must not be one of the split parts: %s", part_path),
                    )
                    return

            # Write to a temporary sibling file and atomically replace the target
            # only on success, so cancel/error never destroys an existing file.
            dest_dir = os.path.dirname(dest_abs) or "."
            tmp_fd, tmp_path = tempfile.mkstemp(prefix=".atb_combine_", dir=dest_dir)
            completed = False
            try:
                with os.fdopen(tmp_fd, "wb") as dest:
                    for idx, part_path in enumerate(parts):
                        if self._cancelled:
                            break

                        with open(part_path, "rb") as src:
                            # Copy in chunks of 64k
                            for chunk in iter(lambda: src.read(65536), b""):
                                if self._cancelled:
                                    break
                                dest.write(chunk)

                        self.progress.emit(int(((idx + 1) / total_parts) * 100))

                if not self._cancelled:
                    if os.path.exists(dest_abs):
                        try:
                            os.chmod(tmp_path, os.stat(dest_abs).st_mode & 0o777)
                        except OSError:  # metadata/preallocation is best-effort; the data itself was written
                            pass
                    else:
                        # mkstemp creates 0600; honour the user's umask for new files
                        umask = os.umask(0)
                        os.umask(umask)
                        try:
                            os.chmod(tmp_path, 0o666 & ~umask)
                        except OSError:  # metadata/preallocation is best-effort; the data itself was written
                            pass
                    os.replace(tmp_path, dest_abs)
                    completed = True
            finally:
                if not completed and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                    
            if self._cancelled:
                self.finished_combine.emit(False, tr("Cancelled."))
            else:
                self.finished_combine.emit(True, tr("Successfully combined parts."))
        except Exception as e:
            self.finished_combine.emit(False, str(e))


class SplitLinkDialog(QDialog):
    """
    Dialog combining Split File and Link Files functionality.
    """
    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self.setWindowTitle(tr("Split / Combine Files"))
        self.resize(500, 360)
        self.split_worker: SplitWorker | None = None
        self.combine_worker: CombineWorker | None = None
        self._stopping_workers: list[QThread] = []
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Split / Combine Files"),
            symbol_name="equal",
            parent=self,
        )
        layout.addWidget(self._header_bar)
        
        # Operation Selector Group
        self.op_group = QGroupBox(tr("Operation"), self)
        op_layout = QHBoxLayout(self.op_group)
        self.radio_split = QRadioButton(tr("Split File"), self.op_group)
        self.radio_combine = QRadioButton(tr("Combine Files"), self.op_group)
        self.radio_split.setChecked(True)
        
        op_layout.addWidget(self.radio_split)
        op_layout.addWidget(self.radio_combine)
        layout.addWidget(self.op_group)
        
        # Input/Output fields
        self.io_group = QGroupBox(tr("Files"), self)
        io_form = QFormLayout(self.io_group)
        
        self.input_input = QLineEdit(filepath, self.io_group)
        self.input_btn = QPushButton("...", self.io_group)
        self.input_btn.clicked.connect(self._browse_input)
        input_layout = QHBoxLayout()
        input_layout.addWidget(self.input_input)
        input_layout.addWidget(self.input_btn)
        self.label_input = QLabel(tr("Input File:"))
        io_form.addRow(self.label_input, input_layout)
        
        self.output_input = QLineEdit(os.path.dirname(filepath), self.io_group)
        self.output_btn = QPushButton("...", self.io_group)
        self.output_btn.clicked.connect(self._browse_output)
        output_layout = QHBoxLayout()
        output_layout.addWidget(self.output_input)
        output_layout.addWidget(self.output_btn)
        self.label_output = QLabel(tr("Output Destination:"))
        io_form.addRow(self.label_output, output_layout)
        
        layout.addWidget(self.io_group)
        
        # Split Settings Group (only visible when Split File is checked)
        self.settings_group = QGroupBox(tr("Split Settings"), self)
        settings_form = QFormLayout(self.settings_group)
        
        self.size_preset = QComboBox(self.settings_group)
        self._size_preset_items = [
            tr("1.44 MB (Floppy)"),
            tr("100 MB (ZIP Drive)"),
            tr("650 MB (CD)"),
            tr("700 MB (CD)"),
            tr("4.7 GB (DVD)"),
            tr("Custom Size..."),
        ]
        self.size_preset.addItems(self._size_preset_items)
        self.size_preset.currentIndexChanged.connect(self._on_preset_changed)
        self.label_chunk_preset = QLabel(tr("Chunk Size Preset:"))
        settings_form.addRow(self.label_chunk_preset, self.size_preset)
        
        self.custom_size = QSpinBox(self.settings_group)
        self.custom_size.setRange(1, 999999)
        self.custom_size.setValue(100)
        self.custom_size.setSuffix(" " + tr("MB"))
        self.custom_size.setEnabled(False)
        self.label_custom_size = QLabel(tr("Custom Size:"))
        settings_form.addRow(self.label_custom_size, self.custom_size)
        
        layout.addWidget(self.settings_group)
        
        # Progress and Control
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_label = QLabel(tr("Ready."), self)
        bind_style(self.status_label, "color: {secondary};")
        
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_label)
        layout.addWidget(make_hairline_divider(self))
        
        # Action Buttons
        self.btn_layout = QHBoxLayout()
        self.start_btn = QPushButton(tr("Start"), self)
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn = QPushButton(tr("Stop"), self)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        
        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_box.rejected.connect(self.reject)
        
        self.btn_layout.addWidget(self.start_btn)
        self.btn_layout.addWidget(self.stop_btn)
        self.btn_layout.addStretch()
        self.btn_layout.addWidget(self.btn_box)
        
        layout.addLayout(self.btn_layout)
        
        # Wire toggles
        self.radio_split.toggled.connect(self._on_operation_toggled)

    def _browse_input(self) -> None:
        file_filter = tr("All Files (*)")
        if self.radio_combine.isChecked():
            file_filter = tr("First Split File (*.001)")
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("Select Input File"), self.input_input.text(), file_filter
        )
        if filename:
            self.input_input.setText(filename)
            self.output_input.setText(os.path.dirname(filename))

    def _browse_output(self) -> None:
        if self.radio_split.isChecked():
            path = QFileDialog.getExistingDirectory(
                self, tr("Select Output Directory"), self.output_input.text()
            )
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, tr("Select Combined Destination"), self.output_input.text()
            )
        if path:
            self.output_input.setText(path)

    def _on_operation_toggled(self, checked: bool) -> None:
        self.settings_group.setVisible(checked)
        if checked:
            self.output_input.setText(os.path.dirname(self.input_input.text()))
        else:
            # For combine mode, prefill combined filename guess (strip .001)
            guess = self.input_input.text()
            if guess.endswith(".001"):
                guess = guess[:-4]
            self.output_input.setText(guess)

    def _on_preset_changed(self, index: int) -> None:
        is_custom = index == 5
        self.custom_size.setEnabled(is_custom)

    def _get_chunk_bytes(self) -> int:
        preset_index = self.size_preset.currentIndex()
        presets = [
            1.44 * 1024 * 1024,
            100 * 1024 * 1024,
            650 * 1024 * 1024,
            700 * 1024 * 1024,
            4.7 * 1024 * 1024 * 1024,
        ]
        if preset_index < len(presets):
            return int(presets[preset_index])
        return self.custom_size.value() * 1024 * 1024

    @staticmethod
    def _find_existing_split_part(
        input_file: str, output_dest: str, chunk_size: int
    ) -> str | None:
        """Return lowest-numbered existing split part path matching input_file, if any."""
        if not input_file or not output_dest or chunk_size <= 0:
            return None
        try:
            st = os.stat(input_file)
        except OSError:  # Missing input: no existing parts to report.
            return None
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0:
            return None
        if not os.path.isdir(output_dest):
            return None

        expected_parts = math.ceil(st.st_size / chunk_size)
        filename = os.path.basename(input_file)
        prefix = f"{filename}."
        prefix_lower = prefix.lower()
        try:
            entries = os.listdir(output_dest)
        except OSError:  # Unlistable output dir: no existing parts to report.
            return None

        lowest_num: int | None = None
        lowest_name: str | None = None
        for name in entries:
            if not name.lower().startswith(prefix_lower):
                continue
            suffix = name[len(prefix):]
            if len(suffix) < 3 or not (suffix.isascii() and suffix.isdecimal()):
                continue
            part_num = int(suffix)
            if not (1 <= part_num <= expected_parts):
                continue
            candidate_name = f"{filename}.{part_num:03d}"
            if len(suffix) != len(f"{part_num:03d}"):
                continue
            if name == candidate_name or os.path.exists(
                os.path.join(output_dest, candidate_name)
            ):
                if lowest_num is None or part_num < lowest_num:
                    lowest_num = part_num
                    lowest_name = candidate_name

        if lowest_name is not None:
            return os.path.join(output_dest, lowest_name)
        return None

    @staticmethod
    def _worker_running(worker) -> bool:
        if worker is None:
            return False
        if isinstance(worker, QThread):
            return is_thread_running(worker)
        return bool(hasattr(worker, "isRunning") and worker.isRunning())

    def _retire_workers(self, on_finished=None) -> bool:
        still_running = False
        for attr, sig_name in (
            ("split_worker", "finished_split"),
            ("combine_worker", "finished_combine"),
        ):
            worker = getattr(self, attr)
            if worker is None:
                continue
            setattr(self, attr, None)
            _disconnect_quietly(getattr(worker, "progress", None), self.progress_bar.setValue)
            _disconnect_quietly(getattr(worker, sig_name, None), self._on_worker_finished)
            if self._worker_running(worker):
                if hasattr(worker, "cancel"):
                    worker.cancel()
                if retire_cancelled_thread(worker, 1000, on_finished):
                    self._stopping_workers.append(worker)
                    still_running = True
            else:
                retire_cancelled_thread(worker, 1000)
        return still_running

    def _on_stopped_worker_finished(self) -> None:
        self._stopping_workers = [
            w for w in self._stopping_workers if self._worker_running(w)
        ]
        if self._stopping_workers:
            return
        self.start_btn.setEnabled(True)
        self.status_label.setText(tr("Operation stopped by user."))

    def _on_start(self) -> None:
        self._stopping_workers = [
            w for w in self._stopping_workers if self._worker_running(w)
        ]
        if self._stopping_workers:
            return

        input_file = self.input_input.text()
        output_dest = self.output_input.text()
        is_split = self.radio_split.isChecked()
        chunk_size = self._get_chunk_bytes() if is_split else 0

        existing_target: str | None = None
        if is_split:
            existing_target = self._find_existing_split_part(
                input_file, output_dest, chunk_size
            )
        elif os.path.exists(output_dest):
            existing_target = output_dest

        if existing_target is not None:
            answer = QMessageBox.question(
                self,
                tr("Overwrite File"),
                safe_tr("'%s' already exists. Overwrite it?", existing_target),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.start_btn.setEnabled(True)
                self.stop_btn.setEnabled(False)
                self.progress_bar.setVisible(False)
                return

        self._retire_workers(on_finished=None)

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)

        if is_split:
            self.status_label.setText(tr("Splitting file..."))
            self.split_worker = SplitWorker(input_file, output_dest, chunk_size)
            self.split_worker.progress.connect(self.progress_bar.setValue)
            self.split_worker.finished_split.connect(self._on_worker_finished)
            self.split_worker.start()
        else:
            self.status_label.setText(tr("Combining files..."))
            self.combine_worker = CombineWorker(input_file, output_dest)
            self.combine_worker.progress.connect(self.progress_bar.setValue)
            self.combine_worker.finished_combine.connect(self._on_worker_finished)
            self.combine_worker.start()

    def _on_worker_finished(self, success: bool, message: str) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        
        if success:
            notify_in_window(self.parentWidget() or self, message)
            self.accept()
        else:
            if message not in (tr("Cancelled."), tr("Operation stopped by user.")):
                QMessageBox.critical(self, tr("Failed"), message)
                self.status_label.setText(tr("Operation failed."))
            else:
                self.status_label.setText(message)

    def _on_stop(self) -> None:
        still_running = self._retire_workers(on_finished=self._on_stopped_worker_finished)
        self.start_btn.setEnabled(not still_running)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        if still_running:
            self.status_label.setText(tr("Stopping..."))
        else:
            self.status_label.setText(tr("Operation stopped by user."))

    def reject(self) -> None:
        self._retire_workers(on_finished=None)
        super().reject()

    def closeEvent(self, event) -> None:
        self._retire_workers(on_finished=None)
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        title = tr("Split / Combine Files")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        self.op_group.setTitle(tr("Operation"))
        self.radio_split.setText(tr("Split File"))
        self.custom_size.setSuffix(" " + tr("MB"))
        self.radio_combine.setText(tr("Combine Files"))
        self.io_group.setTitle(tr("Files"))
        self.label_input.setText(tr("Input File:"))
        self.label_output.setText(tr("Output Destination:"))
        self.settings_group.setTitle(tr("Split Settings"))
        new_items = [
            tr("1.44 MB (Floppy)"),
            tr("100 MB (ZIP Drive)"),
            tr("650 MB (CD)"),
            tr("700 MB (CD)"),
            tr("4.7 GB (DVD)"),
            tr("Custom Size..."),
        ]
        self._size_preset_items = new_items
        prev = self.size_preset.currentIndex()
        self.size_preset.clear()
        self.size_preset.addItems(new_items)
        if 0 <= prev < len(new_items):
            self.size_preset.setCurrentIndex(prev)
        self.label_chunk_preset.setText(tr("Chunk Size Preset:"))
        self.label_custom_size.setText(tr("Custom Size:"))
        self.status_label.setText(tr("Ready."))
        self.start_btn.setText(tr("Start"))
        self.stop_btn.setText(tr("Stop"))
