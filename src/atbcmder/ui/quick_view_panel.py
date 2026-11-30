"""
Quick View Panel widgets: QuickViewContainer and QuickViewPropertiesWidget.
Used for previewing file content or file metadata in the opposite file panel.
"""
from __future__ import annotations

import datetime
import hashlib
import logging
import os
import stat
from pathlib import Path

from PySide6.QtCore import QThread, Signal, QEvent
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel,
    QGroupBox, QFormLayout, QCheckBox, QFrame, QStyle, QApplication
)

from ..core.i18n import safe_tr, tr, on_language_changed
from ..core.fs_model import FileEntry
from ..utils.qt_utils import retire_cancelled_thread, safe_disconnect
from .universal_viewer.text_panel import TextPanel
from .universal_viewer.media_panel import MediaPanel
from .universal_viewer.pdf_panel import PdfPanel
from .universal_viewer.data_panel import DataPanel
from .universal_viewer.document_panel import DocumentPanel
from .universal_viewer.presentation_panel import PresentationPanel
from .universal_viewer.spreadsheet_panel import SpreadsheetPanel
from .universal_viewer.image_panel import ImagePanel
from .image_viewer import is_image_file
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


def _is_regular_file(filepath: str) -> bool:
    """Return True only if *filepath* resolves to an existing regular file."""
    if not filepath:
        return False
    try:
        return stat.S_ISREG(os.stat(filepath).st_mode)
    except OSError:  # Unreadable path counts as not a regular file.
        return False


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
        if not _is_regular_file(self.filepath):
            if not self._cancelled and not self.isInterruptionRequested():
                self.finished_hash.emit("N/A", "N/A")
            return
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


class DirStatsWorker(QThread):
    """Background worker counting files and sub-folders via os.scandir."""
    finished_stats = Signal(str, int, int)

    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self._cancelled: bool = False

    def cancel(self) -> None:
        """Cooperatively request cancellation of directory stats worker."""
        self._cancelled = True
        self.requestInterruption()

    def run(self) -> None:
        files_cnt = 0
        dirs_cnt = 0
        try:
            with os.scandir(self.filepath) as it:
                for entry in it:
                    if self._cancelled or self.isInterruptionRequested():
                        return
                    try:
                        if entry.is_dir(follow_symlinks=True):
                            dirs_cnt += 1
                        elif entry.is_file(follow_symlinks=True):
                            files_cnt += 1
                    except OSError:  # Entry vanished or is unreadable; skip it in the counts.
                        continue
            if not self._cancelled and not self.isInterruptionRequested():
                self.finished_stats.emit(self.filepath, files_cnt, dirs_cnt)
        except OSError:
            if not self._cancelled and not self.isInterruptionRequested():
                self.finished_stats.emit(self.filepath, -1, -1)


