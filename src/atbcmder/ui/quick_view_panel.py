"""
Quick View Panel widgets: QuickViewContainer and QuickViewPropertiesWidget.
Used for previewing file content or file metadata in the opposite file panel.
"""
from __future__ import annotations

import datetime
import hashlib
import os
import stat
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QEvent
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel,
    QGroupBox, QFormLayout, QCheckBox, QFrame, QStyle, QApplication
)

from ..core.i18n import safe_tr, tr, on_language_changed
from ..core.fs_model import FileEntry
from .universal_viewer.dialog import UniversalViewerDialog
from .universal_viewer.text_panel import TextPanel
from .universal_viewer.media_panel import MediaPanel
from .universal_viewer.pdf_panel import PdfPanel
from .universal_viewer.data_panel import DataPanel
from .universal_viewer.document_panel import DocumentPanel
from .universal_viewer.presentation_panel import PresentationPanel
from .universal_viewer.spreadsheet_panel import SpreadsheetPanel
from .universal_viewer.image_panel import ImagePanel
from .image_viewer import is_image_file


class HashWorker(QThread):
    """Background worker for computing MD5 and SHA256 hashes of a file."""
    finished_hash = Signal(str, str)

    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self._cancelled: bool = False

    def cancel(self) -> None:
        """Cooperatively request cancellation of hash worker."""
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        md5 = hashlib.md5()
        sha256 = hashlib.sha256()
        try:
            with open(self.filepath, "rb") as f:
                while chunk := f.read(65536):
                    if self._cancelled or self.isInterruptionRequested():
                        return
                    md5.update(chunk)
                    sha256.update(chunk)
            if not self._cancelled and not self.isInterruptionRequested():
                self.finished_hash.emit(md5.hexdigest(), sha256.hexdigest())
        except Exception:
            if not self._cancelled and not self.isInterruptionRequested():
                self.finished_hash.emit("N/A", "N/A")


