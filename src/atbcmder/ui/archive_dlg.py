"""
Archive Dialog (cm_PackFiles, cm_ExtractFiles / fpackdlg.pas, fextractdlg.pas).
Supports packaging selected files to ZIP/TAR formats and extracting them in background threads.
"""
from __future__ import annotations

import os
import stat
import time
import warnings
import weakref
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtCore import QEvent, QThread, Qt, Signal, QMutex, QWaitCondition
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QProgressBar, QGroupBox, QMessageBox,
    QFileDialog, QDialogButtonBox, QFormLayout, QListWidget, QCheckBox
)

from ..core.i18n import on_language_changed, safe_tr, tr
from atbcmder.core.archive_drivers import get_driver, is_7z_supported, is_rar_pack_supported
from atbcmder.core.operation_log import LogCategory, LogStatus, log_operation
from atbcmder.utils.qt_utils import retire_cancelled_thread
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .in_window_feedback import notify_in_window

# How long Stop/Close may block the GUI thread before a cancelled worker is
# left to finish on its own (issue #231).
_STOP_WAIT_MS = 250


def _disconnect_quietly(signal, slot) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            signal.disconnect(slot)
        except (RuntimeError, TypeError):
            pass


# Compression-level combo labels (user-visible). Order matches self.level_combo indices.
_LEVEL_LABELS = ["Normal (Deflated)", "Store", "Fast", "Maximum"]
# Pack formats whose driver encrypts with the password field.
_PASSWORD_FORMATS = ("ZIP", "RAR")