class QuickViewPropertiesWidget(QWidget):
    """Fallback widget displaying file metadata, permissions matrix, and stats/hashes."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.filepath: str = ""
        self._hash_worker: HashWorker | None = None
        self._dir_stats_worker: DirStatsWorker | None = None
        self._is_dir_entry: bool = False
        self._dir_counts: tuple[int, int] | None = None
        self._hash_state: str = ""
        self._hash_values: tuple[str, str] = ("", "")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        # Header card (Icon + Name + Path)
        header_box = QFrame(self)
        header_box.setFrameShape(QFrame.Shape.StyledPanel)
        header_layout = QHBoxLayout(header_box)
        
        self.icon_lbl = QLabel(header_box)
        self.icon_lbl.setFixedSize(48, 48)
        self.icon_lbl.setScaledContents(True)

        info_layout = QVBoxLayout()
        self.filename_lbl = QLabel(header_box)
        self.filename_lbl.setStyleSheet(f"font-size: {font_px('callout')}px; font-weight: bold;")
        self.filename_lbl.setWordWrap(True)

        self.path_lbl = QLabel(header_box)
        self.path_lbl.setStyleSheet(f"color: gray; font-size: {font_px('caption')}px;")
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
        if getattr(self, "_unsubscribe_i18n", None) is None:
            self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)
        self.filepath = filepath
        name = os.path.basename(filepath) or filepath
        self.filename_lbl.setText(name)
        self.path_lbl.setText(filepath)
        self.lbl_full_path_val.setText(filepath)

        if self._hash_worker:
            self._stop_hash_worker()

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
            self._stop_dir_stats_worker()
            self._is_dir_entry = False
            self._dir_counts = None
            self._hash_state = ""
            self._hash_values = ("", "")
            if _is_regular_file(filepath):
                self._hash_state = "calculating"
                self._set_hash_labels(tr("Calculating..."), tr("Calculating..."))
                self._hash_worker = HashWorker(filepath)
                self._hash_worker.finished_hash.connect(self._on_hash_finished)
                self._hash_worker.start()
            elif os.path.isdir(filepath):
                self._is_dir_entry = True
                self._hash_state = "calculating"
                self.lbl_md5_title.setText(tr("Contents:"))
                self.lbl_md5_val.setText(tr("Calculating..."))
                self.lbl_sha256_title.setText("")
                self.lbl_sha256_val.setText("")
                self._dir_stats_worker = DirStatsWorker(filepath)
                self._dir_stats_worker.finished_stats.connect(self._on_dir_stats_finished)
                self._dir_stats_worker.start()
            else:
                self._hash_state = "na"
                self._set_hash_labels(tr("N/A"), tr("N/A"))
        except OSError as e:
            self._is_dir_entry = False
            self._dir_counts = None
            self._hash_state = "na"
            self.lbl_size_val.setText(safe_tr("Error reading file: %s", str(e)))
            self._set_hash_labels(tr("N/A"), tr("N/A"))

    def _set_hash_labels(self, md5: str, sha256: str) -> None:
        self.lbl_md5_title.setText(tr("MD5:"))
        self.lbl_md5_val.setText(md5)
        self.lbl_sha256_title.setText(tr("SHA256:"))
        self.lbl_sha256_val.setText(sha256)

    def _on_hash_finished(self, md5: str, sha256: str) -> None:
        if self._is_dir_entry:
            return
        if md5 == "N/A" and sha256 == "N/A":
            self._hash_state = "na"
            self._set_hash_labels(tr("N/A"), tr("N/A"))
        else:
            self._hash_state = "done"
            self._hash_values = (md5, sha256)
            self._set_hash_labels(md5, sha256)

    def _on_dir_stats_finished(self, path: str, files_cnt: int, dirs_cnt: int) -> None:
        if path != self.filepath or not self._is_dir_entry:
            return
        if files_cnt < 0 or dirs_cnt < 0:
            self._hash_state = "na"
            self._dir_counts = None
            self._set_hash_labels(tr("N/A"), tr("N/A"))
            return
        self._hash_state = "done"
        self._dir_counts = (files_cnt, dirs_cnt)
        self.lbl_md5_title.setText(tr("Contents:"))
        self.lbl_md5_val.setText(safe_tr("%d files, %d folders", files_cnt, dirs_cnt))
        self.lbl_sha256_title.setText("")
        self.lbl_sha256_val.setText("")

    @staticmethod
    def _format_size(size: float) -> str:
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if abs(size) < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} PB"

    def _stop_hash_worker(self) -> None:
        """Safely cancel background hash worker and retire it without terminating."""
        if self._hash_worker:
            worker = self._hash_worker
            self._hash_worker = None
            safe_disconnect(worker.finished_hash, self._on_hash_finished)
            if isinstance(worker, QThread) and worker.parent() is not None:
                worker.setParent(None)
            worker.cancel()
            retire_cancelled_thread(worker, 300)

    def _stop_dir_stats_worker(self) -> None:
        """Safely cancel background directory stats worker and retire it."""
        if getattr(self, "_dir_stats_worker", None):
            worker = self._dir_stats_worker
            self._dir_stats_worker = None
            if worker is not None:
                safe_disconnect(worker.finished_stats, self._on_dir_stats_finished)
                if isinstance(worker, QThread) and worker.parent() is not None:
                    worker.setParent(None)
                worker.cancel()
                retire_cancelled_thread(worker, 300)

    def cleanup(self) -> None:
        """Safely retire background hash worker and unsubscribe i18n listener."""
        self._stop_hash_worker()
        self._stop_dir_stats_worker()
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if callable(unsub):
            try:
                unsub()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to unsubscribe i18n listener: %s", exc)
            self._unsubscribe_i18n = None

    def closeEvent(self, event) -> None:
        self.cleanup()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.DeferredDelete:
            self.cleanup()
        return super().event(event)

    def retranslate_ui(self, lang: str | None = None) -> None:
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
        if self._is_dir_entry:
            self.lbl_size_val.setText(tr("Directory"))
            if self._hash_state == "calculating":
                self.lbl_md5_title.setText(tr("Contents:"))
                self.lbl_md5_val.setText(tr("Calculating..."))
                self.lbl_sha256_title.setText("")
                self.lbl_sha256_val.setText("")
            elif self._hash_state == "done" and self._dir_counts is not None:
                self.lbl_md5_title.setText(tr("Contents:"))
                self.lbl_md5_val.setText(
                    safe_tr("%d files, %d folders", self._dir_counts[0], self._dir_counts[1])
                )
                self.lbl_sha256_title.setText("")
                self.lbl_sha256_val.setText("")
            elif self._hash_state == "na":
                self._set_hash_labels(tr("N/A"), tr("N/A"))
        elif self._hash_state == "calculating":
            self._set_hash_labels(tr("Calculating..."), tr("Calculating..."))
        elif self._hash_state == "na":
            self._set_hash_labels(tr("N/A"), tr("N/A"))
        elif self._hash_state == "done":
            self._set_hash_labels(self._hash_values[0], self._hash_values[1])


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
        self._cleanup_viewer_panel()
        self.properties_widget._stop_hash_worker()
        self.properties_widget._stop_dir_stats_worker()

        if not filepath or not _is_regular_file(filepath):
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
        if not _is_regular_file(filepath):
            return None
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

        # Check if plain text (filepath already verified regular at entry)
        try:
            with open(filepath, "rb") as f:
                chunk = f.read(1024)
                if b"\x00" not in chunk:  # text file heuristic
                    return TextPanel(self)
        except OSError:  # Unreadable file: fall back to the info panel.
            pass
        return None

    def clear(self) -> None:
        self.cleanup()
        self.current_filepath = ""

    def _cleanup_viewer_panel(self) -> None:
        if self._current_viewer_panel is not None:
            if hasattr(self._current_viewer_panel, "cleanup"):
                self._current_viewer_panel.cleanup()
            self.stack.removeWidget(self._current_viewer_panel)
            self._current_viewer_panel.deleteLater()
            self._current_viewer_panel = None

    def cleanup(self) -> None:
        self.properties_widget.cleanup()
        self._cleanup_viewer_panel()
