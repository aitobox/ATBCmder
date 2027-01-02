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

import shutil
from typing import Callable

from PySide6.QtCore import QEvent, QFileInfo, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel,
    QGroupBox, QFormLayout, QCheckBox, QFrame, QFileIconProvider, QPushButton
)

from ..core.i18n import safe_tr, tr, on_language_changed
from ..core.fs_model import FileEntry
from ..utils.qt_utils import retire_cancelled_thread, safe_disconnect
from ..core.file_type_registry import PanelId, resolve_viewer_panel
from ..core.fs_loaders import is_archive_vfs_path
from ..core import remote_preview
from ..core.vfs_temp import make_archive_temp_dir
from .universal_viewer import latency
from .universal_viewer.base_panel import BaseViewerPanel, ViewerCapabilities
from .universal_viewer.office_support import DocumentPlaceholder
from .universal_viewer.panel_job import DaemonPool, JobCancelled, JobContext, PanelJobSlot
from .universal_viewer.panel_factory import panel_class_for_resolution
from .universal_viewer.panel_pool import PanelPool, on_memory_reclaim, release_panel
from .universal_viewer.quick_copy import QuickCopy, ViewedFile
from .universal_viewer.remote_page import RemotePage
from .universal_viewer.text_panel import TextPanel
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)

# Files above this are not hashed automatically on every cursor move; a
# "Calculate Checksums" button starts it on demand.
AUTO_HASH_LIMIT: int = 256 * 1024 * 1024
# Archive members up to this size are extracted for a Quick View preview.
ARCHIVE_PREVIEW_LIMIT: int = 32 * 1024 * 1024
# A download starts only when the cursor rests this long, so passing by costs nothing.
REMOTE_SETTLE_MS: int = 300