class PackWorker(QThread):
    """Background worker for archiving files."""
    progress = Signal(str, int, int)  # current file, current_work, total_work
    finished_pack = Signal(bool, str)
    conflict_detected = Signal(str)

    def __init__(
        self,
        sources: list[str],
        dest_archive: str,
        compression_level: int = -1,
        password: str = None,
        separate_archives: bool = False,
        dest_dir: str = "",
        archive_ext: str = ".zip",
    ) -> None:
        super().__init__()
        self.sources = sources
        self.dest_archive = dest_archive
        self.compression_level = compression_level
        self.password = password
        self.separate_archives = separate_archives
        self.dest_dir = dest_dir
        self.archive_ext = archive_ext
        self._cancelled = False
        self._mutex = QMutex()
        self._cond = QWaitCondition()
        self._conflict_resolution = -1
        self._overwrite_all = False
        self._skip_all = False

    def cancel(self) -> None:
        self._cancelled = True
        self.resolve_conflict(4)

    def resolve_conflict(self, resolution: int) -> None:
        self._mutex.lock()
        self._conflict_resolution = resolution
        self._cond.wakeAll()
        self._mutex.unlock()

    def _check_collision(self, dest_archive: str) -> tuple[str, bool]:
        if not os.path.lexists(dest_archive):
            return dest_archive, True
        if self._overwrite_all:
            return dest_archive, True
        if self._skip_all:
            return dest_archive, False

        self._mutex.lock()
        self._conflict_resolution = -1
        self._mutex.unlock()

        self.conflict_detected.emit(dest_archive)

        self._mutex.lock()
        while self._conflict_resolution == -1 and not self._cancelled:
            self._cond.wait(self._mutex)
        res = self._conflict_resolution
        self._mutex.unlock()

        if self._cancelled or res == 4:
            self.cancel()
            return dest_archive, False
        elif res == 0:
            return dest_archive, True
        elif res == 1:
            return dest_archive, False
        elif res == 2:
            self._overwrite_all = True
            return dest_archive, True
        elif res == 3:
            self._skip_all = True
            return dest_archive, False
        elif res == 5:
            base, ext = os.path.splitext(dest_archive)
            for multi_ext in [".tar.gz", ".tar.bz2", ".tar.xz"]:
                if dest_archive.lower().endswith(multi_ext):
                    base = dest_archive[:-len(multi_ext)]
                    ext = multi_ext
                    break
            counter = 1
            candidate = f"{base}_{counter}{ext}"
            while os.path.lexists(candidate):
                counter += 1
                candidate = f"{base}_{counter}{ext}"
            return candidate, True
        return dest_archive, True

    def _collect_source_items(self, src: str) -> list[tuple[str, str, int]]:
        src = os.path.normpath(src)
        items: list[tuple[str, str, int]] = []
        if os.path.isdir(src) and not os.path.islink(src):
            for root, dirs, files in os.walk(src):
                symlink_dirs = []
                for d in list(dirs):
                    d_path = os.path.join(root, d)
                    if os.path.islink(d_path):
                        dirs.remove(d)
                        symlink_dirs.append(d)

                regular_or_link_files: list[str] = []
                for file in files:
                    full_path = os.path.join(root, file)
                    try:
                        st = os.lstat(full_path)
                    except OSError:
                        st = None
                    if st is not None and not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                        log_operation(
                            f"Skipped special file {full_path}",
                            [LogCategory.PACK_UNPACK],
                            LogStatus.ERROR,
                        )
                        continue
                    regular_or_link_files.append(file)
                    rel_path = os.path.relpath(full_path, os.path.dirname(src))
                    sz = st.st_size if (st is not None and stat.S_ISREG(st.st_mode)) else 0
                    items.append((full_path, rel_path, sz))

                if not dirs and not regular_or_link_files and not symlink_dirs:
                    rel_path = os.path.relpath(root, os.path.dirname(src)).replace('\\', '/')
                    if not rel_path.endswith('/'):
                        rel_path += '/'
                    items.append((root, rel_path, 0))

                for sd in symlink_dirs:
                    full_path = os.path.join(root, sd)
                    rel_path = os.path.relpath(full_path, os.path.dirname(src))
                    items.append((full_path, rel_path, 0))
        else:
            try:
                st = os.lstat(src)
            except OSError:
                st = None
            if st is not None and not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                log_operation(
                    f"Skipped special file {src}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.ERROR,
                )
                return items
            sz = st.st_size if (st is not None and stat.S_ISREG(st.st_mode)) else 0
            items.append((src, os.path.basename(src), sz))
        return items

    def _emit_progress_throttled(self, filename: str, current: int, total: int, last_time: float) -> float:
        now = time.monotonic()
        if current == 0 or current >= total or (now - last_time) >= 0.03 or total <= 100:
            self.progress.emit(filename, current, total)
            return now
        return last_time

    def _run_single(self) -> None:
        try:
            final_archive, should_proceed = self._check_collision(self.dest_archive)
            if not should_proceed or self._cancelled:
                self.finished_pack.emit(False, tr("Cancelled."))
                return

            all_items: list[tuple[str, str, int]] = []
            for src in self.sources:
                all_items.extend(self._collect_source_items(src))

            total_items = max(len(all_items), 1)
            total_bytes = sum(sz for _, _, sz in all_items)
            use_bytes = total_bytes > 0
            total_work = total_bytes if use_bytes else total_items

            driver_cls = get_driver(final_archive)
            driver = driver_cls(final_archive, "w", self.compression_level, password=self.password)
            if hasattr(driver, "cancel_check"):
                driver.cancel_check = lambda: self._cancelled
            processed_work = 0
            last_time = 0.0

            def on_chunk(chunk_len: int) -> None:
                nonlocal processed_work, last_time
                if use_bytes:
                    processed_work += chunk_len
                    last_time = self._emit_progress_throttled(os.path.basename(full_path), processed_work, total_work, last_time)

            try:
                failed_files: list[str] = []
                added_count = 0
                for idx, (full_path, rel_path, file_size) in enumerate(all_items):
                    if self._cancelled: break
                    current = processed_work if use_bytes else idx
                    last_time = self._emit_progress_throttled(os.path.basename(full_path), current, total_work, last_time)
                    file_start_bytes = processed_work
                    try:
                        driver.add_file(full_path, rel_path, progress_callback=on_chunk)
                        added_count += 1
                    except (FileNotFoundError, PermissionError) as e:
                        failed_files.append(f"{os.path.basename(full_path)}: {e}")
                        log_operation(
                            f"Pack file warning {full_path}: {e}",
                            [LogCategory.PACK_UNPACK],
                            LogStatus.ERROR,
                        )
                    except Exception as e:
                        failed_files.append(f"{os.path.basename(full_path)}: {e}")
                        log_operation(
                            f"Pack warning {full_path}: {e}",
                            [LogCategory.PACK_UNPACK],
                            LogStatus.ERROR,
                        )
                    if use_bytes:
                        if processed_work < file_start_bytes + file_size:
                            processed_work = file_start_bytes + file_size
                    else:
                        processed_work += 1
            finally:
                driver.close()

            if self._cancelled:
                if os.path.exists(final_archive):
                    try:
                        os.remove(final_archive)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                self.finished_pack.emit(False, tr("Cancelled."))
            elif failed_files:
                if added_count == 0 and all_items and os.path.exists(final_archive):
                    try:
                        os.remove(final_archive)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                summary = "\n".join(failed_files[:5])
                if len(failed_files) > 5:
                    summary += f"\n... (+{len(failed_files) - 5})"
                log_operation(
                    f"Pack to file {final_archive} had {len(failed_files)} failure(s)",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.ERROR,
                )
                self.finished_pack.emit(
                    False,
                    safe_tr("Failed: %s", summary),
                )
            else:
                self.progress.emit(os.path.basename(final_archive), total_work, total_work)
                log_operation(
                    f"Pack to file {final_archive}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.SUCCESS,
                )
                self.finished_pack.emit(True, safe_tr("Successfully created archive: %s", os.path.basename(final_archive)))
        except Exception as e:
            log_operation(
                f"Pack to file {self.dest_archive}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            self.finished_pack.emit(False, str(e))

    def _run_separate(self) -> None:
        total_sources = len(self.sources)
        created_archives: list[str] = []
        failed_count = 0
        failed_details: list[str] = []
        current_archive: str | None = None
        used_archive_names: set[str] = set()

        try:
            os.makedirs(self.dest_dir, exist_ok=True)
            sources_with_items: list[tuple[str, list[tuple[str, str, int]]]] = []
            total_items = 0
            total_bytes = 0
            for src in self.sources:
                items = self._collect_source_items(src)
                sources_with_items.append((src, items))
                total_items += len(items)
                total_bytes += sum(sz for _, _, sz in items)

            if total_items == 0:
                total_items = 1

            use_bytes = total_bytes > 0
            total_work = total_bytes if use_bytes else total_items
            processed_work = 0
            last_time = 0.0

            for src_idx, (src, items) in enumerate(sources_with_items):
                if self._cancelled:
                    break

                if os.path.isdir(src) and not os.path.islink(src):
                    base_name = os.path.basename(os.path.normpath(src)) or f"archive_{src_idx+1}"
                else:
                    file_name = os.path.basename(os.path.normpath(src))
                    file_stem, _ = os.path.splitext(file_name)
                    base_name = file_stem if file_stem else file_name

                candidate_base = base_name
                counter = 2
                while candidate_base.lower() in used_archive_names:
                    candidate_base = f"{base_name}_{counter}"
                    counter += 1
                used_archive_names.add(candidate_base.lower())
                base_name = candidate_base

                dest_archive = os.path.join(self.dest_dir, f"{base_name}{self.archive_ext}")

                final_archive, should_proceed = self._check_collision(dest_archive)
                if self._cancelled:
                    break
                if not should_proceed:
                    item_bytes = sum(sz for _, _, sz in items)
                    processed_work += item_bytes if use_bytes else len(items)
                    continue

                current_archive = final_archive

                try:
                    driver_cls = get_driver(final_archive)
                    driver = driver_cls(final_archive, "w", self.compression_level, password=self.password)
                    if hasattr(driver, "cancel_check"):
                        driver.cancel_check = lambda: self._cancelled
                    archive_failed_files: list[str] = []
                    archive_added = 0
                    try:
                        for full_path, rel_path, file_size in items:
                            if self._cancelled:
                                break
                            display_name = f"[{src_idx+1}/{total_sources}] {os.path.basename(full_path)}"
                            current = processed_work if use_bytes else processed_work
                            last_time = self._emit_progress_throttled(display_name, current, total_work, last_time)
                            file_start = processed_work

                            def on_chunk(chunk_len: int, name: str = display_name) -> None:
                                nonlocal processed_work, last_time
                                if use_bytes:
                                    processed_work += chunk_len
                                    last_time = self._emit_progress_throttled(name, processed_work, total_work, last_time)

                            try:
                                driver.add_file(full_path, rel_path, progress_callback=on_chunk)
                                archive_added += 1
                            except (FileNotFoundError, PermissionError) as e:
                                archive_failed_files.append(f"{os.path.basename(full_path)}: {e}")
                                log_operation(
                                    f"Pack file warning {full_path}: {e}",
                                    [LogCategory.PACK_UNPACK],
                                    LogStatus.ERROR,
                                )
                            except Exception as e:
                                archive_failed_files.append(f"{os.path.basename(full_path)}: {e}")
                                log_operation(
                                    f"Pack warning {full_path}: {e}",
                                    [LogCategory.PACK_UNPACK],
                                    LogStatus.ERROR,
                                )
                            if use_bytes:
                                if processed_work < file_start + file_size:
                                    processed_work = file_start + file_size
                            else:
                                processed_work += 1
                    finally:
                        driver.close()

                    if self._cancelled:
                        if os.path.exists(final_archive):
                            try:
                                os.remove(final_archive)
                            except OSError:  # best-effort cleanup; the operation's own result is already reported
                                pass
                        break

                    if archive_failed_files:
                        failed_count += 1
                        failed_details.extend(archive_failed_files)
                        if archive_added == 0 and items and os.path.exists(final_archive):
                            try:
                                os.remove(final_archive)
                            except OSError:  # best-effort cleanup; the operation's own result is already reported
                                pass
                        else:
                            created_archives.append(final_archive)
                    else:
                        created_archives.append(final_archive)
                        log_operation(
                            f"Pack to file {final_archive}",
                            [LogCategory.PACK_UNPACK],
                            LogStatus.SUCCESS,
                        )
                except Exception as e:
                    failed_count += 1
                    if current_archive and os.path.exists(current_archive):
                        try:
                            os.remove(current_archive)
                        except OSError:  # best-effort cleanup; the operation's own result is already reported
                            pass
                    log_operation(
                        f"Pack archive error for {src}: {e}",
                        [LogCategory.PACK_UNPACK],
                        LogStatus.ERROR,
                    )
                    item_bytes = sum(sz for _, _, sz in items)
                    processed_work += item_bytes if use_bytes else len(items)
                    continue

            if self._cancelled:
                self.finished_pack.emit(False, tr("Cancelled."))
            else:
                self.progress.emit(tr("Ready."), total_work, total_work)
                if len(created_archives) > 1 and failed_count == 0:
                    msg = safe_tr("Successfully created %d archives.", len(created_archives))
                    self.finished_pack.emit(True, msg)
                elif len(created_archives) == 1 and failed_count == 0:
                    msg = safe_tr("Successfully created archive: %s", os.path.basename(created_archives[0]))
                    self.finished_pack.emit(True, msg)
                elif len(created_archives) > 0 and failed_count > 0:
                    msg = safe_tr("Completed %d archives, %d failed.", len(created_archives), failed_count)
                    if failed_details:
                        summary = "\n".join(failed_details[:5])
                        if len(failed_details) > 5:
                            summary += f"\n... (+{len(failed_details) - 5})"
                        msg = f"{msg}\n{summary}"
                    self.finished_pack.emit(True, msg)
                elif len(created_archives) == 0 and failed_count > 0:
                    msg = safe_tr("All %d archive operations failed.", failed_count)
                    if failed_details:
                        summary = "\n".join(failed_details[:5])
                        if len(failed_details) > 5:
                            summary += f"\n... (+{len(failed_details) - 5})"
                        msg = f"{msg}\n{summary}"
                    self.finished_pack.emit(False, msg)
                else:
                    self.finished_pack.emit(False, tr("Operation stopped by user."))
        except Exception as e:
            if current_archive and os.path.exists(current_archive):
                try:
                    os.remove(current_archive)
                except OSError:  # best-effort cleanup; the operation's own result is already reported
                    pass
            log_operation(
                f"Pack separate archives: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            self.finished_pack.emit(False, str(e))

    def run(self) -> None:
        if self.separate_archives:
            self._run_separate()
        else:
            self._run_single()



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
            from atbcmder.core.archive_drivers import SevenZipDriver
            driver_cls = get_driver(self.archive_path)
            driver = driver_cls(self.archive_path, "r", password=self.password)
            
            try:
                members = driver.get_members()
                total = max(len(members), 1)
                
                skip_all = False
                overwrite_all = self.overwrite_by_default
                is_batch = isinstance(driver, SevenZipDriver)
                
                approved_members = []
                for idx, member in enumerate(members):
                    if self._cancelled:
                        break
                    
                    raw_name = member.name if isinstance(getattr(member, "name", None), str) else str(getattr(member, "name", ""))
                    name = os.path.relpath(os.path.normpath(os.path.join('/', raw_name)), '/')
                    self.progress.emit(name, idx, total)
                    
                    dest_path = os.path.join(self.dest_dir, name)
                    if os.path.lexists(dest_path) and (
                        os.path.islink(dest_path) or not os.path.isdir(dest_path)
                    ):
                        if skip_all:
                            continue
                        if not overwrite_all:
                            self._mutex.lock()
                            self._conflict_resolution = -1
                            self._mutex.unlock()
                            
                            self.conflict_detected.emit(name)
                            
                            self._mutex.lock()
                            while self._conflict_resolution == -1 and not self._cancelled:
                                self._cond.wait(self._mutex)
                            res = self._conflict_resolution
                            self._mutex.unlock()
                            
                            if self._cancelled or res == 4: # Cancel
                                self._cancelled = True
                                break
                            elif res == 1: # Skip
                                continue
                            elif res == 3: # Skip All
                                skip_all = True
                                continue
                            elif res == 2: # Overwrite All
                                overwrite_all = True
                            elif res == 5: # Auto Rename
                                base, ext = os.path.splitext(name)
                                counter = 1
                                new_name = f"{base}_{counter}{ext}"
                                while os.path.lexists(os.path.join(self.dest_dir, new_name)):
                                    counter += 1
                                    new_name = f"{base}_{counter}{ext}"
                                member.name = new_name
                                if hasattr(member, "original_obj"):
                                    if hasattr(member.original_obj, "filename"):
                                        member.original_obj.filename = new_name
                                    elif hasattr(member.original_obj, "name"):
                                        member.original_obj.name = new_name
                    
                    if is_batch:
                        approved_members.append(member)
                    else:
                        driver.extract_member(member, self.dest_dir)
                        self.progress.emit(name, idx + 1, total)
                    
                if not self._cancelled and is_batch and approved_members:
                    driver.extract_members(approved_members, self.dest_dir)
                    self.progress.emit(os.path.basename(self.archive_path), total, total)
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
            try:
                members = [m.name for m in driver.get_members()]
            finally:
                driver.close()
            self.preview_loaded.emit(members)
        except Exception as e:
            self.preview_failed.emit(str(e))


class ArchiveDialog(QDialog):
    """
    Archive Pack/Extract Dialog mimicking fpackdlg.pas/fextractdlg.pas.

    Two-phase UX:
      1. Configuration phase  — user sets parameters, clicks Start.
      2. Execution phase      — progress bar visible; Background/Stop buttons shown.
         Clicking Background hides the dialog and registers a mini-progress indicator
         in the right panel's drive bar (reuses main_window background machinery).
    """

    # Signals for compatibility with main_window _add_background_indicator / _restore_bg_dialog.
    background_requested = Signal()
    cancel_requested = Signal()
    # pause/resume are no-ops for archive workers but declared for generic wiring.
    pause_requested = Signal()
    resume_requested = Signal()

    # progress_updated(bytes_done, bytes_total, current_file) drives the mini progress bar.
    progress_updated = Signal(float, float, str)
    def __init__(self, sources: list[str], dest_dir: str, extract_mode: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.sources = sources
        self.dest_dir = dest_dir
        self.extract_mode = extract_mode
        self.setWindowTitle(tr("Extract Files") if extract_mode else tr("Pack Files"))
        self.resize(500, 280)
        self.worker = None
        self.preview_worker: PreviewWorker | None = None
        # A cancelled worker that is still running; Start stays disabled until
        # its native finished() so two jobs never overlap (issue #231).
        self._stopping_worker = None
        self._is_backgrounded: bool = False
        self._worker_completed: bool = False
        self._active_conflict_msg: QMessageBox | None = None
        self._status_state: tuple[str, object] = ("ready", "")
        dlg_ref = weakref.ref(self)
        active = [True]

        def _on_lang(_lang: str) -> None:
            dlg = dlg_ref()
            if dlg is not None and shiboken_is_valid(dlg):
                dlg.retranslate_ui()

        unsub = on_language_changed(_on_lang)

        def _disconnect_i18n(*_args: object) -> None:
            if active[0]:
                active[0] = False
                unsub()

        self._unsubscribe_i18n = _disconnect_i18n
        self.destroyed.connect(_disconnect_i18n)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            symbol_name="downloads" if extract_mode else "empty_box",
            title=tr("Extract Files") if extract_mode else tr("Pack Files"),
            parent=self,
        )
        layout.addWidget(self._header_bar)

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
            self.preview_list.setAlternatingRowColors(True)
            self.label_preview = QLabel(tr("Preview Contents:"))
            io_form.addRow(self.label_preview, self.preview_list)
            
            self.password_input = QLineEdit(self)
            self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.password_input.setPlaceholderText(tr("Optional, for encrypted archives"))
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
                "rar": ("RAR", ".rar"),
            }
            fmt_label, ext = fmt_map.get(default_fmt, ("ZIP", ".zip"))
            if fmt_label == "7Z" and not is_7z_supported():
                fmt_label, ext = ("ZIP", ".zip")
            self._rar_pack_ok = is_rar_pack_supported()
            if fmt_label == "RAR" and not self._rar_pack_ok:
                fmt_label, ext = ("ZIP", ".zip")

            default_name = os.path.basename(sources[0]) if sources else "archive"
            default_archive = os.path.join(dest_dir, f"{default_name}{ext}")
            self._single_archive_path = default_archive
            self.archive_input.setText(default_archive)
            self.label_create_archive = QLabel(tr("Create archive file:"))
            io_form.addRow(self.label_create_archive, archive_layout)

            self.format_combo = QComboBox(self)
            formats = ["ZIP", "TAR", "TAR.GZ", "TAR.BZ2", "TAR.XZ"]
            if is_7z_supported(): formats.append("7Z")
            formats.append("RAR")
            self.format_combo.addItems(formats)
            if not self._rar_pack_ok:
                # Keep RAR visible so users learn how to enable it, but not selectable.
                rar_item = self.format_combo.model().item(self.format_combo.findText("RAR"))
                if rar_item is not None:
                    rar_item.setEnabled(False)
            self._apply_rar_format_tooltip()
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
            self.password_input.setPlaceholderText(tr("Optional (ZIP and RAR only)"))
            self.label_password = QLabel(tr("Password:"))
            io_form.addRow(self.label_password, self.password_input)

            self.password_input.setEnabled(fmt_label in _PASSWORD_FORMATS)

            self.cb_separate_archives = QCheckBox(tr("Create separate archive for each selected file/folder"), self)
            has_multiple = len(sources) > 1
            self.cb_separate_archives.setEnabled(has_multiple)
            self.cb_separate_archives.toggled.connect(self._on_separate_archives_toggled)
            io_form.addRow(self.cb_separate_archives)

        layout.addWidget(self.io_group)

        # Progress and controls
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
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

        # Background button — visible only during execution phase (mirrors copy dialog UX).
        self.bg_btn = QPushButton(tr("Background"), self)
        self.bg_btn.setVisible(False)
        self.bg_btn.clicked.connect(self.background_requested.emit)

        self.btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.btn_box.rejected.connect(self.reject)

        self.btn_layout.addWidget(self.start_btn)
        self.btn_layout.addWidget(self.stop_btn)
        self.btn_layout.addWidget(self.bg_btn)
        self.btn_layout.addStretch()
        self.btn_layout.addWidget(self.btn_box)

        from .rich_tooltip import attach_rich_tooltip
        attach_rich_tooltip(self.start_btn, "dlg_archive_start")

        layout.addWidget(make_hairline_divider(self))
        layout.addLayout(self.btn_layout)

        self.start_btn.setFocus()
        if not extract_mode:
            self.adjustSize()
            self.resize(max(500, self.width()), self.sizeHint().height())

    def _cleanup_i18n(self, *_args: object) -> None:
        unsub = getattr(self, "_unsubscribe_i18n", None)
        if unsub is not None:
            self._unsubscribe_i18n = None
            unsub()

    def _set_status_state(self, state: str, payload: object = "") -> None:
        self._status_state = (state, payload)
        self._apply_status_text()

    def _apply_status_text(self) -> None:
        state, payload = self._status_state
        if state == "extracting":
            self.status_lbl.setText(tr("Extracting archive..."))
        elif state == "packing":
            self.status_lbl.setText(tr("Packing files..."))
        elif state == "processing":
            self.status_lbl.setText(safe_tr("Processing: %s", str(payload)))
        elif state == "failed":
            self.status_lbl.setText(tr("Operation failed."))
        elif state == "stopping":
            self.status_lbl.setText(tr("Stopping..."))
        elif state == "stopped":
            self.status_lbl.setText(tr("Operation stopped by user."))
        elif state == "cancelled":
            self.status_lbl.setText(tr("Cancelled."))
        elif state == "raw":
            self.status_lbl.setText(str(payload))
        else:
            self.status_lbl.setText(tr("Ready."))

    def _apply_rar_format_tooltip(self) -> None:
        """Explain on the RAR format entry why it cannot be chosen."""
        if self.extract_mode or not hasattr(self, "format_combo"):
            return
        idx = self.format_combo.findText("RAR")
        if idx < 0:
            return
        tip = ""
        if not self._rar_pack_ok:
            from atbcmder.platform.macos_sandbox import is_sandboxed
            if is_sandboxed():
                tip = tr("Creating RAR archives is not available in the App Store version.")
            else:
                tip = tr("To create RAR archives, install the rar tool (for example with \"brew install rar\") "
                         "or set its path in Preferences > Packer.")
        self.format_combo.setItemData(idx, tip, Qt.ItemDataRole.ToolTipRole)

    def _get_current_ext(self) -> str:
        fmt = self.format_combo.currentText()
        ext_map = {"ZIP": ".zip", "TAR": ".tar", "TAR.GZ": ".tar.gz", "TAR.BZ2": ".tar.bz2", "TAR.XZ": ".tar.xz", "7Z": ".7z", "RAR": ".rar"}
        return ext_map.get(fmt, ".zip")

    def _on_separate_archives_toggled(self, checked: bool) -> None:
        ext = self._get_current_ext()
        if checked:
            current_text = self.archive_input.text()
            if not current_text.endswith(f"*{ext}"):
                self._single_archive_path = current_text
            dest = self.dest_dir or os.path.dirname(current_text) or "."
            self.archive_input.setText(os.path.join(dest, f"*{ext}"))
        else:
            dest = self.dest_dir or os.path.dirname(self._single_archive_path) or "."
            restored = self._single_archive_path
            for old_ext in [".zip", ".tar.gz", ".tar.bz2", ".tar.xz", ".tar", ".7z", ".rar"]:
                if restored.endswith(old_ext):
                    restored = restored[:-len(old_ext)]
                    break
            self.archive_input.setText(f"{restored}{ext}")

    def _browse_archive(self) -> None:
        if self.extract_mode:
            filename, _ = QFileDialog.getOpenFileName(self, tr("Select Archive"), self.archive_input.text(), tr("Archives (*.zip *.tar *.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.txz *.7z *.rar)"))
            if filename:
                self.archive_input.setText(filename)
                self._load_preview(filename)
        elif hasattr(self, "cb_separate_archives") and self.cb_separate_archives.isChecked():
            curr_dir = self.dest_dir or os.path.dirname(self.archive_input.text())
            dir_path = QFileDialog.getExistingDirectory(self, tr("Select Destination Directory"), curr_dir)
            if dir_path:
                self.dest_dir = dir_path
                ext = self._get_current_ext()
                self.archive_input.setText(os.path.join(dir_path, f"*{ext}"))
        else:
            filename, _ = QFileDialog.getSaveFileName(self, tr("Save Archive"), self.archive_input.text(), tr("All Files (*)"))
            if filename:
                self.archive_input.setText(filename)
                self._single_archive_path = filename

    def _retire_preview_worker(self) -> None:
        worker = self.preview_worker
        if worker is None:
            return
        self.preview_worker = None
        _disconnect_quietly(worker.preview_loaded, self._on_preview_loaded)
        _disconnect_quietly(worker.preview_failed, self._on_preview_failed)
        # Listing members cannot be interrupted; keep the thread alive until it ends.
        retire_cancelled_thread(worker, 0)

    def _load_preview(self, archive_path: str) -> None:
        self._retire_preview_worker()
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
        self.preview_list.addItem(safe_tr("Cannot preview: %s", error))

    def _browse_dest(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Select Destination Directory"), self.dest_input.text())
        if path:
            self.dest_input.setText(path)

    def _on_format_changed(self, index: int) -> None:
        current_path = self.archive_input.text()
        base = current_path
        for ext in [".zip", ".tar.gz", ".tar.bz2", ".tar.xz", ".tar", ".7z", ".rar"]:
            if base.endswith(ext):
                base = base[:-len(ext)]
                break
            
        fmt = self.format_combo.currentText()
        ext_map = {"ZIP": ".zip", "TAR": ".tar", "TAR.GZ": ".tar.gz", "TAR.BZ2": ".tar.bz2", "TAR.XZ": ".tar.xz", "7Z": ".7z", "RAR": ".rar"}
        new_ext = ext_map.get(fmt, ".zip")
        self.archive_input.setText(f"{base}{new_ext}")

        if hasattr(self, "_single_archive_path"):
            single_base = self._single_archive_path
            for ext in [".zip", ".tar.gz", ".tar.bz2", ".tar.xz", ".tar", ".7z", ".rar"]:
                if single_base.endswith(ext):
                    single_base = single_base[:-len(ext)]
                    break
            self._single_archive_path = f"{single_base}{new_ext}"

        if not self.extract_mode and hasattr(self, 'password_input'):
            self.password_input.setEnabled(fmt in _PASSWORD_FORMATS)

    def _on_start(self) -> None:
        if self._stopping_worker is not None:
            return  # the stopped job is still winding down
        self._is_backgrounded = False
        self._worker_completed = False
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        # Disable Close button during execution so only Stop and Background are active.
        self.btn_box.setEnabled(False)
        # Show Background button now that execution is running (mirrors copy dialog UX).
        self.bg_btn.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        # Hide configuration UI to give more room to progress information.
        self.io_group.setVisible(False)
        self.adjustSize()

        if self.extract_mode:
            pwd = self.password_input.text()
            if pwd == "": pwd = None
            self._set_status_state("extracting")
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
            self._set_status_state("packing")
            lvl = self.level_combo.currentIndex() # 0: Normal, 1: Store, 2: Fast, 3: Max
            comp_level = -1
            if lvl == 1: comp_level = 0
            elif lvl == 2: comp_level = 1
            elif lvl == 3: comp_level = 9

            pwd = self.password_input.text() if self.format_combo.currentText() in _PASSWORD_FORMATS else None
            if pwd == "": pwd = None

            if hasattr(self, "cb_separate_archives") and self.cb_separate_archives.isChecked():
                text = self.archive_input.text().strip()
                if "*" in text or "?" in text:
                    target_dir = os.path.dirname(text)
                elif os.path.isdir(text):
                    target_dir = text
                else:
                    target_dir = os.path.dirname(text) or self.dest_dir
                if not target_dir:
                    target_dir = self.dest_dir or "."

                ext = self._get_current_ext()
                self.worker = PackWorker(
                    self.sources,
                    "",
                    comp_level,
                    password=pwd,
                    separate_archives=True,
                    dest_dir=target_dir,
                    archive_ext=ext,
                )
            else:
                self.worker = PackWorker(self.sources, self.archive_input.text(), comp_level, password=pwd)

            self.worker.conflict_detected.connect(self._on_conflict_detected)
            self.worker.progress.connect(self._on_progress)
            self.worker.finished_pack.connect(self._on_worker_finished)

        self.worker.start()

    def _on_conflict_detected(self, filename: str) -> None:
        worker = self.worker
        if worker is None:
            return
        parent_widget = self if self.isVisible() else (self.parentWidget() or self)
        msg = QMessageBox(parent_widget)
        msg.setWindowTitle(tr("File Conflict"))
        msg.setText(safe_tr("File already exists: %s", filename))
        msg.setInformativeText(tr("What would you like to do?"))

        # Roles drive the platform order (macOS: alternatives left, [Cancel][Skip] right);
        # Skip stays the safe default and Esc cancels.
        btn_overwrite = msg.addButton(tr("Overwrite"), QMessageBox.ButtonRole.ActionRole)
        btn_overwrite_all = msg.addButton(tr("Overwrite All"), QMessageBox.ButtonRole.ActionRole)
        btn_skip_all = msg.addButton(tr("Skip All"), QMessageBox.ButtonRole.ActionRole)
        btn_auto_rename = msg.addButton(tr("Auto Rename"), QMessageBox.ButtonRole.ActionRole)
        btn_cancel = msg.addButton(tr("Cancel"), QMessageBox.ButtonRole.RejectRole)
        btn_skip = msg.addButton(tr("Skip"), QMessageBox.ButtonRole.AcceptRole)
        msg.setDefaultButton(btn_skip)
        msg.setEscapeButton(btn_cancel)

        self._active_conflict_msg = msg
        try:
            msg.exec()
        finally:
            if self._active_conflict_msg is msg:
                self._active_conflict_msg = None

        if self.worker is not worker:
            if self.worker is None:
                worker.resolve_conflict(4)
            return

        clicked = msg.clickedButton()
        if clicked == btn_overwrite:
            worker.resolve_conflict(0)
        elif clicked == btn_skip:
            worker.resolve_conflict(1)
        elif clicked == btn_overwrite_all:
            worker.resolve_conflict(2)
        elif clicked == btn_skip_all:
            worker.resolve_conflict(3)
        elif clicked == btn_auto_rename:
            worker.resolve_conflict(5)
        else:
            worker.resolve_conflict(4)

    def _on_progress(self, filename: str, idx: int, total: int) -> None:
        self._set_status_state("processing", filename)
        if total > 0:
            pct = min(100, max(0, int((idx / total) * 100)))
            self.progress_bar.setValue(pct)
        # Emit progress_updated so the mini panel indicator (bg_ops_container) also updates.
        # Use item count as proxy for bytes_done/bytes_total (archive workers report items).
        self.progress_updated.emit(float(idx), float(max(total, 1)), filename)

    def _on_worker_finished(self, success: bool, message: str) -> None:
        self._worker_completed = True
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.bg_btn.setVisible(False)
        self.btn_box.setEnabled(True)

        if self._is_backgrounded:
            # In background mode, completion is silent on success and error dialogs
            # are handled by MainWindow._add_archive_bg_indicator to avoid double popups.
            self.progress_bar.setValue(100 if success else 0)
            self.progress_bar.setVisible(False)
            if not success:
                self.io_group.setVisible(True)
            return

        if success:
            self.progress_bar.setValue(100)
            notify_in_window(self.parentWidget() or self, message)
            self.progress_bar.setVisible(False)
            self.accept()
        else:
            self.progress_bar.setVisible(False)
            # Restore config UI so user can tweak settings and retry.
            self.io_group.setVisible(True)
            self.adjustSize()
            if message not in (tr("Cancelled."), tr("Operation stopped by user.")):
                QMessageBox.critical(self, tr("Failed"), message)
                self._set_status_state("failed")
            elif message == tr("Cancelled."):
                self._set_status_state("cancelled")
            elif message == tr("Operation stopped by user."):
                self._set_status_state("stopped")
            else:
                self._set_status_state("raw", message)

    def _retire_worker(self) -> bool:
        """Cancel the job worker and drop it; True if it is still running."""
        conflict_msg = self._active_conflict_msg
        if conflict_msg is not None:
            self._active_conflict_msg = None
            conflict_msg.reject()
        worker = self.worker
        if worker is None or not (hasattr(worker, "isRunning") and worker.isRunning()):
            return False
        self.worker = None
        for signal_name, slot in (
            ("conflict_detected", self._on_conflict_detected),
            ("progress", self._on_progress),
            ("finished_pack", self._on_worker_finished),
            ("finished_extract", self._on_worker_finished),
        ):
            signal = getattr(worker, signal_name, None)
            if signal is not None:
                _disconnect_quietly(signal, slot)
        worker.cancel()
        if retire_cancelled_thread(worker, _STOP_WAIT_MS, self._on_stopped_worker_finished):
            self._stopping_worker = worker
            return True
        return False

    def _on_stopped_worker_finished(self) -> None:
        if self._stopping_worker is None:
            return
        self._stopping_worker = None
        self.start_btn.setEnabled(True)
        self._set_status_state("stopped")

    def _on_stop(self) -> None:
        self._is_backgrounded = False
        still_running = self._retire_worker()
        self.start_btn.setEnabled(not still_running)
        self.stop_btn.setEnabled(False)
        self.bg_btn.setVisible(False)
        self.btn_box.setEnabled(True)
        self.progress_bar.setVisible(False)
        # Restore config UI so user can tweak settings and retry.
        self.io_group.setVisible(True)
        self.adjustSize()
        if still_running:
            self._set_status_state("stopping")
        else:
            self._set_status_state("stopped")

    def reject(self) -> None:
        if self.worker and hasattr(self.worker, "isRunning") and self.worker.isRunning():
            self._is_backgrounded = False
            self._retire_worker()
        self._retire_preview_worker()
        super().reject()

    def done(self, result: int) -> None:
        if not self._is_backgrounded:
            if self._worker_completed:
                worker = self.worker
                if worker is not None and hasattr(worker, "isRunning") and worker.isRunning():
                    if not worker.wait(_STOP_WAIT_MS):
                        retire_cancelled_thread(worker, 0)
            else:
                self._retire_worker()
        self._retire_preview_worker()
        self._cleanup_i18n()
        super().done(result)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.start_btn.isEnabled():
            self.start_btn.setFocus()
        elif self.stop_btn.isEnabled():
            self.stop_btn.setFocus()

    def closeEvent(self, event) -> None:
        if self.worker and hasattr(self.worker, "isRunning") and self.worker.isRunning():
            self._is_backgrounded = False
            self._retire_worker()
        self._retire_preview_worker()
        self._cleanup_i18n()
        super().closeEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Extract Files") if self.extract_mode else tr("Pack Files"))
        self._header_bar.set_title(tr("Extract Files") if self.extract_mode else tr("Pack Files"))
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
            if hasattr(self, "cb_separate_archives"):
                self.cb_separate_archives.setText(tr("Create separate archive for each selected file/folder"))
        if hasattr(self, "label_password"):
            self.label_password.setText(tr("Password:"))
        if hasattr(self, "password_input"):
            if self.extract_mode:
                self.password_input.setPlaceholderText(tr("Optional, for encrypted archives"))
            else:
                self.password_input.setPlaceholderText(tr("Optional (ZIP and RAR only)"))
        self._apply_rar_format_tooltip()
        self._apply_status_text()
        self.start_btn.setText(tr("Start"))
        self.stop_btn.setText(tr("Stop"))
        self.bg_btn.setText(tr("Background"))
        close_btn = self.btn_box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn is not None:
            close_btn.setText(tr("Close"))

