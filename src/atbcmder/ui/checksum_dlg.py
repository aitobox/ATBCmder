"""
Checksum Calculator and Verifier Dialog (cm_CheckSumCalc, cm_CheckSumVerify / fchecksumcalc.pas).
Computes or verifies MD5, SHA-1, SHA-256, or SHA-512 hashes for selected files.
"""
from __future__ import annotations

import os
import hashlib
import zlib
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QPlainTextEdit, QProgressBar, QGroupBox, QMessageBox,
    QFileDialog, QDialogButtonBox
)

from ..core.i18n import safe_tr, tr

# Checksum-file extension -> algorithm name ("crc32" is handled via zlib, not hashlib).
_EXT_ALGORITHMS = {
    ".md5": "md5",
    ".sha1": "sha1",
    ".sha256": "sha256",
    ".sha512": "sha512",
    ".sfv": "crc32",
}


def parse_checksum_file(filename: str, default_algo: str) -> tuple[str, list[tuple[str, str]]]:
    """Parse a checksum list file into ``(algorithm, [(expected_hex, relative_name), ...])``.

    The algorithm is derived from the file extension (falling back to
    *default_algo*). ``.sfv`` files use the ``<name> <crc32>`` layout (hash at the
    END of the line, ``;`` comments); the other formats use ``<hash>  [*]<name>``.
    """
    algo = _EXT_ALGORITHMS.get(os.path.splitext(filename)[1].lower(), default_algo.lower())
    entries: list[tuple[str, str]] = []
    with open(filename, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
            if algo == "crc32":
                parts = line.rsplit(None, 1)
                if len(parts) != 2:
                    continue
                name, expected = parts
            else:
                parts = line.split(None, 1)
                if len(parts) != 2:
                    continue
                expected, name = parts
                name = name.lstrip("*")
            name = name.replace("\\", "/")
            entries.append((expected.strip().lower(), name))
    return algo, entries


class ChecksumVerifyWorker(QThread):
    """Background worker that verifies files listed in a checksum file."""
    progress = Signal(str, int, int)        # current filename, index, total
    finished_verify = Signal(str, int, int)  # log text, passed, failed

    def __init__(self, dirpath: str, algorithm: str, entries: list[tuple[str, str]]) -> None:
        super().__init__()
        self.dirpath = dirpath
        self.algorithm = algorithm.lower()
        self.entries = entries
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _hash(self, path: str) -> str | None:
        if self.algorithm == "crc32":
            crc = 0
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    if self._cancelled:
                        return None
                    crc = zlib.crc32(chunk, crc)
            return f"{crc & 0xFFFFFFFF:08x}"
        h = hashlib.new(self.algorithm)
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                if self._cancelled:
                    return None
                h.update(chunk)
        return h.hexdigest()

    def run(self) -> None:
        log_lines: list[str] = []
        passed = failed = 0
        total = len(self.entries)
        for i, (expected, rel_name) in enumerate(self.entries):
            if self._cancelled:
                break
            self.progress.emit(rel_name, i, total)
            rel_native = rel_name.replace("\\", os.path.sep).replace("/", os.path.sep)
            path = os.path.join(self.dirpath, rel_native)
            if not os.path.isfile(path):
                log_lines.append(f"MISSING: {rel_name}")
                failed += 1
                continue
            try:
                computed = self._hash(path)
            except (OSError, ValueError) as e:
                log_lines.append(f"ERROR: {rel_name} ({e})")
                failed += 1
                continue
            if computed is None:  # cancelled mid-file
                break
            if computed == expected:
                log_lines.append(f"OK: {rel_name}")
                passed += 1
            else:
                log_lines.append(f"FAILED: {rel_name} (Checksum mismatch)")
                failed += 1
        if self._cancelled:
            return
        self.finished_verify.emit("\n".join(log_lines), passed, failed)


class ChecksumWorker(QThread):
    """Background worker for hashing calculation."""
    progress = Signal(str, int, int)  # current filename, index, total
    finished_calc = Signal(str)      # result string (formatted log)

    def __init__(self, filepaths: list[str], algorithm: str) -> None:
        super().__init__()
        self.filepaths = filepaths
        self.algorithm = algorithm
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        lines = []
        total = len(self.filepaths)
        
        for i, filepath in enumerate(self.filepaths):
            if self._cancelled:
                break
                
            filename = os.path.basename(filepath)
            self.progress.emit(filename, i, total)
            
            if os.path.isdir(filepath):
                # Skip directories in checksum
                continue
                
            try:
                h = getattr(hashlib, self.algorithm.lower())()
                with open(filepath, "rb") as f:
                    # Read in 64k chunks
                    for chunk in iter(lambda: f.read(65536), b""):
                        if self._cancelled:
                            break
                        h.update(chunk)
                if self._cancelled:
                    break
                lines.append(f"{h.hexdigest()}  {filename}")
            except OSError as e:
                lines.append(f"ERROR: {filename} ({e})")
                
        if self._cancelled:
            return
        self.finished_calc.emit("\n".join(lines))


class ChecksumDialog(QDialog):
    """
    Checksum calculator and verifier window.
    """
    def __init__(self, filepaths: list[str], verify_mode: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.filepaths = filepaths
        self.verify_mode = verify_mode
        self.setWindowTitle(tr("Checksum Calculator") if not verify_mode else tr("Verify Checksums"))
        self.resize(600, 450)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.worker: ChecksumWorker | None = None

        layout = QVBoxLayout(self)

        # Setup widgets
        self.settings_group = QGroupBox(tr("Settings"), self)
        settings_layout = QHBoxLayout(self.settings_group)

        self.algo_combo = QComboBox(self.settings_group)
        self.algo_combo.addItems(["MD5", "SHA1", "SHA256", "SHA512"])
        self.algo_combo.setCurrentText("SHA256")

        self.label_algo = QLabel(tr("Hash Algorithm:"))
        settings_layout.addWidget(self.label_algo)
        settings_layout.addWidget(self.algo_combo)
        settings_layout.addStretch()

        layout.addWidget(self.settings_group)

        # Log/Output display
        self.output_log = QPlainTextEdit(self)
        self.output_log.setReadOnly(True)
        layout.addWidget(self.output_log)

        # Progress UI
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_label = QLabel(tr("Ready."), self)

        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_label)

        # Action Button Box
        self.btn_layout = QHBoxLayout()
        self.start_btn = QPushButton(tr("Calculate") if not verify_mode else tr("Verify File"), self)
        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn = QPushButton(tr("Stop"), self)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        self.save_btn = QPushButton(tr("Save to File"), self)
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._on_save)

        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_box.rejected.connect(self.reject)

        self.btn_layout.addWidget(self.start_btn)
        self.btn_layout.addWidget(self.stop_btn)
        self.btn_layout.addWidget(self.save_btn)
        self.btn_layout.addStretch()
        self.btn_layout.addWidget(self.btn_box)

        layout.addLayout(self.btn_layout)

    def _on_start(self) -> None:
        if self.verify_mode:
            self._verify_checksum_file()
        else:
            self._calculate_checksums()

    def _calculate_checksums(self) -> None:
        self.output_log.clear()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.save_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        
        self.worker = ChecksumWorker(self.filepaths, self.algo_combo.currentText())
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_calc.connect(self._on_finished)
        self.worker.start()

    def _on_progress(self, filename: str, idx: int, total: int) -> None:
        self.status_label.setText(safe_tr("Hashing: %s", filename))
        if total > 0:
            self.progress_bar.setValue(int((idx / total) * 100))

    def _on_finished(self, log_result: str) -> None:
        self.output_log.setPlainText(log_result)
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.status_label.setText(tr("Hashing completed."))
        if log_result:
            self.save_btn.setEnabled(True)

    def _on_stop(self) -> None:
        if not (self.worker and self.worker.isRunning()):
            return
        self.worker.cancel()
        self.worker.wait()
        self.status_label.setText(tr("Hashing cancelled."))
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)

    def _on_save(self) -> None:
        algo = self.algo_combo.currentText().lower()
        filepath, _ = QFileDialog.getSaveFileName(
            self, tr("Save Checksums"), "", safe_tr("Checksum Files (*.%s)", algo)
        )
        if filepath:
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(self.output_log.toPlainText())
                QMessageBox.information(self, tr("Success"), tr("Checksum file saved successfully."))
            except OSError as e:
                QMessageBox.critical(self, tr("Error Saving File"), str(e))

    def _verify_checksum_file(self) -> None:
        # Prompt user to choose a checksum file
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("Open Checksum File"), "", tr("Checksum Files (*.md5 *.sha1 *.sha256 *.sha512 *.sfv)")
        )
        if not filename:
            return

        self.output_log.clear()
        dirpath = os.path.dirname(filename)

        try:
            algo, entries = parse_checksum_file(filename, self.algo_combo.currentText())
        except OSError as e:
            QMessageBox.critical(self, tr("Error Reading File"), str(e))
            return

        if not entries:
            self.status_label.setText(safe_tr("Verification complete: %d passed, %d failed.", 0, 0))
            return

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.save_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        # Hashing can take minutes for large files: never run it on the GUI thread.
        self.worker = ChecksumVerifyWorker(dirpath, algo, entries)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_verify.connect(self._on_verify_finished)
        self.worker.start()

    def _on_verify_finished(self, log_text: str, passed: int, failed: int) -> None:
        self.output_log.setPlainText(log_text)
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.status_label.setText(
            safe_tr("Verification complete: %d passed, %d failed.", passed, failed)
        )

    def done(self, result: int) -> None:
        self._on_stop()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._on_stop()
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(
            tr("Checksum Calculator") if not self.verify_mode else tr("Verify Checksums")
        )
        self.settings_group.setTitle(tr("Settings"))
        self.label_algo.setText(tr("Hash Algorithm:"))
        self.status_label.setText(tr("Ready."))
        self.start_btn.setText(
            tr("Calculate") if not self.verify_mode else tr("Verify File")
        )
        self.stop_btn.setText(tr("Stop"))
        self.save_btn.setText(tr("Save to File"))
