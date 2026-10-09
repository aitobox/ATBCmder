"""
Archive Dialog (cm_PackFiles, cm_ExtractFiles / fpackdlg.pas, fextractdlg.pas).
Supports packaging selected files to ZIP/TAR formats and extracting them in background threads.
"""
from __future__ import annotations

import os
import zipfile
import tarfile
from PySide6.QtCore import Qt, QThread, Signal, QMutex, QWaitCondition
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QProgressBar, QGroupBox, QMessageBox,
    QFileDialog, QDialogButtonBox, QFormLayout, QListWidget
)

from ..core.i18n import tr
from atbcmder.core.archive_drivers import get_driver, is_7z_supported
from atbcmder.core.operation_log import LogCategory, LogStatus, log_operation


# Compression-level combo labels (user-visible). Order matches self.level_combo indices.
_LEVEL_LABELS = ["Normal (Deflated)", "Store", "Fast", "Maximum"]

class PackWorker(QThread):
    """Background worker for archiving files."""
    progress = Signal(str, int, int)  # current file, index, total
    finished_pack = Signal(bool, str)

    def __init__(self, sources: list[str], dest_archive: str, compression_level: int = -1, password: str = None) -> None:
        super().__init__()
        self.sources = sources
        self.dest_archive = dest_archive
        self.compression_level = compression_level
        self.password = password
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            total = len(self.sources)
            driver_cls = get_driver(self.dest_archive)
            driver = driver_cls(self.dest_archive, "w", self.compression_level, password=self.password)
            
            try:
                for idx, src in enumerate(self.sources):
                    if self._cancelled: break
                    self.progress.emit(os.path.basename(src), idx, total)
                    if os.path.isdir(src) and not os.path.islink(src):
                        for root, dirs, files in os.walk(src):
                            if self._cancelled: break
                            symlink_dirs = []
                            for d in list(dirs):
                                d_path = os.path.join(root, d)
                                if os.path.islink(d_path):
                                    dirs.remove(d)
                                    symlink_dirs.append(d)

                            if not dirs and not files and not symlink_dirs:
                                rel_path = os.path.relpath(root, os.path.dirname(src)).replace('\\', '/')
                                if not rel_path.endswith('/'):
                                    rel_path += '/'
                                try:
                                    driver.add_file(root, rel_path)
                                except Exception as e:
                                    log_operation(
                                        f"Pack empty dir warning {root}: {e}",
                                        [LogCategory.PACK_UNPACK],
                                        LogStatus.ERROR,
                                    )

                            for sd in symlink_dirs:
                                if self._cancelled: break
                                full_path = os.path.join(root, sd)
                                rel_path = os.path.relpath(full_path, os.path.dirname(src))
                                try:
                                    driver.add_file(full_path, rel_path)
                                except Exception as e:
                                    log_operation(
                                        f"Pack symlink warning {full_path}: {e}",
                                        [LogCategory.PACK_UNPACK],
                                        LogStatus.ERROR,
                                    )

                            for file in files:
                                if self._cancelled: break
                                full_path = os.path.join(root, file)
                                rel_path = os.path.relpath(full_path, os.path.dirname(src))
                                try:
                                    driver.add_file(full_path, rel_path)
                                except (FileNotFoundError, PermissionError) as e:
                                    log_operation(
                                        f"Pack file warning {full_path}: {e}",
                                        [LogCategory.PACK_UNPACK],
                                        LogStatus.ERROR,
                                    )
                    else:
                        driver.add_file(src, os.path.basename(src))
            finally:
                driver.close()
                
            if self._cancelled:
                self.finished_pack.emit(False, tr("Cancelled."))
            else:
                log_operation(
                    f"Pack to file {self.dest_archive}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.SUCCESS,
                )
                self.finished_pack.emit(True, tr("Successfully created archive: %s") % os.path.basename(self.dest_archive))
        except Exception as e:
            log_operation(
                f"Pack to file {self.dest_archive}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            self.finished_pack.emit(False, str(e))


class ExtractWorker(QThread):
    """Background worker for extracting archives."""
    progress = Signal(str, int, int)
    finished_extract = Signal(bool, str)
    conflict_detected = Signal(str)

    def __init__(self, archive_path: str, dest_dir: str, password: str = None, overwrite_by_default: bool = False) -> None:
        super().__init__()
        self.archive_path = archive_path
        self.dest_dir = dest_dir
        self.password = password
        self.overwrite_by_default = overwrite_by_default
        self._cancelled = False
        self._mutex = QMutex()
        self._cond = QWaitCondition()
        self._conflict_resolution = -1 # -1: unset, 0: overwrite, 1: skip, 2: overwrite all, 3: skip all, 4: cancel

    def cancel(self) -> None:
        self._cancelled = True
        self.resolve_conflict(4) # Wake up if blocked

    def resolve_conflict(self, resolution: int) -> None:
        self._mutex.lock()
        self._conflict_resolution = resolution
        self._cond.wakeAll()
        self._mutex.unlock()

    def run(self) -> None:
        try:
            driver_cls = get_driver(self.archive_path)
            driver = driver_cls(self.archive_path, "r", password=self.password)
            
            try:
                members = driver.get_members()
                total = len(members)
                
                skip_all = False
                overwrite_all = self.overwrite_by_default
                
                approved_members = []
                for idx, member in enumerate(members):
                    if self._cancelled: break
                    
                    name = os.path.relpath(os.path.normpath(os.path.join('/', member.name)), '/')
                    self.progress.emit(name, idx, total)
                    
                    dest_path = os.path.join(self.dest_dir, name)
                    if os.path.exists(dest_path) and not os.path.isdir(dest_path):
                        if skip_all: continue
                        if not overwrite_all:
                            self._mutex.lock()
                            self._conflict_resolution = -1
                            self._mutex.unlock()
                            
                            self.conflict_detected.emit(name)
                            
                            self._mutex.lock()
                            if self._conflict_resolution == -1:
                                self._cond.wait(self._mutex)
                            res = self._conflict_resolution
                            self._mutex.unlock()
                            
                            if res == 4: # Cancel
                                self._cancelled = True
                                break
                            elif res == 1: # Skip
                                continue
                            elif res == 3: # Skip All
                                skip_all = True
                                continue
                            elif res == 2: # Overwrite All
                                overwrite_all = True
                    
                    approved_members.append(member)
                    
                if not self._cancelled and approved_members:
                    driver.extract_members(approved_members, self.dest_dir)
            finally:
                driver.close()
                
            if self._cancelled:
                self.finished_extract.emit(False, tr("Cancelled."))
            else:
                log_operation(
                    f"Extract file {self.archive_path} -> {self.dest_dir}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.SUCCESS,
                )
                self.finished_extract.emit(True, tr("Extraction completed successfully."))
        except Exception as e:
            log_operation(
                f"Extract file {self.archive_path} -> {self.dest_dir}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            self.finished_extract.emit(False, str(e))


class PreviewWorker(QThread):
    preview_loaded = Signal(list)
    preview_failed = Signal(str)

    def __init__(self, archive_path: str) -> None:
        super().__init__()
        self.archive_path = archive_path

    def run(self) -> None:
        try:
            from atbcmder.core.archive_drivers import get_driver
            driver_cls = get_driver(self.archive_path)
            driver = driver_cls(self.archive_path, "r")
            members = [m.name for m in driver.get_members()]
            driver.close()
            self.preview_loaded.emit(members)
        except Exception as e:
            self.preview_failed.emit(str(e))


class ArchiveDialog(QDialog):
    """
    Archive Pack/Extract Dialog mimicking fpackdlg.pas/fextractdlg.pas.
    """
    def __init__(self, sources: list[str], dest_dir: str, extract_mode: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.sources = sources
        self.dest_dir = dest_dir
        self.extract_mode = extract_mode
        self.setWindowTitle(tr("Extract Files") if extract_mode else tr("Pack Files"))
        self.resize(500, 280)
        self.worker = None

        layout = QVBoxLayout(self)

        # IO layout
        self.io_group = QGroupBox(tr("Archive Parameters"), self)
        io_form = QFormLayout(self.io_group)

        self.archive_input = QLineEdit(self)
        self.archive_btn = QPushButton("...", self)
        self.archive_btn.clicked.connect(self._browse_archive)

        archive_layout = QHBoxLayout()
        archive_layout.addWidget(self.archive_input)
        archive_layout.addWidget(self.archive_btn)

        if extract_mode:
            self.archive_input.setText(sources[0] if sources else "")
            self.label_archive_extract = QLabel(tr("Archive to extract:"))
            io_form.addRow(self.label_archive_extract, archive_layout)

            self.dest_input = QLineEdit(dest_dir, self)
            self.dest_btn = QPushButton("...", self)
            self.dest_btn.clicked.connect(self._browse_dest)
            dest_layout = QHBoxLayout()
            dest_layout.addWidget(self.dest_input)
            dest_layout.addWidget(self.dest_btn)
            self.label_extract_to = QLabel(tr("Extract to directory:"))
            io_form.addRow(self.label_extract_to, dest_layout)

            self.preview_list = QListWidget(self)
            self.label_preview = QLabel(tr("Preview Contents:"))
            io_form.addRow(self.label_preview, self.preview_list)
            
            self.password_input = QLineEdit(self)
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.password_input.setPlaceholderText(tr("Optional (ZIP only)"))
            self.label_password = QLabel(tr("Password:"))
            io_form.addRow(self.label_password, self.password_input)
            
            self._load_preview(sources[0] if sources else "")
        else:
            from atbcmder.core.config import Config
            cfg = Config()
            default_fmt = cfg.get("packer", "default_format", default="zip").lower()
            default_lvl = int(cfg.get("packer", "compression_level", default=cfg.get("packer", "default_level", default=5)))

            fmt_map = {
                "zip": ("ZIP", ".zip"),
                "tar": ("TAR", ".tar"),
                "tar.gz": ("TAR.GZ", ".tar.gz"),
                "tgz": ("TAR.GZ", ".tar.gz"),
                "tar.bz2": ("TAR.BZ2", ".tar.bz2"),
                "tbz2": ("TAR.BZ2", ".tar.bz2"),
                "tar.xz": ("TAR.XZ", ".tar.xz"),
                "txz": ("TAR.XZ", ".tar.xz"),
                "7z": ("7Z", ".7z"),
            }
            fmt_label, ext = fmt_map.get(default_fmt, ("ZIP", ".zip"))
            if fmt_label == "7Z" and not is_7z_supported():
                fmt_label, ext = ("ZIP", ".zip")

            default_name = os.path.basename(sources[0]) if sources else "archive"
            default_archive = os.path.join(dest_dir, f"{default_name}{ext}")
            self.archive_input.setText(default_archive)
            self.label_create_archive = QLabel(tr("Create archive file:"))
            io_form.addRow(self.label_create_archive, archive_layout)

            self.format_combo = QComboBox(self)
            formats = ["ZIP", "TAR", "TAR.GZ", "TAR.BZ2", "TAR.XZ"]
            if is_7z_supported(): formats.append("7Z")
            self.format_combo.addItems(formats)
            fmt_idx = self.format_combo.findText(fmt_label)
            if fmt_idx >= 0:
                self.format_combo.setCurrentIndex(fmt_idx)
            self.format_combo.currentIndexChanged.connect(self._on_format_changed)
            self.label_format = QLabel(tr("Archive Format:"))
            io_form.addRow(self.label_format, self.format_combo)

            self.level_combo = QComboBox(self)
            # Translate each level label explicitly so the extractor picks
            # them up as constant msgids.
            self.level_combo.addItems([
                tr("Normal (Deflated)"),
                tr("Store"),
                tr("Fast"),
                tr("Maximum"),
            ])
            # Map default_lvl (0=Store, 1-3=Fast, 4-7=Normal, 8-9=Maximum)
            if default_lvl == 0:
                lvl_idx = 1
            elif 1 <= default_lvl <= 3:
                lvl_idx = 2
            elif default_lvl >= 8:
                lvl_idx = 3
            else:
                lvl_idx = 0
            self.level_combo.setCurrentIndex(lvl_idx)
            self.label_level = QLabel(tr("Compression Level:"))
            io_form.addRow(self.label_level, self.level_combo)

            self.password_input = QLineEdit(self)
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.password_input.setPlaceholderText(tr("Optional (ZIP only)"))
            self.label_password = QLabel(tr("Password:"))
            io_form.addRow(self.label_password, self.password_input)

        layout.addWidget(self.io_group)

        # Progress and controls
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(False)
        self.status_lbl = QLabel(tr("Ready."), self)

        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_lbl)

        # Button box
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

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.start_btn, "dlg_archive_start")

        layout.addLayout(self.btn_layout)

        self.start_btn.setFocus()

    def _browse_archive(self) -> None:
        if self.extract_mode:
            filename, _ = QFileDialog.getOpenFileName(self, tr("Select Archive"), self.archive_input.text(), tr("Archives (*.zip *.tar *.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.txz *.7z)"))
        else:
            filename, _ = QFileDialog.getSaveFileName(self, tr("Save Archive"), self.archive_input.text(), tr("All Files (*)"))
        if filename:
            self.archive_input.setText(filename)
            if self.extract_mode:
                self._load_preview(filename)

    def _load_preview(self, archive_path: str) -> None:
        self.preview_list.clear()
        if not archive_path or not os.path.exists(archive_path): return
        self.preview_worker = PreviewWorker(archive_path)
        self.preview_worker.preview_loaded.connect(self._on_preview_loaded)
        self.preview_worker.preview_failed.connect(self._on_preview_failed)
        self.preview_worker.start()

    def _on_preview_loaded(self, members: list[str]) -> None:
        for name in members:
            self.preview_list.addItem(name)

    def _on_preview_failed(self, error: str) -> None:
        self.preview_list.addItem(tr("Cannot preview: %s") % error)

    def _browse_dest(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Destination Directory"), self.dest_input.text())
        if path:
            self.dest_input.setText(path)

    def _on_format_changed(self, index: int) -> None:
        current_path = self.archive_input.text()
        base = current_path
        for ext in [".zip", ".tar.gz", ".tar.bz2", ".tar.xz", ".tar", ".7z"]:
            if base.endswith(ext):
                base = base[:-len(ext)]
                break
            
        fmt = self.format_combo.currentText()
        ext_map = {"ZIP": ".zip", "TAR": ".tar", "TAR.GZ": ".tar.gz", "TAR.BZ2": ".tar.bz2", "TAR.XZ": ".tar.xz", "7Z": ".7z"}
        self.archive_input.setText(f"{base}{ext_map.get(fmt, '.zip')}")
        if not self.extract_mode and hasattr(self, 'password_input'):
            self.password_input.setEnabled(fmt == "ZIP")

    def _on_start(self) -> None:
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        
        if self.extract_mode:
            pwd = self.password_input.text()
            if pwd == "": pwd = None
            self.status_lbl.setText(tr("Extracting archive..."))
            from atbcmder.core.config import Config
            overwrite_default = bool(Config().get("packer", "extract_overwrite", default=Config().get("packer", "overwrite_on_extract", default=False)))
            self.worker = ExtractWorker(
                self.archive_input.text(),
                self.dest_input.text(),
                password=pwd,
                overwrite_by_default=overwrite_default,
            )
            self.worker.conflict_detected.connect(self._on_conflict_detected)
            self.worker.progress.connect(self._on_progress)
            self.worker.finished_extract.connect(self._on_worker_finished)
        else:
            self.status_lbl.setText(tr("Packing files..."))
            lvl = self.level_combo.currentIndex() # 0: Normal, 1: Store, 2: Fast, 3: Max
            comp_level = -1
            if lvl == 1: comp_level = 0
            elif lvl == 2: comp_level = 1
            elif lvl == 3: comp_level = 9
            
            pwd = self.password_input.text() if self.format_combo.currentText() == "ZIP" else None
            if pwd == "": pwd = None
            
            self.worker = PackWorker(self.sources, self.archive_input.text(), comp_level, password=pwd)
            self.worker.progress.connect(self._on_progress)
            self.worker.finished_pack.connect(self._on_worker_finished)
            
        self.worker.start()

    def _on_conflict_detected(self, filename: str) -> None:
        msg = QMessageBox(self)
        msg.setWindowTitle(tr("File Conflict"))
        msg.setText(tr("File already exists: %s") % filename)
        msg.setInformativeText(tr("What would you like to do?"))

        btn_overwrite = msg.addButton(tr("Overwrite"), QMessageBox.ButtonRole.AcceptRole)
        btn_skip = msg.addButton(tr("Skip"), QMessageBox.ButtonRole.RejectRole)
        btn_overwrite_all = msg.addButton(tr("Overwrite All"), QMessageBox.ButtonRole.AcceptRole)
        btn_skip_all = msg.addButton(tr("Skip All"), QMessageBox.ButtonRole.RejectRole)
        btn_cancel = msg.addButton(tr("Cancel"), QMessageBox.ButtonRole.DestructiveRole)
        
        msg.exec()
        
        clicked = msg.clickedButton()
        if clicked == btn_overwrite:
            self.worker.resolve_conflict(0)
        elif clicked == btn_skip:
            self.worker.resolve_conflict(1)
        elif clicked == btn_overwrite_all:
            self.worker.resolve_conflict(2)
        elif clicked == btn_skip_all:
            self.worker.resolve_conflict(3)
        else:
            self.worker.resolve_conflict(4)

    def _on_progress(self, filename: str, idx: int, total: int) -> None:
        self.status_lbl.setText(tr("Processing: %s") % filename)
        if total > 0:
            self.progress_bar.setValue(int((idx / total) * 100))

    def _on_worker_finished(self, success: bool, message: str) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)

        if success:
            QMessageBox.information(self, tr("Success"), message)
            self.accept()
        else:
            if message not in (tr("Cancelled."), tr("Operation stopped by user.")):
                QMessageBox.critical(self, tr("Failed"), message)
                self.status_lbl.setText(tr("Operation failed."))
            else:
                self.status_lbl.setText(message)

    def _on_stop(self) -> None:
        if self.worker and hasattr(self.worker, "isRunning") and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1000)
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText(tr("Operation stopped by user."))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.start_btn.setFocus()

    def closeEvent(self, event) -> None:
        if self.worker and hasattr(self.worker, "isRunning") and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(1000)
        super().closeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Extract Files") if self.extract_mode else tr("Pack Files"))
        self.io_group.setTitle(tr("Archive Parameters"))
        if self.extract_mode:
            if hasattr(self, "label_archive_extract"):
                self.label_archive_extract.setText(tr("Archive to extract:"))
            if hasattr(self, "label_extract_to"):
                self.label_extract_to.setText(tr("Extract to directory:"))
            if hasattr(self, "label_preview"):
                self.label_preview.setText(tr("Preview Contents:"))
        else:
            if hasattr(self, "label_create_archive"):
                self.label_create_archive.setText(tr("Create archive file:"))
            if hasattr(self, "label_format"):
                self.label_format.setText(tr("Archive Format:"))
            if hasattr(self, "label_level"):
                self.label_level.setText(tr("Compression Level:"))
            if hasattr(self, "level_combo"):
                labels = [
                    tr("Normal (Deflated)"),
                    tr("Store"),
                    tr("Fast"),
                    tr("Maximum"),
                ]
                for i, label in enumerate(labels):
                    self.level_combo.setItemText(i, label)
            if hasattr(self, "label_password"):
                self.label_password.setText(tr("Password:"))
            if hasattr(self, "password_input"):
                self.password_input.setPlaceholderText(tr("Optional (ZIP only)"))
        self.status_lbl.setText(tr("Ready."))
        self.start_btn.setText(tr("Start"))
        self.stop_btn.setText(tr("Stop"))
