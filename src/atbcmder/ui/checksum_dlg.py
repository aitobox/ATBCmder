"""
Checksum Calculator and Verifier Dialog (cm_CheckSumCalc, cm_CheckSumVerify / fchecksumcalc.pas).
Computes or verifies MD5, SHA-1, SHA-256, or SHA-512 hashes for selected files.
"""
from __future__ import annotations

import os
import hashlib
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QPlainTextEdit, QProgressBar, QGroupBox, QMessageBox,
    QFileDialog, QDialogButtonBox
)

from ..core.i18n import tr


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
        self.status_label.setText(tr("Hashing: %s") % filename)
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
        if self.worker:
            self.worker.cancel()
            self.worker.wait()
        self.status_label.setText(tr("Hashing cancelled."))
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)

    def _on_save(self) -> None:
        algo = self.algo_combo.currentText().lower()
        filepath, _ = QFileDialog.getSaveFileName(
            self, tr("Save Checksums"), "", tr("Checksum Files (*.%s)") % algo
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
        algo = self.algo_combo.currentText().lower()

        try:
            with open(filename, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except OSError as e:
            QMessageBox.critical(self, tr("Error Reading File"), str(e))
            return
            
        success_count = 0
        failure_count = 0
        log_lines = []
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith(";"):
                continue
                
            # Line format is typically: <hex_hash>  <filename> or <hex_hash> *<filename>
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
                
            expected_hash, rel_filename = parts
            rel_filename = rel_filename.lstrip("*")
            filepath = os.path.join(dirpath, rel_filename)
            
            if not os.path.exists(filepath):
                log_lines.append(f"MISSING: {rel_filename}")
                failure_count += 1
                continue
                
            # Hash target file
            try:
                h = getattr(hashlib, algo)()
                with open(filepath, "rb") as target_f:
                    for chunk in iter(lambda: target_f.read(65536), b""):
                        h.update(chunk)
                computed_hash = h.hexdigest()
                
                if computed_hash == expected_hash.lower():
                    log_lines.append(f"OK: {rel_filename}")
                    success_count += 1
                else:
                    log_lines.append(f"FAILED: {rel_filename} (Checksum mismatch)")
                    failure_count += 1
            except OSError as e:
                log_lines.append(f"ERROR: {rel_filename} ({e})")
                failure_count += 1
                
        self.output_log.setPlainText("\n".join(log_lines))
        self.status_label.setText(
            tr("Verification complete: %d passed, %d failed.") % (success_count, failure_count)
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