class QuickViewPropertiesWidget(QWidget):
    """Fallback widget displaying file metadata, permissions matrix, and stats/hashes."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._hash_worker: HashWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Header card (Icon + Name + Path)
        header_box = QFrame(self)
        header_box.setFrameShape(QFrame.Shape.StyledPanel)
        header_layout = QHBoxLayout(header_box)
        
        self.icon_lbl = QLabel(header_box)
        self.icon_lbl.setFixedSize(48, 48)
        self.icon_lbl.setScaledContents(True)

        info_layout = QVBoxLayout()
        self.filename_lbl = QLabel(header_box)
        self.filename_lbl.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.filename_lbl.setWordWrap(True)

        self.path_lbl = QLabel(header_box)
        self.path_lbl.setStyleSheet("color: gray; font-size: 11px;")
        self.path_lbl.setWordWrap(True)

        info_layout.addWidget(self.filename_lbl)
        info_layout.addWidget(self.path_lbl)
        header_layout.addWidget(self.icon_lbl)
        header_layout.addLayout(info_layout)
        layout.addWidget(header_box)

        # Metadata section
        self.meta_group = QGroupBox(tr("Metadata"), self)
        meta_form = QFormLayout(self.meta_group)

        self.lbl_full_path_title = QLabel(tr("Full Path:"))
        self.lbl_full_path_val = QLabel("", self.meta_group)
        self.lbl_full_path_val.setWordWrap(True)

        self.lbl_size_title = QLabel(tr("Size:"))
        self.lbl_size_val = QLabel("", self.meta_group)

        self.lbl_mtime_title = QLabel(tr("Last Modified:"))
        self.lbl_mtime_val = QLabel("", self.meta_group)

        self.lbl_atime_title = QLabel(tr("Last Accessed:"))
        self.lbl_atime_val = QLabel("", self.meta_group)

        meta_form.addRow(self.lbl_full_path_title, self.lbl_full_path_val)
        meta_form.addRow(self.lbl_size_title, self.lbl_size_val)
        meta_form.addRow(self.lbl_mtime_title, self.lbl_mtime_val)
        meta_form.addRow(self.lbl_atime_title, self.lbl_atime_val)
        layout.addWidget(self.meta_group)

        # Permissions section
        self.perm_group = QGroupBox(tr("Permissions (UNIX)"), self)
        perm_layout = QVBoxLayout(self.perm_group)
        self.lbl_octal_mode_title = QLabel(tr("Octal Mode:"))
        self.octal_val_lbl = QLabel("", self.perm_group)
        self.octal_val_lbl.setStyleSheet("font-weight: bold;")

        oct_layout = QHBoxLayout()
        oct_layout.addWidget(self.lbl_octal_mode_title)
        oct_layout.addWidget(self.octal_val_lbl)
        oct_layout.addStretch()
        perm_layout.addLayout(oct_layout)

        matrix_layout = QHBoxLayout()
        self.owner_box = QGroupBox(tr("Owner"), self.perm_group)
        owner_form = QFormLayout(self.owner_box)
        self.chk_owner_r = QCheckBox(tr("Read"), self.owner_box); self.chk_owner_r.setEnabled(False)
        self.chk_owner_w = QCheckBox(tr("Write"), self.owner_box); self.chk_owner_w.setEnabled(False)
        self.chk_owner_x = QCheckBox(tr("Execute"), self.owner_box); self.chk_owner_x.setEnabled(False)
        owner_form.addRow(self.chk_owner_r)
        owner_form.addRow(self.chk_owner_w)
        owner_form.addRow(self.chk_owner_x)
        matrix_layout.addWidget(self.owner_box)

        self.group_box = QGroupBox(tr("Group"), self.perm_group)
        group_form = QFormLayout(self.group_box)
        self.chk_group_r = QCheckBox(tr("Read"), self.group_box); self.chk_group_r.setEnabled(False)
        self.chk_group_w = QCheckBox(tr("Write"), self.group_box); self.chk_group_w.setEnabled(False)
        self.chk_group_x = QCheckBox(tr("Execute"), self.group_box); self.chk_group_x.setEnabled(False)
        group_form.addRow(self.chk_group_r)
        group_form.addRow(self.chk_group_w)
        group_form.addRow(self.chk_group_x)
        matrix_layout.addWidget(self.group_box)

        self.other_box = QGroupBox(tr("Others"), self.perm_group)
        other_form = QFormLayout(self.other_box)
        self.chk_other_r = QCheckBox(tr("Read"), self.other_box); self.chk_other_r.setEnabled(False)
        self.chk_other_w = QCheckBox(tr("Write"), self.other_box); self.chk_other_w.setEnabled(False)
        self.chk_other_x = QCheckBox(tr("Execute"), self.other_box); self.chk_other_x.setEnabled(False)
        other_form.addRow(self.chk_other_r)
        other_form.addRow(self.chk_other_w)
        other_form.addRow(self.chk_other_x)
        matrix_layout.addWidget(self.other_box)

        perm_layout.addLayout(matrix_layout)
        layout.addWidget(self.perm_group)

        # Hash / Stats Section
        self.hash_group = QGroupBox(tr("Checksums / Stats"), self)
        hash_form = QFormLayout(self.hash_group)
        self.lbl_md5_title = QLabel(tr("MD5:"))
        self.lbl_md5_val = QLabel(tr("Calculating..."), self.hash_group)
        self.lbl_sha256_title = QLabel(tr("SHA256:"))
        self.lbl_sha256_val = QLabel(tr("Calculating..."), self.hash_group)
        hash_form.addRow(self.lbl_md5_title, self.lbl_md5_val)
        hash_form.addRow(self.lbl_sha256_title, self.lbl_sha256_val)
        layout.addWidget(self.hash_group)

        layout.addStretch()
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def load_file(self, filepath: str, entry: FileEntry | None = None) -> None:
        self.filepath = filepath
        name = os.path.basename(filepath) or filepath
        self.filename_lbl.setText(name)
        self.path_lbl.setText(filepath)
        self.lbl_full_path_val.setText(filepath)

        # Set default icon
        style = QApplication.style()
        if os.path.isdir(filepath):
            icon = style.standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        else:
            icon = style.standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        self.icon_lbl.setPixmap(icon.pixmap(48, 48))

        try:
            st = os.stat(filepath, follow_symlinks=False)
            size_bytes = st.st_size
            if os.path.isdir(filepath):
                self.lbl_size_val.setText(tr("Directory"))
            else:
                self.lbl_size_val.setText(safe_tr("%s bytes (%s)", f"{size_bytes:,}", self._format_size(size_bytes)))

            mtime_str = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            atime_str = datetime.datetime.fromtimestamp(st.st_atime).strftime("%Y-%m-%d %H:%M:%S")
            self.lbl_mtime_val.setText(mtime_str)
            self.lbl_atime_val.setText(atime_str)

            mode = st.st_mode
            octal_str = oct(mode & 0o777)[2:].zfill(4)
            self.octal_val_lbl.setText(octal_str)

            self.chk_owner_r.setChecked(bool(mode & stat.S_IRUSR))
            self.chk_owner_w.setChecked(bool(mode & stat.S_IWUSR))
            self.chk_owner_x.setChecked(bool(mode & stat.S_IXUSR))
            self.chk_group_r.setChecked(bool(mode & stat.S_IRGRP))
            self.chk_group_w.setChecked(bool(mode & stat.S_IWGRP))
            self.chk_group_x.setChecked(bool(mode & stat.S_IXGRP))
            self.chk_other_r.setChecked(bool(mode & stat.S_IROTH))
            self.chk_other_w.setChecked(bool(mode & stat.S_IWOTH))
            self.chk_other_x.setChecked(bool(mode & stat.S_IXOTH))

            # Hashes / directory stats
            if self._hash_worker:
                self.cleanup()

            if os.path.isfile(filepath):
                self.lbl_md5_val.setText(tr("Calculating..."))
                self.lbl_sha256_val.setText(tr("Calculating..."))
                self._hash_worker = HashWorker(filepath, self)
                self._hash_worker.finished_hash.connect(self._on_hash_finished)
                self._hash_worker.start()
            else:
                try:
                    entries = os.listdir(filepath)
                    files_cnt = sum(1 for e in entries if os.path.isfile(os.path.join(filepath, e)))
                    dirs_cnt = sum(1 for e in entries if os.path.isdir(os.path.join(filepath, e)))
                    self.lbl_md5_title.setText(tr("Contents:"))
                    self.lbl_md5_val.setText(safe_tr("%d files, %d folders", files_cnt, dirs_cnt))
                    self.lbl_sha256_title.setText("")
                    self.lbl_sha256_val.setText("")
                except OSError:
                    self.lbl_md5_val.setText(tr("N/A"))
                    self.lbl_sha256_val.setText(tr("N/A"))
        except OSError as e:
            self.lbl_size_val.setText(safe_tr("Error reading file: %s", str(e)))

    def _on_hash_finished(self, md5: str, sha256: str) -> None:
        self.lbl_md5_title.setText(tr("MD5:"))
        self.lbl_md5_val.setText(md5)
        self.lbl_sha256_title.setText(tr("SHA256:"))
        self.lbl_sha256_val.setText(sha256)

    @staticmethod
    def _format_size(size: float) -> str:
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if abs(size) < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} PB"

    def cleanup(self) -> None:
        """Safely cancel background hash worker and wait for termination."""
        if self._hash_worker:
            worker = self._hash_worker
            self._hash_worker = None
            try:
                worker.finished_hash.disconnect(self._on_hash_finished)
            except (RuntimeError, TypeError):
                pass
            worker.cancel()
            if worker.isRunning():
                worker.wait(300)
                if worker.isRunning():
                    worker.terminate()
                    worker.wait(200)

    def closeEvent(self, event) -> None:
        self.cleanup()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self.cleanup()
        return super().event(event)

    def retranslate_ui(self) -> None:
        self.meta_group.setTitle(tr("Metadata"))
        self.lbl_full_path_title.setText(tr("Full Path:"))
        self.lbl_size_title.setText(tr("Size:"))
        self.lbl_mtime_title.setText(tr("Last Modified:"))
        self.lbl_atime_title.setText(tr("Last Accessed:"))
        self.perm_group.setTitle(tr("Permissions (UNIX)"))
        self.lbl_octal_mode_title.setText(tr("Octal Mode:"))
        self.owner_box.setTitle(tr("Owner"))
        self.group_box.setTitle(tr("Group"))
        self.other_box.setTitle(tr("Others"))
        self.chk_owner_r.setText(tr("Read"))
        self.chk_owner_w.setText(tr("Write"))
        self.chk_owner_x.setText(tr("Execute"))
        self.chk_group_r.setText(tr("Read"))
        self.chk_group_w.setText(tr("Write"))
        self.chk_group_x.setText(tr("Execute"))
        self.chk_other_r.setText(tr("Read"))
        self.chk_other_w.setText(tr("Write"))
        self.chk_other_x.setText(tr("Execute"))
        self.hash_group.setTitle(tr("Checksums / Stats"))


class QuickViewContainer(QWidget):
    """Host container for Quick View embedded preview or fallback properties."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_filepath: str = ""
        self._current_viewer_panel: QWidget | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack)

        # Index 0: Empty placeholder / viewer
        self.stack.addWidget(QWidget(self.stack))

        # Index 1: Properties Fallback Widget
        self.properties_widget = QuickViewPropertiesWidget(self.stack)
        self.stack.addWidget(self.properties_widget)

    def load_file(self, filepath: str, entry: FileEntry | None = None) -> None:
        self.current_filepath = filepath
        self.cleanup()

        if not filepath or not os.path.exists(filepath) or os.path.isdir(filepath):
            self.properties_widget.load_file(filepath, entry)
            self.stack.setCurrentIndex(1)
            return

        ext = Path(filepath).suffix.lower()
        panel = self._create_viewer_panel(ext, filepath)
        if panel is not None:
            self._current_viewer_panel = panel
            self.stack.addWidget(panel)
            self.stack.setCurrentWidget(panel)
            if hasattr(panel, "load"):
                panel.load(filepath)
        else:
            self.properties_widget.load_file(filepath, entry)
            self.stack.setCurrentWidget(self.properties_widget)

    def _create_viewer_panel(self, ext: str, filepath: str) -> QWidget | None:
        if ext in PdfPanel.SUPPORTED_EXTENSIONS:
            try:
                from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
                return PdfPanel(self)
            except ImportError:
                pass
        if ext in MediaPanel.SUPPORTED_EXTENSIONS:
            panel = MediaPanel(self)
            panel.audio_output.setMuted(True)
            panel.osd_controls.set_volume_display(100, muted=True)
            return panel
        if ext in SpreadsheetPanel.SUPPORTED_EXTENSIONS:
            return SpreadsheetPanel(self)
        if ext in DocumentPanel.SUPPORTED_EXTENSIONS:
            return DocumentPanel(self)
        if ext in PresentationPanel.SUPPORTED_EXTENSIONS:
            return PresentationPanel(self)
        if ext in DataPanel.SUPPORTED_EXTENSIONS:
            return DataPanel(self)
        if ext in ImagePanel.SUPPORTED_EXTENSIONS or is_image_file(filepath):
            return ImagePanel(self)
        if ext in TextPanel.SUPPORTED_EXTENSIONS:
            return TextPanel(self)
        
        # Check if plain text
        try:
            with open(filepath, "rb") as f:
                chunk = f.read(1024)
                if b"\x00" not in chunk:  # text file heuristic
                    return TextPanel(self)
        except OSError:
            pass
        return None

    def clear(self) -> None:
        self.cleanup()
        self.current_filepath = ""

    def cleanup(self) -> None:
        self.properties_widget.cleanup()
        if self._current_viewer_panel is not None:
            if hasattr(self._current_viewer_panel, "cleanup"):
                self._current_viewer_panel.cleanup()
            self.stack.removeWidget(self._current_viewer_panel)
            self._current_viewer_panel.deleteLater()
            self._current_viewer_panel = None