# Few threads of their own, so a server that stopped answering cannot hold up local previews.
_DOWNLOADS = DaemonPool(2)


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
        # Secondary text from the palette, so it stays readable in dark mode.
        self.path_lbl.setStyleSheet(f"font-size: {font_px('caption')}px;")
        self.path_lbl.setForegroundRole(QPalette.ColorRole.PlaceholderText)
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
        self.btn_calc_hash = QPushButton(tr("Calculate Checksums"), self.hash_group)
        self.btn_calc_hash.clicked.connect(self._start_hash_worker)
        self.btn_calc_hash.hide()
        hash_form.addRow(self.btn_calc_hash)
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

        # The system's own icon for this file (follows light/dark mode)
        icon = QFileIconProvider().icon(QFileInfo(filepath))
        self.icon_lbl.setPixmap(icon.pixmap(48, 48))
        self.btn_calc_hash.hide()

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
            if _is_regular_file(filepath) and size_bytes > AUTO_HASH_LIMIT:
                self._hash_state = "manual"
                self._set_hash_labels("—", "—")
                self.btn_calc_hash.show()
            elif _is_regular_file(filepath):
                self._start_hash_worker()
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

    def _start_hash_worker(self) -> None:
        self._stop_hash_worker()
        self.btn_calc_hash.hide()
        self._hash_state = "calculating"
        self._set_hash_labels(tr("Calculating..."), tr("Calculating..."))
        self._hash_worker = HashWorker(self.filepath)
        self._hash_worker.finished_hash.connect(self._on_hash_finished)
        self._hash_worker.start()

    def _set_hash_labels(self, md5: str, sha256: str) -> None:
        self.lbl_md5_title.setText(tr("MD5:"))
        self.lbl_md5_val.setText(md5)
        self.lbl_sha256_title.setText(tr("SHA256:"))
        self.lbl_sha256_val.setText(sha256)

    def _on_hash_finished(self, md5: str, sha256: str) -> None:
        if self._is_dir_entry:
            return
        # A queued result from a worker for a previous file must not overwrite this one.
        sender = self.sender()
        if isinstance(sender, HashWorker) and (sender is not self._hash_worker or sender.filepath != self.filepath):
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
        self.btn_calc_hash.setText(tr("Calculate Checksums"))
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
    """Host container for Quick View embedded preview or fallback properties.

    Uses the same panel factory as the F3 viewer, keeps the current panel when
    the next file needs the same kind, and falls back to TextPanel when a
    panel fails to load.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.current_filepath: str = ""
        self._current_viewer_panel: QWidget | None = None
        self._archive_preview_dir: str = ""
        self._extract_job = PanelJobSlot(self)
        self._download_job = PanelJobSlot(self, pool=_DOWNLOADS)
        self._remote_entry: FileEntry | None = None
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.timeout.connect(self._download)
        #: The file that the panel shows: the original, or its extracted or downloaded copy.
        self._local_path: str = ""
        self.quick_copy = QuickCopy(self, self._viewed_file)
        self._latency_trace: latency.LoadTrace | None = None
        self._pool = PanelPool(self)
        on_memory_reclaim(self._release_warm_state)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack)

        # Index 0: Empty placeholder / viewer
        self.stack.addWidget(QWidget(self.stack))

        # Index 1: Properties Fallback Widget
        self.properties_widget = QuickViewPropertiesWidget(self.stack)
        self.stack.addWidget(self.properties_widget)

        # Index 2: shown while an archive member is being extracted
        self.loading_page = DocumentPlaceholder(self.stack)
        self.stack.addWidget(self.loading_page)

        # Index 3: a file on a server, while it is not here yet
        self.remote_page = RemotePage(self.stack)
        self.remote_page.download_requested.connect(self._download)
        self.remote_page.cancel_requested.connect(self._cancel_download)
        self.stack.addWidget(self.remote_page)
        self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)

    def load_file(self, filepath: str, entry: FileEntry | None = None) -> None:
        if getattr(self, "_unsubscribe_i18n", None) is None:
            self._unsubscribe_i18n = on_language_changed(self.retranslate_ui)
        self.current_filepath = filepath
        self.properties_widget._stop_hash_worker()
        self.properties_widget._stop_dir_stats_worker()

        self._stop_jobs()
        self._discard_archive_preview()

        if self._is_previewable_member(filepath, entry):
            self._extract_member(filepath, entry)
            return
        if self._is_remote_preview(filepath, entry):
            self._offer_remote(filepath, entry)
            return
        local = not filepath.startswith("vfs://") and _is_regular_file(filepath)
        self._show_file(filepath, entry, filepath if local else "")

    @property
    def is_loading(self) -> bool:
        """True while an archive member is extracted or the panel still fills in its content."""
        return self._extract_job.is_running or self._download_job.is_running or bool(getattr(self._current_viewer_panel, "is_loading", False))

    def _show_file(self, filepath: str, entry: FileEntry | None, local_path: str) -> None:
        """Show *local_path* in its viewer panel, or the properties of *filepath* without one."""
        self._local_path = local_path
        trace = latency.begin(local_path) if local_path else None
        panel_cls = self._panel_class_for(local_path) if local_path else None
        if trace is not None:
            trace.mark("sniff")
        if panel_cls is None:
            self._leave_viewer_panel()
            self.properties_widget.load_file(filepath, entry)
            self.stack.setCurrentWidget(self.properties_widget)
            return

        panel = self._current_viewer_panel
        if panel is None or type(panel) is not panel_cls:
            self._leave_viewer_panel()
            panel = self._mount_panel(panel_cls)
        if self._latency_trace is not None:
            self._latency_trace.stop()
        self._latency_trace = trace
        if trace is not None:
            trace.mark("mount")
            trace.watch(panel)
        self.stack.setCurrentWidget(panel)
        try:
            panel.load(local_path)
        except Exception:
            logger.exception("Quick View panel %s failed on %r", type(panel).__name__, local_path)
            if isinstance(panel, TextPanel):
                raise
            self._leave_viewer_panel()
            fallback = self._mount_panel(TextPanel)
            self.stack.setCurrentWidget(fallback)
            fallback.load(local_path)

    @staticmethod
    def _is_previewable_member(filepath: str, entry: FileEntry | None) -> bool:
        """Archive members are extracted (size-capped); network files would need a download per move."""
        if not filepath.startswith("vfs://") or not is_archive_vfs_path(filepath):
            return False
        if entry is None or getattr(entry, "is_dir", False):
            return False
        return getattr(entry, "size", 0) <= ARCHIVE_PREVIEW_LIMIT

    def _extract_member(self, filepath: str, entry: FileEntry | None) -> None:
        """Extract an archive member in the background, then preview the copy."""
        self._archive_preview_dir = target_dir = make_archive_temp_dir()
        self.loading_page.explain(tr("Loading…"), can_retry=False)
        self.stack.setCurrentWidget(self.loading_page)

        def extract(ctx: JobContext) -> str:
            from .drag_helper import DragPayloadHelper
            try:
                path = DragPayloadHelper.extract_vfs_file(filepath, target_dir, cancel_check=ctx.cancelled)
                ctx.check()
                return path if path and _is_regular_file(path) else ""
            except JobCancelled:
                # The GUI removed the directory already; drop what was written since.
                shutil.rmtree(target_dir, ignore_errors=True)
                raise

        def failed(error: Exception) -> None:
            logger.warning("Quick View could not extract %r: %s", filepath, error)
            self._show_file(filepath, entry, "")

        self._extract_job.start(
            extract, on_done=lambda path: self._show_file(filepath, entry, path), on_error=failed)

    # -- files on servers ----------------------------------------------------

    @staticmethod
    def _is_remote_preview(filepath: str, entry: FileEntry | None) -> bool:
        return (filepath.startswith("vfs://") and entry is not None and not getattr(entry, "is_dir", False)
                and not is_archive_vfs_path(filepath) and remote_preview.has_preview(filepath))

    def _offer_remote(self, filepath: str, entry: FileEntry | None) -> None:
        """Download small files once the cursor rests; larger ones when the user asks for it."""
        self._remote_entry = entry
        self._leave_viewer_panel()
        name, size = self._remote_facts()
        if size > remote_preview.auto_preview_limit():
            self.remote_page.offer(name, size)
        else:
            self.remote_page.show_download(name, size)
            self._settle_timer.start(REMOTE_SETTLE_MS)
        self.stack.setCurrentWidget(self.remote_page)

    def _remote_facts(self) -> tuple[str, int]:
        name = os.path.basename(self.current_filepath.rstrip("/"))
        return name, max(0, int(getattr(self._remote_entry, "size", 0) or 0))

    def _download(self) -> None:
        self._settle_timer.stop()
        uri, entry = self.current_filepath, self._remote_entry
        name, size = self._remote_facts()
        self.remote_page.show_download(name, size)
        unknown_limit = 0 if size else remote_preview.auto_preview_limit()

        def fetch(ctx: JobContext) -> tuple[str, str]:
            shown = -1

            def report(done: int) -> None:
                nonlocal shown
                percent = done * 100 // size if size else 0
                if percent != shown:
                    shown = percent
                    ctx.publish(done)

            return remote_preview.fetch(uri, progress=report, cancelled=ctx.cancelled, max_bytes=unknown_limit)

        def show(found: tuple[str, str]) -> None:
            path, self._archive_preview_dir = found
            self._show_file(uri, entry, path)

        def failed(error: Exception) -> None:
            logger.warning("Quick View could not download %r: %s", uri, error)
            if isinstance(error, remote_preview.RemoteFileTooLargeError):
                self._show_file(uri, entry, "")
            else:
                self.remote_page.show_failure(str(error) or type(error).__name__)

        self._download_job.start(
            fetch, on_done=show, on_error=failed, on_partial=self.remote_page.set_progress)

    def _cancel_download(self) -> None:
        self._stop_jobs()
        self.remote_page.show_cancelled(self._remote_facts()[0])

    def _stop_jobs(self) -> None:
        self._settle_timer.stop()
        self._extract_job.cancel()
        self._download_job.cancel()
        self.quick_copy.cancel()

    # -- keys --------------------------------------------------------------------

    def _viewed_file(self) -> ViewedFile:
        return self.current_filepath, self._local_path, self._current_viewer_panel

    def event(self, event: QEvent) -> bool:
        """Claim the viewer's keys while the focus is in the preview; the main window uses them too."""
        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            if self._command_for(event) is not None:
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        command = self._command_for(event)
        if command is None:
            super().keyPressEvent(event)
            return
        command()
        event.accept()

    def _command_for(self, event: QKeyEvent) -> Callable[[], object] | None:
        """Copying, searching and zooming work with the same keys as in the viewer window."""
        copy = self.quick_copy.action_for(event)
        if copy is not None:
            return copy.trigger
        panel = self._current_viewer_panel
        if not isinstance(panel, BaseViewerPanel):
            return None
        if event.matches(QKeySequence.StandardKey.Find) and panel.supports(ViewerCapabilities.SEARCH):
            return panel.show_search_bar
        modifiers = event.modifiers() & ~(Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier)
        if modifiers != Qt.KeyboardModifier.ControlModifier or not panel.supports(ViewerCapabilities.ZOOM):
            return None
        return {
            Qt.Key.Key_Plus: panel.zoom_in, Qt.Key.Key_Equal: panel.zoom_in,
            Qt.Key.Key_Minus: panel.zoom_out, Qt.Key.Key_0: panel.reset_zoom,
        }.get(Qt.Key(event.key()))

    def _discard_archive_preview(self) -> None:
        if self._archive_preview_dir:
            shutil.rmtree(self._archive_preview_dir, ignore_errors=True)
            self._archive_preview_dir = ""

    @staticmethod
    def _panel_class_for(filepath: str) -> type | None:
        """Panel class for *filepath*, or ``None`` for files only worth showing as properties."""
        resolution = resolve_viewer_panel(filepath)  # sniffs once per cursor move
        if not resolution.viewable and resolution.panel is not PanelId.EXECUTABLE:
            return None
        return panel_class_for_resolution(resolution, filepath, context="quickview")

    @staticmethod
    def _use_compact_layout(panel: QWidget) -> None:
        """Panels that can edit in the standalone viewer only browse here."""
        set_compact_mode = getattr(panel, "set_compact_mode", None)
        if callable(set_compact_mode):
            set_compact_mode(True)

    def _mount_panel(self, panel_cls: type) -> QWidget:
        panel = self._pool.take(panel_cls)
        if panel is None:
            panel = panel_cls(self)
            self._use_compact_layout(panel)
        self._current_viewer_panel = panel
        self.stack.addWidget(panel)
        return panel

    def _create_viewer_panel(self, ext: str, filepath: str) -> QWidget | None:
        """Build a fresh panel for *filepath*; ``None`` means show file properties."""
        if not _is_regular_file(filepath):
            return None
        panel_cls = self._panel_class_for(filepath)
        if panel_cls is None:
            return None
        panel = panel_cls(self)
        self._use_compact_layout(panel)
        return panel

    def retranslate_ui(self, lang: str | None = None) -> None:
        if self._extract_job.is_running:
            self.loading_page.message_label.setText(tr("Loading…"))
        self.remote_page.retranslate_ui()
        self.quick_copy.retranslate_ui()
        panel = self._current_viewer_panel
        retranslate = getattr(panel, "retranslate_ui", None)
        if callable(retranslate):
            retranslate()
        for parked in self._pool.panels():
            parked.retranslate_ui()

    def clear(self) -> None:
        self.cleanup()
        self.current_filepath = ""

    def viewer_panels(self) -> list[QWidget]:
        """The panel on screen and the parked ones, e.g. to push changed settings into."""
        current = self._current_viewer_panel
        return ([current] if current is not None else []) + list(self._pool.panels())

    def _detach_viewer_panel(self) -> QWidget | None:
        """Take the current panel out of the stack and return it."""
        if self._latency_trace is not None:
            self._latency_trace.stop()
            self._latency_trace = None
        panel, self._current_viewer_panel = self._current_viewer_panel, None
        if panel is not None:
            self.stack.removeWidget(panel)
        return panel

    def _leave_viewer_panel(self) -> None:
        """Park the current panel for the next file of its kind, or release it."""
        panel = self._detach_viewer_panel()
        if panel is not None:
            self._pool.retire(panel)

    def _cleanup_viewer_panel(self) -> None:
        """Release the current panel and every parked one."""
        panel = self._detach_viewer_panel()
        if panel is not None:
            release_panel(panel)
        self._pool.clear()

    def _release_warm_state(self) -> None:
        """Memory is being reclaimed: drop what only makes the next switch faster."""
        self._pool.clear()
        release_caches = getattr(self._current_viewer_panel, "release_caches", None)
        if callable(release_caches):
            release_caches()

    def cleanup(self) -> None:
        self._stop_jobs()
        self._local_path = ""
        self.properties_widget.cleanup()
        self._cleanup_viewer_panel()
        self._discard_archive_preview()
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if callable(unsub):
            unsub()
        self._unsubscribe_i18n = None
