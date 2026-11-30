"""
DragPayloadHelper: Centralized helper for preparing and initiating Drag & Drop payloads.
Supports local files and VFS archive/remote files (<100MB auto-extracted, >=100MB confirmed).
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
import uuid
from collections.abc import Callable

from PySide6.QtCore import QEventLoop, QMimeData, QObject, QPoint, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QApplication, QMessageBox, QProgressDialog, QStyle, QWidget

from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileEntry
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.utils.qt_utils import delete_thread_when_finished

logger = logging.getLogger(__name__)


def _remove_tree_in_background(path: str) -> None:
    """Delete a directory tree on a daemon thread so the UI never waits for it.

    Interrupted deletions are harmless: stale drag caches are purged again on the
    next start.
    """
    def _run() -> None:
        shutil.rmtree(path, ignore_errors=True)

    threading.Thread(target=_run, name="drag-cache-cleanup", daemon=True).start()


class _VfsDragExtractWorker(QThread):
    """Extract VFS drag payload entries to a temporary session directory off the GUI thread."""

    progress = Signal(int, int, str)
    finished_signal = Signal(list)

    def __init__(
        self,
        entries: list[FileEntry],
        session_dir: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._entries = list(entries)
        self._session_dir = session_dir
        self.extracted_paths: list[str] = []
        self.cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True
        self.requestInterruption()

    def _is_cancelled(self) -> bool:
        return self.cancelled or self.isInterruptionRequested()

    def run(self) -> None:
        results: list[str] = []
        total = len(self._entries)
        try:
            for idx, entry in enumerate(self._entries):
                if self._is_cancelled():
                    break
                self.progress.emit(idx, total, entry.name or entry.path)
                extracted = DragPayloadHelper.extract_vfs_file(
                    entry.path,
                    self._session_dir,
                    cancel_check=self._is_cancelled,
                )
                if self._is_cancelled():
                    break
                if extracted and os.path.exists(extracted):
                    results.append(extracted)
                self.progress.emit(idx + 1, total, entry.name or entry.path)
        finally:
            if self._is_cancelled():
                shutil.rmtree(self._session_dir, ignore_errors=True)
                self.extracted_paths = []
            else:
                self.extracted_paths = results
        if not self._is_cancelled():
            self.finished_signal.emit(list(self.extracted_paths))


class DragPayloadHelper:
    LARGE_FILE_THRESHOLD_BYTES = 100 * 1024 * 1024  # 100 MB

    @classmethod
    def get_cache_root(cls) -> str:
        """Return the root path for drag-and-drop extracted files for this process."""
        return os.path.join(tempfile.gettempdir(), f"atbcmder_drag_cache_{os.getpid()}")

    @classmethod
    def cleanup_cache(cls) -> None:
        """Clean up the temporary drag cache directory for this process."""
        cache_root = cls.get_cache_root()
        if os.path.exists(cache_root):
            try:
                shutil.rmtree(cache_root, ignore_errors=True)
            except Exception as e:
                logger.warning("Failed to cleanup drag cache root: %s", e)

    @classmethod
    def cleanup_stale_caches(cls) -> None:
        """Purge orphaned cache directories from previous abnormal terminations."""
        cls.cleanup_cache()
        tmp_dir = tempfile.gettempdir()
        current_root = cls.get_cache_root()
        try:
            for item in os.listdir(tmp_dir):
                if item.startswith("atbcmder_drag_cache"):
                    full_path = os.path.join(tmp_dir, item)
                    if os.path.isdir(full_path) and full_path != current_root:
                        # Previous runs' caches can be large; purge them off the startup path.
                        _remove_tree_in_background(full_path)
        except Exception as exc:  # Stale cache purge is opportunistic; retried next launch.
            logger.debug("Failed to clean stale drag temp dirs: %s", exc)

    @classmethod
    def resolve_drag_entries(cls, view: QAbstractItemView) -> list[FileEntry]:
        """Resolve the list of FileEntry objects to drag from the view."""
        model = view.model()
        if not model:
            return []

        # Check if model has selected_entries
        selected: list[FileEntry] = []
        if hasattr(model, "selected_entries"):
            selected = [e for e in model.selected_entries() if e.name != ".."]

        # Current item under cursor
        current_entry = None
        idx = view.currentIndex()
        if idx.isValid() and hasattr(model, "entry_at"):
            entry = model.entry_at(idx.row())
            if entry and entry.name != "..":
                current_entry = entry

        if selected:
            if current_entry is not None and any(e.path == current_entry.path for e in selected):
                return selected
            elif current_entry is not None:
                return [current_entry]
            return selected

        if current_entry:
            return [current_entry]

        return []

    @classmethod
    def _is_vfs_uri(cls, path: str) -> bool:
        """Return True if *path* is a non-file VFS or network URI."""
        return bool(path) and "://" in path and not path.startswith(("file://", "search://"))

    @classmethod
    def extract_vfs_file(
        cls,
        vfs_path: str,
        session_dir: str,
        cancel_check: Callable[[], bool] | None = None,
    ) -> str | None:
        """Extract or download a VFS file or directory to a session cache directory."""
        if cancel_check and cancel_check():
            return None
        os.makedirs(session_dir, exist_ok=True)

        # Check archive VFS: vfs:///path/to/archive.ext/inner/path
        if vfs_path.startswith("vfs://") and not ("://" in vfs_path[6:]):
            path_without_scheme = vfs_path[6:]
            parts = path_without_scheme.split("/")
            archive_path = ""
            internal_path = ""
            for i in range(1, len(parts)):
                candidate = "/".join(parts[:i])
                if os.path.isfile(candidate):
                    archive_path = candidate
                    internal_path = "/".join(parts[i:])
                    break

            if archive_path and internal_path:
                try:
                    from atbcmder.core.archive_drivers import get_driver
                    driver_cls = get_driver(archive_path)
                    driver = driver_cls(archive_path, "r")
                    try:
                        if cancel_check and cancel_check():
                            return None
                        members = driver.get_members()
                        prefix = internal_path.rstrip("/") + "/"
                        dir_members = [
                            m for m in members
                            if m.name.startswith(prefix) or m.name.rstrip("/") == internal_path.rstrip("/")
                        ]

                        target_member = None
                        for m in members:
                            if m.name.rstrip("/") == internal_path.rstrip("/"):
                                target_member = m
                                break

                        if cancel_check and cancel_check():
                            return None

                        if target_member and not getattr(target_member, "is_dir", False):
                            driver.extract_member(target_member, session_dir)
                            dest_file = os.path.join(session_dir, target_member.name)
                            if os.path.exists(dest_file):
                                return dest_file
                            dest_file_base = os.path.join(session_dir, os.path.basename(internal_path))
                            if os.path.exists(dest_file_base):
                                return dest_file_base
                        elif dir_members:
                            driver.extract_members(dir_members, session_dir)
                            dest_dir = os.path.join(session_dir, internal_path.rstrip("/"))
                            if os.path.exists(dest_dir):
                                return dest_dir
                            dest_dir_base = os.path.join(session_dir, os.path.basename(internal_path.rstrip("/")))
                            if os.path.exists(dest_dir_base):
                                return dest_dir_base
                    finally:
                        driver.close()
                except Exception as ex:
                    logger.error("Failed to extract archive member %s: %s", vfs_path, ex)

        if cancel_check and cancel_check():
            return None

        # Fallback to VFSManager / network VFS
        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            from atbcmder.core.stream_copy_worker import CancelledError, stream_copy_file
            vm = VFSManager.get_instance()
            fs, clean_path = vm.get_fs(vfs_path)
            basename = os.path.basename(clean_path.rstrip("/")) or "downloaded_file"
            dest_file = os.path.join(session_dir, basename)

            def _progress_cb(_delta: int) -> None:
                if cancel_check and cancel_check():
                    raise CancelledError()

            stream_copy_file(
                fs,
                clean_path,
                vm._local_fs,
                dest_file,
                progress_callback=_progress_cb if cancel_check else None,
            )
            if os.path.exists(dest_file):
                return dest_file
        except Exception as ex:
            if type(ex).__name__ == "CancelledError":
                return None
            logger.error("VFSManager extraction failed for %s: %s", vfs_path, ex)

        return None

    @classmethod
    def _extract_vfs_entries_in_background(
        cls,
        vfs_entries: list[FileEntry],
        session_dir: str,
        parent_widget: QWidget | None = None,
    ) -> tuple[list[str], bool]:
        """Extract *vfs_entries* off the GUI thread behind a cancellable progress dialog."""
        app = QApplication.instance()
        if app is None:
            paths: list[str] = []
            for entry in vfs_entries:
                extracted = cls.extract_vfs_file(entry.path, session_dir)
                if extracted and os.path.exists(extracted):
                    paths.append(extracted)
            return paths, False

        dlg = QProgressDialog(
            tr("Extracting archive..."),
            tr("Cancel"),
            0,
            max(1, len(vfs_entries)),
            parent_widget,
        )
        dlg.setWindowTitle(tr("Extract Files for Drag & Drop"))
        dlg.setWindowModality(Qt.WindowModality.WindowModal if parent_widget else Qt.WindowModality.ApplicationModal)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setMinimumDuration(0)

        worker = _VfsDragExtractWorker(vfs_entries, session_dir)
        loop = QEventLoop(parent_widget)
        done = {"finished": False}

        def _on_progress(cur: int, total: int, label: str) -> None:
            dlg.setMaximum(max(1, total))
            dlg.setValue(cur)
            dlg.setLabelText(label)

        def _on_done(_paths: list[str]) -> None:
            done["finished"] = True
            loop.quit()

        def _on_cancel() -> None:
            worker.cancel()
            loop.quit()

        worker.progress.connect(_on_progress)
        worker.finished_signal.connect(_on_done)
        dlg.canceled.connect(_on_cancel)

        dlg.show()
        finished = False
        try:
            if not worker.cancelled:
                worker.start()
                if not worker.cancelled and not done["finished"] and not worker.isFinished():
                    loop.exec()
        finally:
            try:
                dlg.canceled.disconnect(_on_cancel)
            except (RuntimeError, TypeError):
                pass
            dlg.close()
            dlg.deleteLater()
            if done["finished"] or worker.isFinished():
                finished = worker.wait(5000)
            if finished:
                worker.deleteLater()
            else:
                worker.cancel()
                delete_thread_when_finished(worker)

        if worker.cancelled:
            # A partial extraction can be large: never delete it on the UI thread.
            _remove_tree_in_background(session_dir)
            return [], True
        return list(worker.extracted_paths), False

    @classmethod
    def resolve_local_paths(
        cls,
        entries: list[FileEntry],
        parent_widget: QWidget | None = None,
    ) -> list[str]:
        """Convert a list of FileEntries to local filesystem paths.
        Extracts VFS entries in a cancellable background worker, prompting if total size >= 100MB."""
        local_paths: list[str] = []
        vfs_entries: list[FileEntry] = []
        vfs_total_size: int = 0

        for entry in entries:
            if entry.path.startswith("search://"):
                continue
            if entry.path.startswith("file://"):
                local_file = QUrl(entry.path).toLocalFile()
                if local_file:
                    local_paths.append(local_file)
            elif not cls._is_vfs_uri(entry.path):
                local_paths.append(entry.path)
            else:
                vfs_entries.append(entry)
                vfs_total_size += max(0, entry.size)

        if not vfs_entries:
            return local_paths

        # Large VFS file confirmation
        if vfs_total_size >= cls.LARGE_FILE_THRESHOLD_BYTES:
            size_mb = vfs_total_size / (1024 * 1024)
            count = len(vfs_entries)
            title = tr("Extract Files for Drag & Drop")
            msg = (
                safe_tr("The selected %d virtual file(s) total %.1f MB.\n"
                    "Dragging to an external application requires extracting them to a temporary folder first.\n\n"
                    "Do you want to extract and continue?", count, size_mb)
            )
            res = QMessageBox.question(
                parent_widget,
                title,
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if res != QMessageBox.StandardButton.Yes:
                return []

        session_id = str(uuid.uuid4())[:8]
        session_dir = os.path.join(cls.get_cache_root(), session_id)

        extracted, cancelled = cls._extract_vfs_entries_in_background(
            vfs_entries,
            session_dir,
            parent_widget=parent_widget,
        )
        if cancelled:
            return []
        local_paths.extend(extracted)
        return local_paths

    @classmethod
    def create_mime_data(cls, paths: list[str]) -> QMimeData:
        """Create QMimeData with file URLs (text/uri-list) matching standard macOS Finder drag."""
        mime_data = QMimeData()
        urls = [QUrl.fromLocalFile(p) for p in paths]
        mime_data.setUrls(urls)
        return mime_data

    @classmethod
    def create_drag_pixmap(cls, paths: list[str], view: QWidget) -> tuple[QPixmap, QPoint]:
        """Generate high-DPI drag preview pixmap (128x128) with count badge for multi-file drags."""
        count = len(paths)
        pixmap = None
        dpr = view.devicePixelRatioF() if hasattr(view, "devicePixelRatioF") else 1.0
        target_px = int(128 * dpr)

        if count == 1:
            try:
                cfg = Config()
                if hasattr(cfg, "clipboard_service") and cfg.clipboard_service and cfg.clipboard_service.finder:
                    pixmap = cfg.clipboard_service.finder.get_file_icon_pixmap(paths[0], target_px)
            except Exception:
                pixmap = None

        if not pixmap or pixmap.isNull():
            pixmap = view.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon).pixmap(target_px, target_px)

        # Constrain base pixmap size to 128x128 logical px
        if pixmap and not pixmap.isNull():
            if pixmap.width() > target_px or pixmap.height() > target_px:
                pixmap = pixmap.scaled(
                    target_px,
                    target_px,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            pixmap.setDevicePixelRatio(dpr)

        if count > 1:
            base_w, base_h = 144, 136
            badge_pixmap = QPixmap(int(base_w * dpr), int(base_h * dpr))
            badge_pixmap.setDevicePixelRatio(dpr)
            badge_pixmap.fill(Qt.GlobalColor.transparent)

            painter = QPainter(badge_pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)

            # Draw base file icon (128x128 logical)
            if pixmap and not pixmap.isNull():
                painter.drawPixmap(0, 8, 128, 128, pixmap)

            # Draw count badge
            text = str(count) if count < 100 else "99+"
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(14)
            painter.setFont(font)

            badge_w = max(26, 16 + len(text) * 9)
            badge_h = 22
            badge_x = base_w - badge_w
            badge_y = 0

            path = QPainterPath()
            path.addRoundedRect(badge_x, badge_y, badge_w, badge_h, badge_h / 2, badge_h / 2)
            painter.fillPath(path, QColor(0, 122, 255, 230))  # macOS blue badge

            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(
                int(badge_x), int(badge_y), int(badge_w), int(badge_h),
                int(Qt.AlignmentFlag.AlignCenter),
                text,
            )
            painter.end()
            pixmap = badge_pixmap
            hot_spot = QPoint(64, 72)
        else:
            hot_spot = QPoint(64, 64)

        return pixmap, hot_spot

    @classmethod
    def start_drag(
        cls,
        view: QAbstractItemView,
        supported_actions: Qt.DropAction = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction,
    ) -> Qt.DropAction:
        """Main entry point to initiate a drag operation from a view."""
        entries = cls.resolve_drag_entries(view)
        if not entries:
            return Qt.DropAction.IgnoreAction

        paths = cls.resolve_local_paths(entries, parent_widget=view.window())
        if not paths:
            return Qt.DropAction.IgnoreAction

        mime_data = cls.create_mime_data(paths)
        drag = QDrag(view)
        drag.setMimeData(mime_data)

        pixmap, hot_spot = cls.create_drag_pixmap(paths, view)
        if pixmap and not pixmap.isNull():
            drag.setPixmap(pixmap)
            drag.setHotSpot(hot_spot)

        default_action = Qt.DropAction.CopyAction
        return drag.exec(supported_actions, default_action)
