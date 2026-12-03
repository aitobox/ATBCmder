"""
External file watcher and non-blocking change banner for EditorWindow.

Watches the active file and its parent directory via QFileSystemWatcher so both
in-place writes and atomic-replace saves by external programs are detected,
while cleanly suppressing self-initiated saves via baseline (mtime_ns, size)
comparison.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from PySide6.QtCore import QEvent, QFileSystemWatcher, QObject, QTimer, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from ...core.i18n import tr
from ...core.theme_manager import ThemeManager
from ...core.theme_metrics import font_px, insets, space

_log = logging.getLogger(__name__)


def _stat_signature(filepath: str) -> tuple[bool, tuple[int, int] | None]:
    """Return (exists, (mtime_ns, size)) for *filepath*."""
    if not filepath:
        return False, None
    try:
        st = os.stat(filepath)
    except OSError:  # missing or inaccessible file; treat as non-existent
        return False, None
    return True, (st.st_mtime_ns, st.st_size)


class ExternalChangeBanner(QWidget):
    """Non-blocking top notification banner for external file modifications/deletions."""

    reload_requested = Signal()
    diff_requested = Signal()
    ignore_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("EditorExternalChangeBanner")
        self._mode: str = ""  # "", "modified", "deleted"
        self._updating_theme: bool = False
        self._applied_style_dark: Optional[bool] = None

        self._setup_ui()
        self._apply_styles()
        self.retranslate_ui()
        self.hide()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("md", "xs"))
        layout.setSpacing(space("sm"))

        self.message_label = QLabel(self)
        self.message_label.setObjectName("ExternalChangeMessageLabel")
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label, stretch=1)

        self.reload_btn = QPushButton(self)
        self.reload_btn.setObjectName("ExternalChangeReloadButton")
        self.reload_btn.clicked.connect(self.reload_requested.emit)
        layout.addWidget(self.reload_btn)

        self.diff_btn = QPushButton(self)
        self.diff_btn.setObjectName("ExternalChangeDiffButton")
        self.diff_btn.clicked.connect(self.diff_requested.emit)
        layout.addWidget(self.diff_btn)

        self.ignore_btn = QPushButton(self)
        self.ignore_btn.setObjectName("ExternalChangeIgnoreButton")
        self.ignore_btn.clicked.connect(self.ignore_requested.emit)
        layout.addWidget(self.ignore_btn)

    @property
    def mode(self) -> str:
        """Return current banner mode ('', 'modified', or 'deleted')."""
        return self._mode

    def show_modified(self) -> None:
        """Display the banner in externally-modified mode."""
        self._mode = "modified"
        self.reload_btn.setEnabled(True)
        self.diff_btn.setEnabled(True)
        self.retranslate_ui()
        self.show()

    def show_deleted(self) -> None:
        """Display the banner in externally-deleted mode."""
        self._mode = "deleted"
        self.reload_btn.setEnabled(False)
        self.diff_btn.setEnabled(False)
        self.retranslate_ui()
        self.show()

    def dismiss(self) -> None:
        """Hide and reset the banner."""
        self._mode = ""
        self.hide()

    def _is_dark_mode(self) -> bool:
        try:
            if ThemeManager.instance().is_dark():
                return True
        except Exception as exc:  # ThemeManager unavailable in isolated tests; fall back to palette
            _log.debug("ThemeManager dark check failed: %s", exc)
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if not self._updating_theme and event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_styles()

    def _apply_styles(self) -> None:
        dark = self._is_dark_mode()
        if self._applied_style_dark == dark:
            return
        self._applied_style_dark = dark
        if dark:
            bg = "#3b2f14"
            fg = "#fde68a"
            border = "#854d0e"
        else:
            bg = "#fef3c7"
            fg = "#78350f"
            border = "#f59e0b"

        self._updating_theme = True
        try:
            self.setStyleSheet(f"""
                #EditorExternalChangeBanner {{
                    background-color: {bg};
                    border-bottom: 1px solid {border};
                    font-size: {font_px('caption')}px;
                }}
                #ExternalChangeMessageLabel {{
                    color: {fg};
                    font-weight: 500;
                }}
            """)
        finally:
            self._updating_theme = False

    def retranslate_ui(self) -> None:
        """Re-apply localized labels and button tooltips."""
        self.reload_btn.setText(tr("Reload"))
        self.reload_btn.setToolTip(tr("Reload the file from disk"))
        self.diff_btn.setText(tr("Diff"))
        self.diff_btn.setToolTip(tr("Compare editor buffer with the modified file on disk"))

        if self._mode == "deleted":
            self.message_label.setText(
                tr("This file was deleted or moved on disk. Save to recreate it, or keep it open.")
            )
            self.ignore_btn.setText(tr("Keep Open"))
            self.ignore_btn.setToolTip(tr("Dismiss notice and keep the buffer open"))
        else:
            self.message_label.setText(
                tr("This file has been modified on disk by another program.")
            )
            self.ignore_btn.setText(tr("Ignore"))
            self.ignore_btn.setToolTip(tr("Dismiss notice and keep current editor content"))


class ExternalFileWatcher(QObject):
    """Watch an open file (and parent dir for atomic saves) for external changes."""

    external_modified = Signal(str)
    external_deleted = Signal(str)

    CHECK_DEBOUNCE_MS: int = 50
    SELF_SAVE_COOLDOWN_MS: int = 250

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._watcher = self._create_watcher()

        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(self.CHECK_DEBOUNCE_MS)
        self._check_timer.timeout.connect(self.check_now)

        self._cooldown_timer = QTimer(self)
        self._cooldown_timer.setSingleShot(True)
        self._cooldown_timer.setInterval(self.SELF_SAVE_COOLDOWN_MS)
        self._cooldown_timer.timeout.connect(self._on_self_save_cooldown_done)

        self._filepath: str = ""
        self._watched_dir: str = ""
        self._baseline_exists: bool = False
        self._baseline_stat: tuple[int, int] | None = None
        self._last_reported_stat: tuple[int, int] | None = None
        self._state: str = "clean"  # "clean", "modified", "deleted"
        self._self_saving: bool = False

    @property
    def watched_path(self) -> str:
        """Return the currently watched file path."""
        return self._filepath

    @property
    def watcher(self) -> QFileSystemWatcher:
        """Expose underlying QFileSystemWatcher for diagnostics/tests."""
        return self._watcher

    def watch(self, filepath: str) -> None:
        """Start watching *filepath* and its parent directory, resetting baseline."""
        self.stop()
        if not filepath:
            return
        abs_path = os.path.abspath(filepath)
        self._filepath = abs_path
        self._watched_dir = os.path.dirname(abs_path)
        self._baseline_exists, self._baseline_stat = _stat_signature(abs_path)
        self._last_reported_stat = self._baseline_stat
        self._state = "clean"
        self._ensure_paths_watched()

    def _create_watcher(self) -> QFileSystemWatcher:
        watcher = QFileSystemWatcher(self)
        watcher.fileChanged.connect(self._on_fs_event)
        watcher.directoryChanged.connect(self._on_fs_event)
        return watcher

    def _reset_watcher(self) -> None:
        """Replace a QFileSystemWatcher left with stale paths after a macOS kqueue eviction."""
        old = self._watcher
        for sig in (old.fileChanged, old.directoryChanged):
            try:
                sig.disconnect(self._on_fs_event)
            except (RuntimeError, TypeError):
                pass
        old.deleteLater()
        self._watcher = self._create_watcher()

    def stop(self) -> None:
        """Stop all active watches and timers."""
        self._check_timer.stop()
        self._cooldown_timer.stop()
        self._self_saving = False
        files = self._watcher.files()
        if files:
            self._watcher.removePaths(files)
        dirs = self._watcher.directories()
        if dirs:
            self._watcher.removePaths(dirs)
        if self._watcher.files() or self._watcher.directories():
            self._reset_watcher()
        self._filepath = ""
        self._watched_dir = ""
        self._baseline_exists = False
        self._baseline_stat = None
        self._last_reported_stat = None
        self._state = "clean"

    def begin_self_save(self) -> None:
        """Suppress external-change events while the editor itself writes to disk."""
        self._self_saving = True
        self._check_timer.stop()
        self._cooldown_timer.stop()

    def end_self_save(self, filepath: str | None = None, *, saved: bool = True) -> None:
        """Refresh baseline stat after an editor save and re-attach watcher."""
        target = os.path.abspath(filepath) if filepath else self._filepath
        if saved and target:
            if target != self._filepath:
                self.watch(target)
                self._self_saving = True
            else:
                self._baseline_exists, self._baseline_stat = _stat_signature(target)
                self._last_reported_stat = self._baseline_stat
                self._state = "clean"
                self._ensure_paths_watched()
            self._cooldown_timer.start()
        else:
            self._self_saving = False

    def acknowledge_current_state(self) -> None:
        """Accept the current on-disk state as the new baseline (after Ignore/Keep Open)."""
        if not self._filepath:
            return
        self._baseline_exists, self._baseline_stat = _stat_signature(self._filepath)
        self._last_reported_stat = self._baseline_stat
        self._state = "clean"
        self._ensure_paths_watched()

    def _on_self_save_cooldown_done(self) -> None:
        self._self_saving = False
        # Re-ensure file path is watched after atomic replace settles, and check
        # whether an external change occurred while cooldown was active.
        self._ensure_paths_watched()
        self.check_now()

    def _ensure_paths_watched(self) -> None:
        if not self._filepath:
            return
        if self._watched_dir and os.path.isdir(self._watched_dir):
            if self._watched_dir not in self._watcher.directories():
                self._watcher.addPath(self._watched_dir)
        if os.path.exists(self._filepath):
            if self._filepath not in self._watcher.files():
                self._watcher.addPath(self._filepath)

    def _on_fs_event(self, _path: str) -> None:
        if not self._filepath or self._self_saving:
            return
        self._check_timer.start()

    def check_now(self) -> None:
        """Synchronously inspect the watched file and emit signals on external changes."""
        if not self._filepath or self._self_saving:
            return

        exists, current_stat = _stat_signature(self._filepath)
        if exists:
            # Atomic saves drop the old inode from QFileSystemWatcher; re-add the path.
            self._ensure_paths_watched()

        if not exists:
            if self._baseline_exists and self._state != "deleted":
                self._state = "deleted"
                self._last_reported_stat = None
                self.external_deleted.emit(self._filepath)
            return

        # File exists now.
        if not self._baseline_exists:
            # Previously did not exist (new file or recreated after delete).
            if self._state != "modified" or current_stat != self._last_reported_stat:
                self._state = "modified"
                self._last_reported_stat = current_stat
                self.external_modified.emit(self._filepath)
            return

        if current_stat == self._baseline_stat:
            return

        if self._state != "modified" or current_stat != self._last_reported_stat:
            self._state = "modified"
            self._last_reported_stat = current_stat
            self.external_modified.emit(self._filepath)
