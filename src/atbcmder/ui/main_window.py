"""
Main Window container of the ATBCmder application.
Coordinates panels, splitters, menu commands, and action buttons.
"""
from __future__ import annotations

import getpass
import inspect
import logging
import os
import platform
import sys
import shutil
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

from PySide6.QtCore import Qt, Signal, QPoint, QRect, QSize, QProcess, QTimer, QEvent, QThread, QEventLoop, QObject  # noqa: F401 - re-exported; tests patch main_window.QProcess
from PySide6.QtGui import QIcon, QAction, QCloseEvent, QKeySequence, QKeyEvent, QMoveEvent, QResizeEvent
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QMainWindow, QSplitter, QVBoxLayout, QHBoxLayout, QBoxLayout,
    QWidget, QLabel, QLineEdit, QMessageBox, QDialog,
    QMenu, QApplication, QFileDialog, QToolBar,
    QToolButton, QWidgetAction, QSizePolicy, QDialogButtonBox, QSystemTrayIcon, QLayout,
)

from ..core.config import Config
from ..core.copy_options import CopyOptions
from ..core.theme_manager import ThemeManager
from ..core import i18n
from ..core.vfs_temp import discard_vfs_temp as _discard_vfs_temp, make_archive_temp_dir, vfs_temp_dir
from ..core import office_bridge
from ..core.file_type_registry import EditorKind, resolve_editor_kind
from ..core.fs_loaders import is_archive_vfs_path
from ..core.i18n import tr, safe_tr
from ..core.retranslate import retranslate_all
from .. import __version__
from ..core.fs_model import FileSystemModel
from ..core.session_manager import SessionManager
from ..core.file_ops import (
    DeleteWorker, VFSDeleteWorker, WipeWorker
)
from ..core.cmd_registry import get_registry
from ..core.hotkeys import HotkeyManager
from ..core.toolbar_manager import ToolbarManager, ToolbarItem
from ..core.memory_reclaim import get_memory_reclaim_coordinator
from ..core.operation_log import (
    LogCategory,
    LogStatus,
    write_log,
)
from ..core.semantic_filter import (
    RuleBasedSemanticParser,
    SemanticSearchWorker,
    configured_ai_providers,
)
from ..core.semantic_templates import CompletionCandidate, SemanticTemplateCatalog
from ..core.semantic_history import SemanticCommandHistory
from .command_parser import CommandHistory
from .file_panel import FilePanel, collect_drive_snapshot
from .semantic_completion import SemanticCompletionPopup
from ..utils.path_utils import real_home
from ..utils.qt_utils import delete_thread_when_finished, safe_disconnect
from ..utils.qmessagebox_patch import present_as_sheet
from .middle_toolbar import MiddleToolBarWidget
from .resize_interaction import WindowEdgeResizeController

from .utils import get_action_icon, get_app_icon, get_tray_icon, generate_fallback_icon
from .dialogs import FileOpProgressDialog
from .rich_tooltip import update_rich_tooltip
from atbcmder.core.theme_metrics import insets, space

def _make_lazy_dialog(module_path: str, class_name: str):
    """Create a lazy class proxy that loads the target class only on first instantiation or attr access.

    This keeps app startup and initial import memory small while allowing tests to
    patch `atbcmder.ui.main_window.<ClassName>` directly.
    """
    class _LazyMeta(type):
        def __getattr__(cls, attr):
            mod = __import__(module_path, fromlist=[class_name])
            real = getattr(mod, class_name)
            globals()[class_name] = real
            return getattr(real, attr)

        def __instancecheck__(cls, instance):
            mod = __import__(module_path, fromlist=[class_name])
            real = getattr(mod, class_name)
            globals()[class_name] = real
            return isinstance(instance, real)

        def __subclasscheck__(cls, subclass):
            mod = __import__(module_path, fromlist=[class_name])
            real = getattr(mod, class_name)
            globals()[class_name] = real
            return issubclass(subclass, real)

    class _LazyProxy(metaclass=_LazyMeta):
        def __new__(cls, *args, **kwargs):
            mod = __import__(module_path, fromlist=[class_name])
            real = getattr(mod, class_name)
            globals()[class_name] = real
            return real(*args, **kwargs)

    _LazyProxy.__name__ = class_name
    _LazyProxy.__qualname__ = class_name
    _LazyProxy.__doc__ = f"Lazy proxy for {module_path}.{class_name}"
    return _LazyProxy


UniversalViewerDialog = _make_lazy_dialog("atbcmder.ui.universal_viewer", "UniversalViewerDialog")
EditorDialog = _make_lazy_dialog("atbcmder.ui.editor", "EditorDialog")
EditorWindow = _make_lazy_dialog("atbcmder.ui.editor", "EditorWindow")
AudioPlayerDialog = _make_lazy_dialog("atbcmder.ui.audio_player_dialog", "AudioPlayerDialog")
SearchDialog = _make_lazy_dialog("atbcmder.ui.search_dlg", "SearchDialog")
MultiRenameDialog = _make_lazy_dialog("atbcmder.ui.multi_rename", "MultiRenameDialog")
PropertiesDialog = _make_lazy_dialog("atbcmder.ui.properties_dlg", "PropertiesDialog")
ChecksumDialog = _make_lazy_dialog("atbcmder.ui.checksum_dlg", "ChecksumDialog")
SplitLinkDialog = _make_lazy_dialog("atbcmder.ui.split_link_dlg", "SplitLinkDialog")
SyncDirsDialog = _make_lazy_dialog("atbcmder.ui.sync_dirs_dlg", "SyncDirsDialog")
ArchiveDialog = _make_lazy_dialog("atbcmder.ui.archive_dlg", "ArchiveDialog")
DiffViewerDialog = _make_lazy_dialog("atbcmder.ui.diff_viewer", "DiffViewerDialog")
CopyDialog = _make_lazy_dialog("atbcmder.ui.copy_dialog", "CopyDialog")
QueueViewerDialog = _make_lazy_dialog("atbcmder.ui.queue_viewer", "QueueViewerDialog")
AboutDialog = _make_lazy_dialog("atbcmder.ui.dialogs", "AboutDialog")
ReleaseNotesDialog = _make_lazy_dialog("atbcmder.ui.dialogs", "ReleaseNotesDialog")
WhatsNewDialog = _make_lazy_dialog("atbcmder.ui.dialogs", "WhatsNewDialog")
ExportConfigDialog = _make_lazy_dialog("atbcmder.ui.export_config_dialog", "ExportConfigDialog")

from ..core.transfer_queue import get_queue_manager
from ..vfs.session_cache import VFSSessionCache
from ..vfs.base_network import parse_vfs_url, BaseNetworkVFS
from .main_window_window import WindowStateMixin
from .main_window_toolbar import ToolbarMixin
from .main_window_menus import MenusMixin
from .main_window_open import OpenFilesMixin
from .main_window_panel_commands import PanelCommandsMixin
from .main_window_audio import AudioMixin
from .main_window_file_ops import FileOperationsMixin
from .main_window_file_commands import FileCommandsMixin
from .main_window_navigation import NavigationMixin
from .main_window_app_commands import AppCommandsMixin
from .main_window_network import NetworkMixin
from .main_window_scripts import ScriptsMixin
from .main_window_config_commands import ConfigCommandsMixin
from .main_window_archive import ArchiveMixin
from .main_window_view_modes import ViewModesMixin
from .main_window_semantic import SemanticFilterMixin
from .main_window_tool_panels import ToolPanelsMixin


def _vfs_connect_error() -> str:
    """Return the session cache's last connection error (empty if none)."""
    err = getattr(VFSSessionCache, "last_error", "")
    return err if isinstance(err, str) else ""


def _run_vfs_transfer(worker: QThread, dlg: FileOpProgressDialog, parent_widget: QWidget | None) -> bool:
    """Run a VFS transfer *worker* behind *dlg* without ever hanging the GUI thread.

    The local event loop only runs while the worker is still busy, and it is
    left as soon as the worker reports back or the user cancels (Cancel button,
    ``Esc`` or closing the dialog).  A worker stalled in network I/O after a
    cancel is not waited for on the GUI thread: it is marked cancelled and
    retired once its thread ends.  Returns ``True`` when the worker finished.
    """
    loop = QEventLoop(parent_widget)
    done = {"finished": False}

    def _on_done(*_args: object) -> None:
        done["finished"] = True
        loop.quit()

    def _on_user_cancel() -> None:
        worker.cancel()
        loop.quit()

    worker.progress_signal.connect(dlg.update_progress)
    worker.finished_signal.connect(_on_done)
    dlg.cancel_requested.connect(_on_user_cancel)
    dlg.rejected.connect(_on_user_cancel)

    dlg.show()
    finished = False
    try:
        worker.start()
        if not done["finished"] and not worker.isFinished():
            loop.exec()
    finally:
        # Disconnect first so closing the dialog cannot be mistaken for a cancel.
        for sig, slot in ((dlg.cancel_requested, _on_user_cancel), (dlg.rejected, _on_user_cancel)):
            safe_disconnect(sig, slot)
        dlg.close()
        _safe_delete_later(dlg)
        # finished_signal is the last thing run() does, so the thread exits promptly.
        if done["finished"] or worker.isFinished():
            finished = worker.wait(5000)
        if finished:
            _safe_delete_later(worker)
        else:
            worker.cancel()
            delete_thread_when_finished(worker)
    return finished


class VFSConnectWorker(QThread):
    """Background thread that establishes (or reuses) a network VFS session.

    ``VFSSessionCache.get_or_connect`` can block for the full connect timeout
    (15–30 s on an unreachable host), so it must never run on the GUI thread.
    """
    finished_signal = Signal(object, str)  # (driver or None, error message)

    def __init__(self, vfs_uri: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.vfs_uri = vfs_uri
        self.driver: BaseNetworkVFS | None = None
        self.error_msg = ""
        self.cancelled = False

    def cancel(self) -> None:
        # Connecting cannot be interrupted; the result is simply discarded.
        self.cancelled = True

    def run(self) -> None:
        try:
            self.driver = VFSSessionCache.get_or_connect(self.vfs_uri)
            if self.driver is None:
                self.error_msg = _vfs_connect_error() or tr("Could not connect to network share.")
        except Exception as e:  # Surfaced to the user below
            self.driver = None
            self.error_msg = str(e) or tr("Could not connect to network share.")
        self.finished_signal.emit(self.driver, self.error_msg)


class VFSDownloadWorker(QThread):
    """Background thread worker for downloading a remote VFS file to a local temp path."""
    finished_signal = Signal(bool, str)
    progress_signal = Signal(str, int, int)

    def __init__(self, driver: BaseNetworkVFS | None, remote_path: str, local_path: str, parent: QObject | None = None,
                 vfs_uri: str = "", connect_error: str = "") -> None:
        super().__init__(parent)
        self.driver = driver
        self.remote_path = remote_path
        self.local_path = local_path
        self.vfs_uri = vfs_uri
        # A connect attempt already failed: skip straight to the fsspec fallback
        # instead of blocking on a second native connect.
        self.connect_error = connect_error
        self.success = False
        self.cancelled = False
        self.error_msg = ""

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        from atbcmder.vfs.exceptions import VFSTransferCancelledError
        from atbcmder.core.stream_copy_worker import CancelledError
        filename = os.path.basename(self.remote_path.rstrip("/")) or self.remote_path
        connect_error = self.connect_error
        try:
            if self.driver is None and self.vfs_uri and not connect_error:
                self.driver = VFSSessionCache.get_or_connect(self.vfs_uri)
                if self.driver is None:
                    connect_error = _vfs_connect_error()

            if self.driver is not None:
                def _drv_cb(transferred: int, total: int) -> None:
                    if self.cancelled:
                        raise VFSTransferCancelledError("Cancelled")
                    if total > 0:
                        pct = min(100, int((transferred * 100) / total))
                        self.progress_signal.emit(filename, pct, 100)
                    else:
                        self.progress_signal.emit(filename, 0, 0)

                try:
                    ok = self.driver.download(self.remote_path, self.local_path, progress_callback=_drv_cb)
                except TypeError:
                    ok = self.driver.download(self.remote_path, self.local_path)
                except VFSTransferCancelledError:
                    ok = False

                if self.cancelled:
                    if os.path.exists(self.local_path):
                        try:
                            os.unlink(self.local_path)
                        except OSError:  # best-effort cleanup; the operation's own result is already reported
                            pass
                    self.success = False
                    self.error_msg = "Cancelled"
                    self.finished_signal.emit(False, "Cancelled")
                    return

                if ok:
                    self.success = True
                    self.finished_signal.emit(True, "")
                else:
                    self.success = False
                    self.error_msg = getattr(self.driver, "last_error", "") or (safe_tr("Failed to download remote file: %s", self.remote_path))
                    self.finished_signal.emit(False, self.error_msg)
                return

            # Fallback to VFSManager streaming if driver not available
            if self.vfs_uri:
                from atbcmder.vfs.vfs_manager import VFSManager
                from atbcmder.core.stream_copy_worker import stream_copy_file
                vm = VFSManager.get_instance()
                fs, clean_path = vm.get_fs(self.vfs_uri)
                try:
                    total_bytes = int(fs.size(clean_path) or 0)
                except Exception:
                    total_bytes = 0
                copied_bytes = 0

                def _on_chunk(delta: int) -> None:
                    nonlocal copied_bytes
                    if self.cancelled:
                        raise CancelledError("Cancelled")
                    copied_bytes += delta
                    if total_bytes > 0:
                        pct = min(100, int((copied_bytes * 100) / total_bytes))
                        self.progress_signal.emit(filename, pct, 100)
                    else:
                        self.progress_signal.emit(filename, 0, 0)

                stream_copy_file(fs, clean_path, vm._local_fs, self.local_path, progress_callback=_on_chunk)
                if self.cancelled:
                    raise CancelledError("Cancelled")
                self.success = True
                self.finished_signal.emit(True, "")
                return

            self.success = False
            self.error_msg = connect_error or tr("Could not connect to network share.")
            self.finished_signal.emit(False, self.error_msg)
        except Exception as e:
            self.success = False
            self.error_msg = connect_error or str(e)
            self.finished_signal.emit(False, self.error_msg)


class VFSUploadWorker(QThread):
    """Background thread worker for uploading a local temp file back to a remote VFS path."""
    finished_signal = Signal(bool, str)
    progress_signal = Signal(str, int, int)

    def __init__(self, driver: BaseNetworkVFS | None, local_path: str, remote_path: str, parent: QObject | None = None, vfs_uri: str = "") -> None:
        super().__init__(parent)
        self.driver = driver
        self.local_path = local_path
        self.remote_path = remote_path
        self.vfs_uri = vfs_uri
        self.success = False
        self.cancelled = False
        self.error_msg = ""

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:
        from atbcmder.vfs.exceptions import VFSTransferCancelledError
        from atbcmder.core.stream_copy_worker import CancelledError
        filename = os.path.basename(self.remote_path.rstrip("/")) or self.remote_path
        connect_error = ""
        try:
            total_bytes = os.path.getsize(self.local_path) if os.path.exists(self.local_path) else 0
            if self.driver is None and self.vfs_uri:
                self.driver = VFSSessionCache.get_or_connect(self.vfs_uri)
                if self.driver is None:
                    connect_error = _vfs_connect_error()

            if self.driver is not None:
                def _drv_cb(transferred: int, total: int) -> None:
                    if self.cancelled:
                        raise VFSTransferCancelledError("Cancelled")
                    tot = total if total > 0 else total_bytes
                    if tot > 0:
                        pct = min(100, int((transferred * 100) / tot))
                        self.progress_signal.emit(filename, pct, 100)
                    else:
                        self.progress_signal.emit(filename, 0, 0)

                try:
                    ok = self.driver.upload(self.local_path, self.remote_path, progress_callback=_drv_cb)
                except TypeError:
                    ok = self.driver.upload(self.local_path, self.remote_path)
                except VFSTransferCancelledError:
                    ok = False

                if self.cancelled:
                    self.success = False
                    self.error_msg = "Cancelled"
                    self.finished_signal.emit(False, "Cancelled")
                    return

                if ok:
                    self.success = True
                    self.finished_signal.emit(True, "")
                else:
                    self.success = False
                    self.error_msg = getattr(self.driver, "last_error", "") or (safe_tr("Failed to upload file to remote server: %s", self.remote_path))
                    self.finished_signal.emit(False, self.error_msg)
                return

            # Fallback to VFSManager streaming if driver not available
            if self.vfs_uri:
                from atbcmder.vfs.vfs_manager import VFSManager
                from atbcmder.core.stream_copy_worker import stream_copy_file
                vm = VFSManager.get_instance()
                fs, clean_path = vm.get_fs(self.vfs_uri)
                copied_bytes = 0

                def _on_chunk(delta: int) -> None:
                    nonlocal copied_bytes
                    if self.cancelled:
                        raise CancelledError("Cancelled")
                    copied_bytes += delta
                    if total_bytes > 0:
                        pct = min(100, int((copied_bytes * 100) / total_bytes))
                        self.progress_signal.emit(filename, pct, 100)
                    else:
                        self.progress_signal.emit(filename, 0, 0)

                stream_copy_file(vm._local_fs, self.local_path, fs, clean_path, progress_callback=_on_chunk)
                if self.cancelled:
                    raise CancelledError("Cancelled")
                self.success = True
                self.finished_signal.emit(True, "")
                return

            self.success = False
            self.error_msg = connect_error or tr("Could not connect to network share.")
            self.finished_signal.emit(False, self.error_msg)
        except Exception as e:
            self.success = False
            self.error_msg = connect_error or str(e)
            self.finished_signal.emit(False, self.error_msg)


# Re-exported so ``from atbcmder.ui.main_window import ...`` keeps working.
from .main_window_hotkeys import (
    _MACOS_OPTION_CHAR_TO_ASCII,  # noqa: F401
    _qt_key_to_pynput,  # noqa: F401
    _DARWIN_VK_TO_CHAR,  # noqa: F401
    _DARWIN_KEY_TO_VK,  # noqa: F401
    _parse_pynput_to_carbon,  # noqa: F401
    _CarbonGlobalHotkeyListener,  # noqa: F401
    _load_pynput_hotkeys,
    GlobalHotkeyWorker,  # noqa: F401
    _WARNED,  # noqa: F401
    _warn_once,  # noqa: F401
    _linux_global_hotkeys_unsupported,  # noqa: F401
)


# Re-exported so ``from atbcmder.ui.main_window import ...`` keeps working.
from .main_window_support import (
    AUDIO_EXTS,
    SemanticCommandEdit,
    _MACOS_AVAILABLE,
    TrashUnavailableDialog,  # noqa: F401
    CMD_ALIASES,
    _safe_delete_later,
    _connect_worker_completion,
    _sort_model_once,  # noqa: F401
)
from .in_window_feedback import notify_in_window

if _MACOS_AVAILABLE:  # defined only when the macOS integration imported
    from .main_window_support import show_quicklook, _spotlight_search  # noqa: F401


class MainWindow(
    WindowStateMixin,
    ToolbarMixin,
    MenusMixin,
    OpenFilesMixin,
    PanelCommandsMixin,
    AudioMixin,
    FileOperationsMixin,
    FileCommandsMixin,
    NavigationMixin,
    AppCommandsMixin,
    NetworkMixin,
    ScriptsMixin,
    ConfigCommandsMixin,
    ArchiveMixin,
    ViewModesMixin,
    SemanticFilterMixin,
    ToolPanelsMixin,
    QMainWindow,
):
    """
    ATBCmder main window containing menus, dual panels,
    command line executor, and function keys bar.
    """

    command_executed = Signal(str)

    _COMMAND_PROMPT_MAX_WIDTH = 800

    def __init__(self) -> None:
        super().__init__()
        # The phases run in this order on purpose: later ones read widgets and state
        # created by earlier ones (the menu needs the toolbar and command line; the
        # command registry binds cmd_* handlers that the shortcuts and toolbar use).
        self._init_window_state()
        main_layout = self._init_central_layout()
        self._init_panels(main_layout)
        self._restore_session()
        self._connect_panel_signals()
        self._init_command_line()
        self._init_footer(main_layout)
        self._init_main_toolbar()
        self._init_status_monitoring()
        self._init_menu()
        self._update_cmd_prompt()
        self._init_system_tray()
        self._init_operation_state()
        self._init_window_shortcuts()
        self._register_commands()
        self._init_toolbar_items()
        self._finish_startup()

    def _init_window_state(self) -> None:
        """Config, window title/size and the window-level flags the other phases read."""
        self._cfg = Config()
        self.clipboard_service = self._cfg.clipboard_service
        self.setWindowTitle(tr("ATBCmder"))
        # Freeze minimize-to-tray setting at startup so toggling it in options requires restart
        self._minimize_to_tray_enabled = self._cfg.get("ui", "minimize_to_tray", default=False)
        self._last_normal_geometry: QRect | None = None
        self._was_maximized: bool = False
        self._is_restoring_from_tray: bool = False
        self._tray_menu_active: bool = False
        self._last_hotkey_time: float = 0.0
        self._session_save_timer = QTimer(self)
        self._session_save_timer.setSingleShot(True)
        self._session_save_timer.setInterval(500)
        self._session_save_timer.timeout.connect(self._save_session_now)
        # Register live re-translation: when language changes at runtime,
        # re-apply tr() to every widget tree under this window.
        self._i18n_unsub = i18n.on_language_changed(lambda _lang: retranslate_all())
        self.resize(
            self._cfg.get("window", "width", default=1200),
            self._cfg.get("window", "height", default=800)
        )

    def _init_central_layout(self) -> QVBoxLayout:
        """Create the central widget; returns the layout the panels and footer go into."""
        central_widget = QWidget(self)
        central_widget.setObjectName("centralWidget")
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(*insets("sm"))
        main_layout.setSpacing(space("sm"))
        return main_layout

    def _init_panels(self, main_layout: QVBoxLayout) -> None:
        """Create both file panels at their startup paths and lay them out."""
        self._search_dialogs = []
        self._active_audio_player: AudioPlayerDialog | None = None
        # Non-modal viewer windows: keep strong references so Python's GC
        # doesn't destroy them immediately after creation.
        self._open_viewers: list = []
        # Non-modal editor windows: keep strong references so Python's GC
        # doesn't destroy them immediately after creation.
        self._open_editors: list = []

        left_path, right_path = self._startup_panel_paths()
        drives = collect_drive_snapshot()
        self.left_panel = FilePanel(left_path, self, side="left", drive_snapshot=drives)
        self.right_panel = FilePanel(right_path, self, side="right", drive_snapshot=drives)

        show_tb = self._cfg.get("middle_toolbar", "show_toolbar", default=None)
        classic = self._cfg.get("middle_toolbar", "use_classic_splitter", default=None)
        if show_tb is not None:
            self.use_classic_splitter = not bool(show_tb)
        elif classic is not None:
            self.use_classic_splitter = bool(classic)
        else:
            self.use_classic_splitter = False
        self._horizontal_mode = self._cfg.get("view", "horizontal_panels", default=False)

        if self.use_classic_splitter:
            orient = Qt.Orientation.Vertical if self._horizontal_mode else Qt.Orientation.Horizontal
            self.splitter = QSplitter(orient, self)
            self.splitter.addWidget(self.left_panel)
            self.splitter.addWidget(self.right_panel)
            main_layout.addWidget(self.splitter)

            ratio = self._cfg.get("window", "splitter_ratio", default=0.5)
            total_size = self.height() if self._horizontal_mode else self.width()
            self.splitter.setSizes([int(total_size * ratio), int(total_size * (1 - ratio))])
            self.splitter.setChildrenCollapsible(False)
            self.splitter.setHandleWidth(16)
            self._set_splitter_cursor()
        else:
            self.panels_container = QWidget(self)
            self.panels_layout = QBoxLayout(
                QBoxLayout.Direction.TopToBottom if self._horizontal_mode else QBoxLayout.Direction.LeftToRight,
                self.panels_container
            )
            self.panels_layout.setContentsMargins(0, 0, 0, 0)
            self.panels_layout.setSpacing(0)

            self.middle_toolbar_bar = MiddleToolBarWidget(self.left_panel, self.right_panel, self.panels_container)
            self.middle_toolbar_bar.set_horizontal_panels_mode(self._horizontal_mode)
            self.middle_toolbar_bar.panel_ratio_changed.connect(self._on_middle_toolbar_panel_ratio_changed)

            self.panels_layout.addWidget(self.left_panel)
            self.panels_layout.addWidget(self.middle_toolbar_bar)
            self.panels_layout.addWidget(self.right_panel)

            ratio = self._cfg.get("window", "panel_ratio", default=None)
            if ratio is None:
                 ratio = self._cfg.get("window", "splitter_ratio", default=0.5)
            self.middle_toolbar_bar.set_ratio(ratio)
            self.panels_layout.setStretch(0, int(ratio * 1000))
            self.panels_layout.setStretch(2, int((1 - ratio) * 1000))

            main_layout.addWidget(self.panels_container)

        self._window_edge_resize = WindowEdgeResizeController(self)

    def _startup_panel_paths(self) -> tuple[str, str]:
        """Configured panel paths, falling back when one is unreadable or a sandbox container."""
        from ..core.config import _default_panel_path
        _safe_fallback = _default_panel_path()
        left_path = self._cfg.get("panels", "left_path", default=_safe_fallback)
        right_path = self._cfg.get("panels", "right_path", default=_safe_fallback)

        from ..platform.macos_sandbox import is_dir_readable, is_sandboxed
        from ..utils.path_utils import real_home
        _real_home = real_home() if is_sandboxed() else None
        for _label, _path_val in [("left", left_path), ("right", right_path)]:
            if (
                _real_home
                and "/Library/Containers/" in _path_val
                and _path_val.rstrip("/").endswith("/Data")
                and is_dir_readable(_real_home)
            ):
                _path_val = _real_home
            elif not is_dir_readable(_path_val):
                _path_val = _safe_fallback
            if _label == "left":
                left_path = _path_val
            else:
                right_path = _path_val
        return left_path, right_path

    def schedule_session_save(self) -> None:
        """Debounce background session persistence (e.g. after per-tab width changes)."""
        timer = getattr(self, "_session_save_timer", None)
        if timer is not None:
            timer.start()

    def _save_session_now(self) -> None:
        if not (hasattr(self, "left_panel") and hasattr(self, "right_panel")):
            return
        try:
            SessionManager.save(self._collect_session_state())
        except Exception as e:
            logger.warning("Failed to save session state: %s", e)

    def _restore_session(self) -> None:
        """Restore tabs, window geometry and the panel ratio from the saved session."""
        try:
            session = SessionManager.load()
            if session:
                if session.left.tabs:
                    self.left_panel.restore_state(session.left)
                if session.right.tabs:
                    self.right_panel.restore_state(session.right)

                if session.window_x is not None and session.window_y is not None:
                    from PySide6.QtGui import QGuiApplication
                    from PySide6.QtCore import QPoint
                    pos = QPoint(session.window_x, session.window_y)
                    screen_valid = any(
                        s.geometry().adjusted(-50, -50, 50, 50).contains(pos)
                        for s in QGuiApplication.screens()
                    )
                    if screen_valid:
                        self.move(session.window_x, session.window_y)

                if session.window_width > 0 and session.window_height > 0:
                    self.resize(session.window_width, session.window_height)
                    if session.window_x is not None and session.window_y is not None:
                        self._last_normal_geometry = QRect(session.window_x, session.window_y, session.window_width, session.window_height)
                    else:
                        self._last_normal_geometry = QRect(self.x(), self.y(), session.window_width, session.window_height)

                self._was_maximized = bool(session.maximized)
                if session.maximized:
                    self.showMaximized()

                if hasattr(self, 'splitter'):
                    total_size = self.height() if self._horizontal_mode else self.width()
                    r = session.splitter_ratio
                    self.splitter.setSizes([int(total_size * r), int(total_size * (1 - r))])
                elif hasattr(self, 'middle_toolbar_bar'):
                    r = session.splitter_ratio
                    self.middle_toolbar_bar.set_ratio(r)
                    if hasattr(self, 'panels_layout'):
                        self.panels_layout.setStretch(0, int(r * 1000))
                        self.panels_layout.setStretch(2, int((1 - r) * 1000))
        except Exception as e:
            logger.warning("Failed to restore session state: %s", e)

    def _connect_panel_signals(self) -> None:
        """Active-panel tracking, panel signals, quick view and transfer-queue hooks."""
        self._last_active_panel = self.left_panel
        self.left_panel.set_active_appearance(True)
        # Track focus globally to always know which panel is active
        from PySide6.QtWidgets import QApplication
        QApplication.instance().focusChanged.connect(self._on_focus_changed)
        QApplication.instance().applicationStateChanged.connect(self._on_app_state_changed)

        # Set equal click signals
        self.left_panel.equal_clicked.connect(self._on_left_equal_clicked)
        self.right_panel.equal_clicked.connect(self._on_right_equal_clicked)
        self.left_panel.switch_panel_requested.connect(self.toggle_panel_focus)
        self.right_panel.switch_panel_requested.connect(self.toggle_panel_focus)

        # Connect drag and drop signals.
        # files_dropped: legacy bool-based signal (thumbnail_view still emits it).
        # drop_requested: newer DropAction-based signal (FileTableView canonical path).
        self.left_panel.files_dropped.connect(self._on_files_dropped)
        self.right_panel.files_dropped.connect(self._on_files_dropped)
        self.left_panel.drop_requested.connect(
            lambda paths, dest, action: self._on_files_dropped(paths, dest, action == Qt.DropAction.MoveAction)
        )
        self.right_panel.drop_requested.connect(
            lambda paths, dest, action: self._on_files_dropped(paths, dest, action == Qt.DropAction.MoveAction)
        )

        # Connect activated file signals
        self.left_panel.activated_file.connect(self._open_file)
        self.right_panel.activated_file.connect(self._open_file)

        # Quick View
        self._quick_view_timer = QTimer(self)
        self._quick_view_timer.setSingleShot(True)
        self._quick_view_timer.setInterval(100)
        self._quick_view_timer.timeout.connect(self._on_quick_view_timer_timeout)
        self._pending_quick_view_path = ""
        self.left_panel.active_item_changed.connect(self._on_active_item_changed)
        self.right_panel.active_item_changed.connect(self._on_active_item_changed)

        # One app-owned scheduler; no unconditional GC during startup or idle.
        self._memory_reclaim = get_memory_reclaim_coordinator(QApplication.instance())

        # Update Semantic prompt when path changes
        self.left_panel.path_changed.connect(lambda _: self._update_cmd_prompt())
        self.right_panel.path_changed.connect(lambda _: self._update_cmd_prompt())
        self.left_panel.path_changed.connect(lambda _: self._update_window_title())
        self.right_panel.path_changed.connect(lambda _: self._update_window_title())
        # Synchronous navigation (cm_SyncChangeDir).
        self.left_panel.path_changed.connect(lambda p: self._on_panel_path_for_sync(self.left_panel, p))
        self.right_panel.path_changed.connect(lambda p: self._on_panel_path_for_sync(self.right_panel, p))

        # Transfer Queue finished and conflict events
        for q in get_queue_manager().queues:
            q.task_finished.connect(self._on_queue_task_finished)
        get_queue_manager().conflict_detected.connect(self._on_queue_conflict_detected)
        get_queue_manager().dir_conflict_detected.connect(self._on_queue_dir_conflict_detected)
        # Compact queue indicator next to backgrounded operations (issue #260).
        from .queue_indicator import QueueIndicator
        self._queue_indicator = QueueIndicator(get_queue_manager(), self.right_panel.bg_ops_container)
        self.right_panel.bg_ops_container.layout().addWidget(self._queue_indicator)
        self._queue_indicator.clicked.connect(self.cmd_OperationsViewer)
        self._queue_indicator.active_changed.connect(lambda _active: self._sync_background_indicators_visibility())
        self._sync_background_indicators_visibility()

    def _init_command_line(self) -> None:
        """Build the command line (prompt + semantic command edit) and its state."""
        self.cmd_line_widget = QWidget(self)
        self.cmd_line_widget.setObjectName("CmdLineWidget")
        self.cmd_line_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmd_line_layout = QHBoxLayout(self.cmd_line_widget)
        self.cmd_line_layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.cmd_line_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.cmd_line_layout.setContentsMargins(4, 1, 4, 1)
        self.cmd_line_layout.setSpacing(space("sm"))
        self.cmd_prompt = QLabel(self.cmd_line_widget)
        self.cmd_prompt.setObjectName("CmdPrompt")
        self.cmd_prompt.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.cmd_prompt.setToolTip(
            f"{tr('Execute system commands directly.\n\nUse \'cd\' to quickly change the panel\'s directory.\nUse UP/DOWN arrows for command history.')}\n"
            f"{tr('Press \'/\' to activate command mode.')}"
        )
        self.cmd_edit = SemanticCommandEdit(self.cmd_line_widget)
        self.cmd_edit.setObjectName("CmdEdit")
        self.cmd_edit.setMinimumWidth(360)
        self.cmd_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmd_edit.setPlaceholderText(tr("Enter shell command here..."))
        self.cmd_edit.returnPressed.connect(self._execute_cmd)
        self.cmd_edit.escape_pressed.connect(self._on_semantic_escape)
        self.cmd_edit.completion_requested.connect(self._accept_semantic_completion)
        self.cmd_edit.shell_tab_requested.connect(self._do_shell_tab_completion)
        self.cmd_edit.keyboard_exit_requested.connect(lambda: self.active_panel.current_view().setFocus())
        self.cmd_edit.completion_moved.connect(self._move_semantic_completion)
        self.cmd_edit.textChanged.connect(self._update_semantic_completions)
        # Let SemanticCommandEdit know at runtime whether semantic mode is active
        self.cmd_edit._semantic_mode_getter = lambda: self._semantic_input_active
        # Built after the window is up: loading the catalog takes ~0.4 s.
        self._semantic_templates = SemanticTemplateCatalog(self, defer_load=True)
        QTimer.singleShot(1500, self._semantic_templates.ensure_loaded)
        self._semantic_history = SemanticCommandHistory()
        self._cmd_history = CommandHistory()
        self._cmd_history.load()
        self._semantic_completion = SemanticCompletionPopup(self.cmd_edit)
        self._semantic_candidate: CompletionCandidate | None = None
        self._provider_setup_prompt: QMessageBox | None = None
        self._semantic_input_active = False
        self._semantic_worker: SemanticSearchWorker | None = None
        self._semantic_workers: set[SemanticSearchWorker] = set()
        self._semantic_worker_panel: FilePanel | None = None
        self._semantic_worker_model: FileSystemModel | None = None
        self._semantic_path_column_hidden: dict[FilePanel, bool] = {}
        self._pending_recursive_semantic: tuple[
            str, FilePanel, FileSystemModel, str
        ] | None = None

        self.cmd_line_layout.addWidget(self.cmd_prompt)
        self.cmd_line_layout.addWidget(self.cmd_edit, 1)

    def _init_footer(self, main_layout: QVBoxLayout) -> None:
        """Function-key bar, the footer that holds it and the command line, and the hidden status bar."""
        self.fkeys_widget = QWidget(self)
        self.fkeys_widget.setObjectName("FKeysWidget")
        self.fkeys_layout = QHBoxLayout(self.fkeys_widget)
        self.fkeys_layout.setContentsMargins(0, 0, 0, 0)
        self.fkeys_layout.setSpacing(space("xxs"))
        self._init_fkeys()

        # Footer layout combining command line and function keys with compact spacing
        self.footer_layout = QVBoxLayout()
        self.footer_layout.setContentsMargins(0, 0, 0, 0)
        self.footer_layout.setSpacing(space("xxs"))
        self.footer_layout.addWidget(self.cmd_line_widget)
        self.footer_layout.addWidget(self.fkeys_widget)

        # Main layout construction
        self.cmd_line_widget.setVisible(
            self._cfg.get("ui", "cmdline_visible", default=False)
        )
        self.fkeys_widget.setVisible(
            self._cfg.get("ui", "function_keys_visible", default=True)
        )
        main_layout.addLayout(self.footer_layout)

        # Configure status bar: permanently hidden.
        # All status notifications are routed to the active panel's own
        # status label via _show_panel_message() instead.
        _sb = self.statusBar()
        _sb.setSizeGripEnabled(False)
        _sb.hide()

    def _init_main_toolbar(self) -> None:
        """Main toolbar with the license badge, status widget and overflow handling."""
        self.main_toolbar = QToolBar("Main Toolbar", self)
        self.main_toolbar.setObjectName("MainToolBar")
        self.main_toolbar.setIconSize(QSize(32, 32))
        self.main_toolbar.setMovable(False)
        self.main_toolbar.setFloatable(False)
        self.main_toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.main_toolbar.customContextMenuRequested.connect(self._on_toolbar_context_menu)

        # Load settings visibility
        is_visible = self._cfg.get("ui", "toolbar_visible", default=True)
        self.main_toolbar.setVisible(is_visible)

        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.main_toolbar)

        # Setup license status badge anchored to the far right of main_toolbar
        self._license_badge = QToolButton(self.main_toolbar)
        self._license_badge.setCursor(Qt.PointingHandCursor)
        self._license_badge.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._license_badge.clicked.connect(self._open_paywall_dialog)

        from ..core.license_service import get_license_service
        self._license_svc = get_license_service()
        self._license_svc.state_changed.connect(self._update_license_badge)
        self._update_license_badge(self._license_svc.check())

        # Setup status bar widget on toolbar
        from .system_tools.status_bar_widget import StatusBarWidget
        self.status_bar_widget = StatusBarWidget(self.main_toolbar)
        self._status_widget_visible = self._cfg.get("ui", "status_widget_visible", default=True)
        self._toolbar_aux_actions = []
        spacer = QWidget(self.main_toolbar)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        spacer.setProperty("toolbar_spacer_widget", True)
        self._toolbar_dblclick_filter = None
        if sys.platform == "darwin":
            from .main_window_toolbar import _MacToolbarTitlebarDoubleClickFilter

            self._toolbar_dblclick_filter = _MacToolbarTitlebarDoubleClickFilter(self, self.main_toolbar)
            self.main_toolbar.installEventFilter(self._toolbar_dblclick_filter)
            spacer.installEventFilter(self._toolbar_dblclick_filter)
        for widget, label, callback in (
            (spacer, "", None),
            (self.status_bar_widget, tr("System Status (Click for details)"), self.status_bar_widget.toggle_popup),
            (self._license_badge, tr("License"), self._open_paywall_dialog),
        ):
            action = QWidgetAction(self.main_toolbar)
            action.setProperty("toolbar_aux", True)
            # Decorative spacer: no label, and assistive tech should skip it.
            action.setProperty("toolbar_spacer", widget is spacer)
            action.setDefaultWidget(widget)
            action.setText(label)
            if callback:
                action.triggered.connect(callback)
            self._toolbar_aux_actions.append(action)
        from .overflow_toolbar import OverflowController
        from .toolbar_layout import ToolbarLayoutController
        # Deterministic dropdown overflow instead of Qt's native extension button, which
        # expands in place on macOS/Fusion.  The right-anchored auxiliary widgets are
        # pinned so they never collapse; the chevron always sits to their right.
        self._toolbar_overflow = OverflowController(
            self.main_toolbar, pinned=[spacer, self.status_bar_widget, self._license_badge], parent=self)
        self._toolbar_overflow.chevron_action.setProperty("toolbar_aux", True)
        self._toolbar_overflow.widgets_recreated.connect(self._decorate_toolbar_widgets)
        self._toolbar_layout_controller = ToolbarLayoutController(
            self.main_toolbar, self.status_bar_widget, self._license_badge, self,
            overflow=self._toolbar_overflow)
        self._position_toolbar_right_widgets()
        self._system_status_panel = None
        self._disk_analyze_panel = None
        self._clean_panel = None
        self._recent_changes_panel = None
        self._uninstall_panel = None

    def _init_status_monitoring(self) -> None:
        """Connect the ATBSys status bridge to the toolbar status widget."""
        from atbcmder.core.atbsys.bridge import AtbSysBridge
        self._atbsys_bridge = AtbSysBridge.instance()
        self._mole_bridge = self._atbsys_bridge  # compatibility alias
        self._status_watch_consumer = f"toolbar:{id(self)}"
        self._atbsys_bridge.status_updated.connect(self.status_bar_widget.update_status)
        self.status_bar_widget.open_full_requested.connect(self._open_system_status_panel)
        self.status_bar_widget.hide_requested.connect(self._on_status_widget_hide_requested)
        self._sync_status_watch()

    def _init_operation_state(self) -> None:
        """Bookkeeping for running and backgrounded file operations."""
        self._op_worker = None
        self._op_dialog = None
        self._worker_dialogs: dict = {}
        self._active_workers = set()
        # Background operations: list of dicts with worker, dialog, progress_btn, title
        self._background_ops: list[dict] = []
        # VFS temp files handed to external viewers / audio player or actively uploading
        self._external_vfs_temps: set[str] = set()
        self._audio_vfs_temps: set[str] = set()
        self._active_vfs_uploads: set[str] = set()

    def _init_window_shortcuts(self) -> None:
        """Window-level actions for panel focus and tab management."""
        self.act_toggle_focus = QAction(self)
        self.act_toggle_focus.triggered.connect(self.toggle_panel_focus)
        self.addAction(self.act_toggle_focus)

        # Tab management shortcuts
        self.act_new_tab = QAction(self)
        self.act_new_tab.triggered.connect(self.cmd_NewTab)
        self.addAction(self.act_new_tab)

        self.act_close_tab = QAction(self)
        self.act_close_tab.triggered.connect(self.cmd_CloseTab)
        self.addAction(self.act_close_tab)

    def _make_cmd_wrapper(self, method_name: str):
        """Wrap a method for the command registry.

        The dynamic lookup respects runtime patching in tests, and the exposed method
        name lets execute_command inspect the real signature.
        """
        def _wrapper(*args, **kwargs):
            return getattr(self, method_name)(*args, **kwargs)

        _wrapper._target_method_name = method_name  # type: ignore[attr-defined]
        return _wrapper

    def _make_options_wrapper(self, page_title: str | None = None):
        def _opt_wrapper(*args, **kwargs):
            return self.cmd_Options(page_title) if page_title else self.cmd_Options()

        _opt_wrapper._target_method_name = "cmd_Options"  # type: ignore[attr-defined]
        return _opt_wrapper

    def _bind_command(self, name: str, func) -> None:
        if self.command_registry.is_registered(name):
            self.command_registry.bind_handler(name, func)
        else:
            self.command_registry.register(name, func)

    def _register_commands(self) -> None:
        """Bind every cmd_* method and the legacy/alias command IDs in the registry."""
        from atbcmder.core.cmd_registry import get_registry
        import atbcmder.core.commands  # noqa: F401 - Ensure all stubs are registered
        self.command_registry = get_registry()
        self._bind_cmd_methods()
        self._bind_command_aliases()
        self.command_registry.stub_executed.connect(self._on_stub_command_executed)

    def _bind_cmd_methods(self) -> None:
        """Register each cmd_<Name> method as cm_<Name>, plus the renamed handlers."""
        for attr_name in dir(self):
            if attr_name.startswith("cmd_"):
                attr = getattr(self, attr_name)
                if callable(attr):
                    cm_name = "cm_" + attr_name[4:]
                    if getattr(attr, "_is_stub_command", False) is True:
                        if not self.command_registry.is_registered(cm_name):
                            self.command_registry.register_stub(cm_name)
                        continue
                    wrapper = self._make_cmd_wrapper(attr_name)
                    if self.command_registry.is_registered(cm_name):
                        self.command_registry.bind_handler(cm_name, wrapper)
                    else:
                        self.command_registry.register(cm_name, wrapper)

        self._bind_command("cm_SwitchPanel", self._make_cmd_wrapper("toggle_panel_focus"))
        self._bind_command("cm_SelectOrDeselectFile", self._make_cmd_wrapper("cmd_SelectOrDeselectFile"))
        self._bind_command("cm_Open", self._make_cmd_wrapper("cmd_Open"))
        self._bind_command("toggle_panel_focus", self._make_cmd_wrapper("toggle_panel_focus"))
        self._bind_command("cm_MkDir", self._make_cmd_wrapper("cmd_MakeDir"))
        self._bind_command("cm_MakeDir", self._make_cmd_wrapper("cmd_MakeDir"))
        self._bind_command("cm_ShowHiddenFiles", self._make_cmd_wrapper("_toggle_show_hidden"))
        self._bind_command("cm_ShowSysFiles", self._make_cmd_wrapper("_toggle_show_hidden"))
        self._bind_command("cm_CalculateChecksum", self._make_cmd_wrapper("cmd_ChecksumCalc"))
        self._bind_command("cm_CheckSumCalc", self._make_cmd_wrapper("cmd_ChecksumCalc"))
        self._bind_command("cm_VerifyChecksum", self._make_cmd_wrapper("cmd_ChecksumVerify"))
        self._bind_command("cm_CheckSumVerify", self._make_cmd_wrapper("cmd_ChecksumVerify"))
        self._bind_command("cm_FileSearch", self._make_cmd_wrapper("cmd_Search"))
        self._bind_command("cm_ClearAll", self._make_cmd_wrapper("cmd_ClearAll"))
        self._bind_command("cm_FullScreen", self._make_cmd_wrapper("cmd_FullScreen"))
        self._bind_command("cm_Drives", self._make_cmd_wrapper("cmd_Drives"))
        self._bind_command("cm_HelpContents", self._make_cmd_wrapper("cmd_HelpContents"))
        self._bind_command("cm_FTPConnect", self._make_cmd_wrapper("cmd_FTPConnect"))
        self._bind_command("cm_FileDiff", self._make_cmd_wrapper("cmd_FileDiff"))
        self._bind_command("cm_CompareFiles", self._make_cmd_wrapper("cmd_CompareFiles"))
        self._bind_command("cm_CompareByContent", self._make_cmd_wrapper("cmd_CompareByContent"))
        self._bind_command("cm_NextTabCtrl", self._make_cmd_wrapper("cmd_NextTabCtrl"))
        self._bind_command("cm_PrevTabCtrl", self._make_cmd_wrapper("cmd_PrevTabCtrl"))
        self._bind_command("cm_NextTab", self._make_cmd_wrapper("cmd_NextTab"))
        self._bind_command("cm_PrevTab", self._make_cmd_wrapper("cmd_PrevTab"))
        self._bind_command("cm_FocusSwap", self._make_cmd_wrapper("cmd_FocusSwap"))
        self._bind_command("cm_ToggleBetweenPanels", self._make_cmd_wrapper("cmd_ToggleBetweenPanels"))
        self._bind_command("cm_GoToFirst", self._make_cmd_wrapper("cmd_GoToFirst"))
        self._bind_command("cm_GoToLast", self._make_cmd_wrapper("cmd_GoToLast"))
        self._bind_command("cm_GoToHome", self._make_cmd_wrapper("cmd_GoToHome"))
        self._bind_command("cm_GoToRoot", self._make_cmd_wrapper("cmd_GoToRoot"))
        self._bind_command("cm_GoToParent", self._make_cmd_wrapper("cmd_GoToParent"))

    def _bind_command_aliases(self) -> None:
        """Legacy command IDs, Options-page shortcuts and former placeholder IDs."""
        # Legacy command aliases (issue #265)
        _alias_method_map = {
            # Clipboard / File
            "cm_CopyFileNameToClip": "cmd_CopyNamesToClip",
            "cm_CopyNames": "cmd_CopyNamesToClip",
            "cm_CopyFullFilePathToClip": "cmd_CopyFullNamesToClip",
            "cm_CopyFullPath": "cmd_CopyFullNamesToClip",
            "cm_ShowCopyDialog": "cmd_Copy",
            "cm_CopyDialog": "cmd_Copy",
            "cm_ShowRenameDialog": "cmd_RenameOnly",
            "cm_ExtractFilesFromArchive": "cmd_ExtractFiles",
            # Navigation / Panel / Hotlist
            "cm_DirectoryHotlist": "cmd_DirHotList",
            "cm_DirectoryHotlistAdd": "cmd_AddDirToHotlist",
            "cm_GoToUp": "cmd_ChangeDirToParent",
            "cm_GoToPrev": "cmd_ViewHistoryPrev",
            "cm_GoToNext": "cmd_ViewHistoryNext",
            "cm_LeftOpen": "cmd_LeftOpenDrives",
            "cm_RightOpen": "cmd_RightOpenDrives",
            # View / Toggle
            "cm_ToggleHidden": "_toggle_show_hidden",
            "cm_ToggleShowHide": "_toggle_show_hidden",
            "cm_ShowCommandLine": "cmd_VisCmdLine",
            "cm_ShowButtons": "cmd_VisButtonbar",
            "cm_ToolBar": "cmd_VisButtonbar",
            "cm_ShowStatusBar": "cmd_VisStatusBar",
            "cm_ShowTabs": "cmd_VisTabHeader",
            "cm_ShowTabBar": "cmd_VisTabHeader",
            "cm_ShowDirTree": "cmd_TreeView",
            "cm_ShowTreePanel": "cmd_TreeView",
            "cm_ShowLog": "cmd_ViewLogFile",
            # Selection / Mark
            "cm_SelectAll": "cmd_MarkMarkAll",
            "cm_MarkEverything": "cmd_MarkMarkAll",
            "cm_UnmarkAll": "cmd_MarkUnmarkAll",
            "cm_UnmarkEverything": "cmd_MarkUnmarkAll",
            "cm_MarkGroup": "cmd_MarkPlus",
            "cm_UnmarkGroup": "cmd_MarkMinus",
            "cm_UnmarkCurrentExt": "cmd_UnmarkCurrentExtension",
            # Help / App / Window / Tabs
            "cm_HelpAbout": "cmd_About",
            "cm_HelpKeyboard": "cmd_Keyboard",
            "cm_Changelog": "cmd_ReleaseNotes",
            "cm_VisitHomepage": "cmd_VisitHomePage",
            "cm_CloseWindow": "cmd_Exit",
            "cm_ExitGracefully": "cmd_Exit",
            "cm_Duplicatetab": "cmd_DuplicateTab",
            "cm_SearchInFiles": "cmd_Search",
            "cm_ShowSysInfo": "cmd_SystemStatus",
            "cm_TabsList": "cmd_ShowTabsList",
            "cm_TabsPopup": "cmd_ShowTabsList",
        }
        for alias_name, target_method in _alias_method_map.items():
            self._bind_command(alias_name, self._make_cmd_wrapper(target_method))

        _options_page_aliases = {
            "cm_OpenAssoc": "File Associations",
            "cm_DirectoryHotlistConfigure": "Directory Hotlist",
            "cm_OptionsDirectoryHotlist": "Directory Hotlist",
            "cm_ShowOptions": None,
            "cm_QuickOptions": None,
            "cm_OptionsHotKeys": "Hotkeys",
            "cm_OptionsLanguage": "Language",
            "cm_OptionsColumns": "File Views",
            "cm_OptionsView": "File Views",
            "cm_OptionsFonts": "File Views",
            "cm_OptionsColors": "File Views",
            "cm_OptionsEditor": "Editor",
            "cm_OptionsViewer": "Viewer",
            "cm_OptionsPreview": "Viewer",
            "cm_OptionsFavorites": "Favorite Tabs",
            "cm_OptionsTabs": "Folder Tabs",
            "cm_ShowTabOptions": "Folder Tabs",
            "cm_OptionsToolbar": "Toolbar",
            "cm_OptionsButtons": "Toolbar",
            "cm_OptionsFileOperations": "Operations",
            "cm_OperationsConfig": "Operations",
        }
        from atbcmder.core.commands.command_aliases import COMMAND_ALIASES, OPTIONS_PAGE_ALIASES

        _options_page_aliases.update(OPTIONS_PAGE_ALIASES)
        for alias_name, page_title in _options_page_aliases.items():
            self._bind_command(alias_name, self._make_options_wrapper(page_title))

        # Former placeholder IDs that run an existing command (Epic #318).
        for alias_name, target_name in COMMAND_ALIASES.items():
            target_info = self.command_registry.get_info(target_name)
            if target_info is None or target_info.status != "implemented" or target_info.handler is None:
                logger.warning("Alias %s targets %s, which is not implemented", alias_name, target_name)
                continue
            self._bind_command(alias_name, target_info.handler)
            alias_info = self.command_registry.get_info(alias_name)
            if alias_info is not None and target_info.description:
                alias_info.description = target_info.description

    def _init_toolbar_items(self) -> None:
        """Fill the toolbars and drop non-menu QAction shortcuts so keyPressEvent resolves keys."""
        # ToolbarManager() already loaded the definitions: build each toolbar once.
        self.toolbar_mgr = ToolbarManager()
        self.apply_toolbar_appearance(reload_definition=False)
        self.apply_middle_toolbar_appearance(reload_definition=False)

        # Clear all hardcoded QAction shortcuts to let keyPressEvent resolve them contextually.
        # Menu bar actions keep theirs (Edit > Undo, Spotlight Search), exactly as they do
        # after retranslate_ui() rebuilds the menu bar.
        menu_actions = {id(a) for acts in getattr(self, "_cmd_actions", {}).values() for a in acts}
        menu_actions.update(id(a) for a in getattr(self, "_owned_menu_actions", ()))
        for action in self.findChildren(QAction):
            if id(action) not in menu_actions:
                action.setShortcut(QKeySequence())

    def _finish_startup(self) -> None:
        """Focus the left panel, log the start and kick off the deferred startup checks."""
        # Prevent test suite from writing config to disk
        if "pytest" in sys.modules:
            self._cfg.save = lambda: None

        # Ensure left panel gets focus and is active at startup
        self._set_active_panel(self.left_panel)
        view = self.left_panel.current_view()
        if view:
            view.setFocus()

        write_log(
            f"Program start ({getpass.getuser()}/{platform.node()})",
            categories=[LogCategory.START_SHUTDOWN],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )

        # Global hotkey
        self.hotkey_worker = None
        self._update_global_hotkey_status()

        self._check_for_updates_on_startup()
        self._update_view_actions_state()
        self._init_complete = True
        self._apply_footer_metrics()
        ThemeManager.instance().theme_changed.connect(self._on_appearance_changed)
        self._update_window_title()

    def _show_release_notes(self, from_version: str | None = None) -> None:
        try:
            from shiboken6 import isValid
            if not isValid(self):
                return
        except ImportError:
            pass
        dlg = ReleaseNotesDialog(self, from_version=from_version, target_version=__version__)
        dlg.exec()

    def _init_system_tray(self) -> None:
        app = QApplication.instance()
        if app:
            app.setQuitOnLastWindowClosed(False)

        icon = get_app_icon()
        if icon.isNull():
            icon = self.windowIcon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        tray_icon = get_tray_icon()
        if tray_icon.isNull():
            tray_icon = icon
        self.tray_icon = QSystemTrayIcon(tray_icon, self)
        self.tray_menu = QMenu(self)

        self.action_tray_restore = self.tray_menu.addAction(tr("Show Main Window"))
        self.action_tray_restore.triggered.connect(self.restore_or_activate_window)

        self.tray_menu.addSeparator()

        self.action_tray_options = self.tray_menu.addAction(tr("Options"))
        self.action_tray_options.triggered.connect(self.cmd_Options)

        self.tray_menu.addSeparator()

        self.action_tray_exit = self.tray_menu.addAction(tr("Exit"))
        self.action_tray_exit.triggered.connect(self.close)
        # We DO NOT setContextMenu(self.tray_menu) because on macOS Accessory mode,
        # native menus can get stuck. Instead, we popup manually on Context click.
        self.tray_menu.aboutToHide.connect(self._on_tray_menu_hidden)
        self.tray_icon.activated.connect(self._on_tray_icon_activated)

    def moveEvent(self, event: QMoveEvent) -> None:
        super().moveEvent(event)
        self._update_tracked_geometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_tracked_geometry()
        if getattr(self, "_init_complete", False):
            self._update_footer_layout()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        from .accessibility import apply_accessibility
        apply_accessibility(self)
        self._apply_native_titlebar_style()
        self._update_tray_visibility(is_visible=True)
        self._position_toolbar_right_widgets()
        self._update_tracked_geometry()
        if getattr(self, "_init_complete", False):
            self._update_footer_layout()

    def hideEvent(self, event: QEvent) -> None:
        super().hideEvent(event)
        self._update_tray_visibility(is_visible=False)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            if not self.isMinimized():
                self._update_tracked_geometry()
            if self.isMinimized() and self._minimize_to_tray_enabled:
                # Delay hiding by 600ms to allow Cocoa minimize animation to complete,
                # preventing a blank grey screen when restoring.
                QTimer.singleShot(600, self._hide_to_tray)
        elif event.type() == QEvent.Type.PaletteChange:
            # macOS dark ↔ light mode switch: flush the SVG icon cache and
            # redraw all toolbar buttons so tinted Lucide icons stay correct.
            # Guard against being called during __init__ before toolbar_mgr is built.
            if getattr(self, "_init_complete", False) and hasattr(self, "toolbar_mgr") and hasattr(self, "main_toolbar"):
                try:
                    from .utils import invalidate_icon_cache
                    invalidate_icon_cache()
                    from ..core.fs_model import _icon_cache_clear
                    _icon_cache_clear()
                except Exception as exc:  # Stale icons refresh on the next repaint.
                    logger.debug("Failed to invalidate icon cache on PaletteChange: %s", exc)
                if ThemeManager.instance().get_theme() != "stylish":
                    QTimer.singleShot(0, self.populate_toolbar)
        elif event.type() == QEvent.Type.FontChange and getattr(self, "_init_complete", False):
            self._apply_footer_metrics()
        elif event.type() == QEvent.Type.ActivationChange and getattr(self, "_init_complete", False):
            self._sync_macos_centered_title()
        super().changeEvent(event)


    def toggle_panel_focus(self) -> None:
        """Switch active panel focus to the current view of the opposite panel."""
        opposite = self._opposite_panel()
        view = opposite.current_view()
        if view:
            view.setFocus()
            self._set_active_panel(opposite)

    @staticmethod
    def _accepts_key_event(target: object) -> bool:
        """Return True when *target* expects a QKeyEvent positional argument."""
        try:
            sig = inspect.signature(target)  # type: ignore[arg-type]
        except (ValueError, TypeError):
            return False
        params = [
            p for p in sig.parameters.values()
            if p.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        ]
        if "event" in sig.parameters:
            return True
        return (
            len(params) == 1
            and params[0].name not in (
                "checked", "initial_page", "index", "percent", "command", "cmd_name",
            )
            and params[0].default is inspect.Parameter.empty
        )

    def execute_command(self, cmd: str, event: QKeyEvent | None = None) -> None:
        info = self.command_registry.get_info(cmd)
        handler = info.handler if info else None
        # If the command is a stub (no real handler), try the corresponding
        # cmd_* method on MainWindow as a fallback.
        if info and info.status == "stub":
            method_name = "cmd_" + cmd[3:] if cmd.startswith("cm_") else None
            if method_name:
                method = getattr(self, method_name, None)
                if callable(method):
                    if event is not None and MainWindow._accepts_key_event(method):
                        method(event)
                    else:
                        method()
                    self.command_executed.emit(cmd)
                    return
            # No matching method — delegate to CommandRegistry for unified stub feedback.
            self.command_registry.execute(cmd)
            return
        # Handle "custom_command" — legacy fallback that maps to cm_View on F3.
        if cmd == "custom_command":
            self.cmd_View()
            self.command_executed.emit(cmd)
            return
        if handler:
            target_name = getattr(handler, "_target_method_name", None)
            target = getattr(self, target_name, handler) if target_name else handler
            if event is not None and MainWindow._accepts_key_event(target):
                self.command_registry.execute(cmd, event)
            else:
                self.command_registry.execute(cmd)
            self.command_executed.emit(cmd)
        else:
            logger.warning("Unknown command: %s", cmd)

    def cmd_SelectOrDeselectFile(self, event: QKeyEvent | str | None = None) -> None:
        if self.active_panel:
            view = self.active_panel.current_view()
            if view:
                calculate_size = True
                if event and not isinstance(event, str):
                    if event.key() == Qt.Key.Key_Insert:
                        calculate_size = False
                view.select_or_deselect_current(calculate_size=calculate_size)

    def cmd_SwitchPanel(self) -> None:
        self.toggle_panel_focus()

    def cmd_ToggleBetweenPanels(self) -> None:
        self.toggle_panel_focus()

    def _on_active_item_changed(self, filepath: str) -> None:
        panel = self.sender()
        if panel == self.active_panel:
            opp = self._opposite_panel()
            if opp and opp.is_quick_view_active():
                self._pending_quick_view_path = filepath
                self._quick_view_timer.start()

    def _on_quick_view_timer_timeout(self) -> None:
        opp = self._opposite_panel()
        if opp and opp.is_quick_view_active() and self._pending_quick_view_path:
            entry = self.active_panel.current_model().get_active_entry()
            if getattr(entry, "path", "") != self._pending_quick_view_path:
                entry = None
            opp.update_quick_view(self._pending_quick_view_path, entry)

    def cmd_QuickView(self, checked: bool | None = None) -> None:
        if not self.active_panel:
            return
        opp = self._opposite_panel()
        if not opp:
            return
        is_active = opp.is_quick_view_active()
        opp.set_quick_view_mode(not is_active)
        if not is_active:
            # Turned on
            entry = self.active_panel.current_model().get_active_entry()
            if entry:
                opp.update_quick_view(entry.path, entry)
        if hasattr(self, '_update_view_actions_state'):
            self._update_view_actions_state()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cmd = HotkeyManager().resolve_key("Main", event)
        if cmd:
            self.execute_command(cmd, event)
            event.accept()
            return
        super().keyPressEvent(event)

    def _set_active_panel(self, panel: FilePanel, *, focus_view: bool = True) -> None:
        if self._last_active_panel != panel:
            # Symmetric Flip for Quick View
            if panel.is_quick_view_active():
                panel.set_quick_view_mode(False)
                opp = self.left_panel if panel == self.right_panel else self.right_panel
                opp.set_quick_view_mode(True)
                # Immediately load selected item
                entry = panel.current_model().get_active_entry()
                if entry:
                    opp.update_quick_view(entry.path, entry)

            if self._last_active_panel:
                try:
                    if hasattr(self._last_active_panel, "set_active_appearance"):
                        self._last_active_panel.set_active_appearance(False)
                    old_m = self._last_active_panel.current_model()
                    if old_m and hasattr(old_m, "set_active_panel"):
                        old_m.set_active_panel(False)
                    old_v = self._last_active_panel.current_view()
                    if old_v and hasattr(old_v, "viewport"):
                        old_v.viewport().update()
                except (RuntimeError, AttributeError):
                    pass
            self._last_active_panel = panel
            self._update_cmd_prompt()
            if self._last_active_panel:
                try:
                    if hasattr(self._last_active_panel, "set_active_appearance"):
                        self._last_active_panel.set_active_appearance(True)
                    new_m = self._last_active_panel.current_model()
                    if new_m and hasattr(new_m, "set_active_panel"):
                        new_m.set_active_panel(True)
                    new_v = self._last_active_panel.current_view()
                    if new_v:
                        if focus_view:
                            new_v.setFocus()
                        if hasattr(new_v, "viewport"):
                            new_v.viewport().update()
                except (RuntimeError, AttributeError):
                    pass

            if hasattr(self, '_update_view_actions_state'):
                self._update_view_actions_state()
        if not panel.is_active:
            panel.set_active_appearance(True)
        middle = getattr(self, "middle_toolbar_bar", None)
        if middle is not None:
            middle.update_direction()
        self._update_window_title()

    def _update_view_actions_state(self) -> None:
        if not self.active_panel:
            return

        tab = self.active_panel.current_tab()
        if not tab:
            return

        is_brief = tab.is_brief_view()
        is_thumb = tab.is_thumbnail_view()
        is_cols = tab.is_columns_view()
        is_flat = tab.is_flat_view()
        tree_mode = tab.get_tree_mode()

        left_tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        right_tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        is_tree_both = (
            left_tab is not None and left_tab.get_tree_mode() == "split" and
            right_tab is not None and right_tab.get_tree_mode() == "split"
        )

        opp = self._opposite_panel()
        is_quick = opp.is_quick_view_active() if opp else False

        if not hasattr(self, '_cmd_actions'):
            return

        def set_checked(cmd_id: str, checked: bool) -> None:
            for act in self._cmd_actions.get(cmd_id, []):
                if act.isCheckable():
                    was_blocked = act.blockSignals(True)
                    act.setChecked(checked)
                    act.blockSignals(was_blocked)
                    if hasattr(self, 'main_toolbar') and self.main_toolbar:
                        w = self.main_toolbar.widgetForAction(act)
                        if w:
                            w.setToolTip("")

        set_checked("cm_BriefView", is_brief)
        set_checked("cm_ColumnsView", is_cols)
        set_checked("cm_ThumbnailsView", is_thumb)
        set_checked("cm_FlatView", is_flat)
        set_checked("cm_TreeView", tree_mode == "tree_only")
        set_checked("cm_TreeViewSplit", tree_mode == "split")
        set_checked("cm_TreeViewBoth", is_tree_both)
        set_checked("cm_QuickView", is_quick)

    def _on_app_state_changed(self, state: Qt.ApplicationState) -> None:
        active = (state == Qt.ApplicationState.ApplicationActive)
        for panel in (self.left_panel, self.right_panel):
            for tab in panel.tabs:
                if hasattr(tab, 'model') and tab.model:
                    tab.model.set_app_active(active)
        if active and not self.isVisible() and getattr(self, "_minimize_to_tray_enabled", False):
            if getattr(self, "_tray_menu_active", False) or (hasattr(self, "tray_menu") and self.tray_menu.isVisible()):
                return
            self.restore_or_activate_window()

    def _on_focus_changed(self, old: QWidget | None, now: QWidget | None) -> None:
        if not now:
            return
        p: QWidget | None = now
        visited: set[QWidget] = set()
        while p:
            visited.add(p)
            if isinstance(p, FilePanel):
                if p.is_quick_view_active() and p._quick_view_container:
                    if (
                        p._quick_view_container in visited
                        or getattr(p, "main_stack", None) in visited
                        or now == p
                        or p._quick_view_container.isAncestorOf(now)
                    ):
                        break
                editing_path = hasattr(p, "breadcrumb_bar") and getattr(p.breadcrumb_bar, "is_editing", False)
                preserve_input_focus = isinstance(now, QLineEdit) or editing_path
                self._set_active_panel(p, focus_view=not preserve_input_focus)
                break
            p = p.parentWidget()

    def _update_cmd_prompt(self) -> None:
        if hasattr(self, "cmd_line_widget") and self.cmd_line_widget.isHidden():
            return
        if self.active_panel and self.active_panel.current_model():
            model = self.active_panel.current_model()
            path = model.current_path
            tooltip = (
                f"{tr('Execute system commands directly.\n\nUse \'cd\' to quickly change the panel\'s directory.\nUse UP/DOWN arrows for command history.')}\n"
                f"{tr('Press \'/\' to activate command mode.')}\n{path}"
            )
            if self.cmd_prompt.toolTip() != tooltip:
                self.cmd_prompt.setToolTip(tooltip)
            prompt_format = (
                tr("[Semantic] %s $") if model.is_semantic_results else tr("%s $")
            )
            prefix, suffix = prompt_format.split("%s", maxsplit=1)
            metrics = self.cmd_prompt.fontMetrics()
            full_text = prefix + path + suffix
            full_width = metrics.horizontalAdvance(full_text)
            maximum = min(self._COMMAND_PROMPT_MAX_WIDTH, max(80, self.width() - self.cmd_edit.minimumWidth() - 40))
            if full_width <= maximum:
                display_path = path
                display_text = prefix + display_path + suffix
                actual_width = full_width
            else:
                path_width = max(
                    1, maximum - metrics.horizontalAdvance(prefix + suffix)
                )
                display_path = metrics.elidedText(
                    path, Qt.TextElideMode.ElideLeft, path_width
                )
                display_text = prefix + display_path + suffix
                # For elided paths, set exactly to MAX_WIDTH (elide guarantees it fits)
                actual_width = maximum
            if (
                self.cmd_prompt.minimumWidth() != actual_width
                or self.cmd_prompt.maximumWidth() != actual_width
            ):
                self.cmd_prompt.setFixedWidth(actual_width)
            if self.cmd_prompt.text() != display_text:
                self.cmd_prompt.setText(display_text)

    @property
    def active_panel(self) -> FilePanel | None:
        right = getattr(self, "right_panel", None)
        left = getattr(self, "left_panel", None)
        focus = QApplication.focusWidget()
        for panel in (right, left):
            if not panel or not focus:
                continue
            if panel.hasFocus() or panel.isAncestorOf(focus):
                if hasattr(panel, "is_quick_view_active") and panel.is_quick_view_active():
                    continue
                return panel
        last = getattr(self, "_last_active_panel", None)
        if last is not None and not (hasattr(last, "is_quick_view_active") and last.is_quick_view_active()):
            return last
        for panel in (left, right):
            if panel is not None and not (hasattr(panel, "is_quick_view_active") and panel.is_quick_view_active()):
                return panel
        return last or left or right

    @active_panel.setter
    def active_panel(self, panel: "FilePanel | None") -> None:
        self._last_active_panel = panel
        if hasattr(self, "left_panel") and hasattr(self, "right_panel"):
            self._update_window_title()

    def _opposite_panel(self) -> FilePanel | None:
        right = getattr(self, "right_panel", None)
        left = getattr(self, "left_panel", None)
        if not left or not right:
            return None
        return right if self.active_panel == left else left

    def _on_left_equal_clicked(self) -> None:
        lm = self.left_panel.current_model() if hasattr(self, 'left_panel') else None
        rm = self.right_panel.current_model() if hasattr(self, 'right_panel') else None
        if lm and rm:
            lm.navigate_to(rm.current_path)

    def _on_right_equal_clicked(self) -> None:
        lm = self.left_panel.current_model() if hasattr(self, 'left_panel') else None
        rm = self.right_panel.current_model() if hasattr(self, 'right_panel') else None
        if lm and rm:
            rm.navigate_to(lm.current_path)

    def _on_files_dropped(self, sources: list[str], dest_dir: str, move: bool) -> None:
        self._execute_copy_move(sources, dest_dir, move)

    def _panel_path(self, panel: FilePanel | None) -> str:
        try:
            model = panel.current_model() if panel is not None else None
        except RuntimeError:
            return ""
        return getattr(model, "current_path", "") or ""

    def _update_window_title(self) -> None:
        """Title the window with the active panel's side badge and folder (#453).

        On macOS the title bar also shows the active folder's icon through the
        window file path; it is cleared for archive, network and search paths.
        """
        from .window_title import is_local_folder, window_title
        left_panel = getattr(self, "left_panel", None)
        right_panel = getattr(self, "right_panel", None)
        active = getattr(self, "_last_active_panel", None) or left_panel
        active_path = self._panel_path(active)
        if active is right_panel and right_panel is not None:
            side = "right"
        elif active is left_panel and left_panel is not None:
            side = "left"
        else:
            side = ""
        title = window_title(active_path, side)
        if self.windowTitle() != title:
            self.setWindowTitle(title)
        file_path = active_path if is_local_folder(active_path) else ""
        if self.windowFilePath() != file_path:
            self.setWindowFilePath(file_path)
        self._sync_macos_centered_title()

    def retranslate_ui(self) -> None:
        """Re-apply translations to window title and menu bar."""
        if getattr(self, "_toolbar_overflow", None) is not None:
            self._toolbar_overflow.retranslate_ui()
        self._update_window_title()
        self.menuBar().clear()
        self._init_menu()
        self.populate_toolbar()
        if hasattr(self, "_toolbar_aux_actions") and len(self._toolbar_aux_actions) >= 3:
            self._toolbar_aux_actions[1].setText(tr("System Status (Click for details)"))
            self._toolbar_aux_actions[2].setText(tr("License"))
        if hasattr(self, "middle_toolbar_bar") and self.middle_toolbar_bar:
            self.middle_toolbar_bar.retranslate_ui()

        if hasattr(self, "tray_icon") and self.tray_icon:
            self.tray_icon.setToolTip(tr("ATBCmder"))
            self.action_tray_restore.setText(tr("Show Main Window"))
            self.action_tray_options.setText(tr("Options"))
            self.action_tray_exit.setText(tr("Exit"))

        # Retranslate F-keys
        if hasattr(self, '_fkey_buttons'):
            for item in self._fkey_buttons:
                if len(item) == 3:
                    msgid, tip_desc, btn = item
                    btn.setText(tr(msgid))  # i18n: dynamic
                    fkey_key = msgid if msgid.startswith("fkey_") else f"fkey_{msgid.split()[0]}"
                    update_rich_tooltip(btn, fkey_key)
                else:
                    msgid, btn = item
                    btn.setText(tr(msgid))  # i18n: dynamic
                    fkey_key = msgid if msgid.startswith("fkey_") else f"fkey_{msgid.split()[0]}"
                    update_rich_tooltip(btn, fkey_key)

        self._apply_footer_metrics()

        # Retranslate status bars
        self.left_panel.current_model().update_status()
        self.right_panel.current_model().update_status()
        for panel in (self.left_panel, self.right_panel):
            panel.retranslate_ui()
            panel.update_mask_status()

        # Retranslate license badge
        if hasattr(self, '_license_svc') and self._license_svc:
            self._update_license_badge(self._license_svc.check())

        # Retranslate system status HUD & panel
        if hasattr(self, "status_bar_widget") and self.status_bar_widget:
            self.status_bar_widget.retranslate_ui()
        self._position_toolbar_right_widgets()
        status_panel = getattr(self, "_system_status_panel", None)
        if status_panel is not None and shiboken_is_valid(status_panel):
            status_panel.retranslate_ui()
        queue_indicator = getattr(self, "_queue_indicator", None)
        if queue_indicator is not None and shiboken_is_valid(queue_indicator):
            queue_indicator.retranslate_ui()

    def _create_toolbar_action(self, item: ToolbarItem, parent: QWidget | QMenu) -> QAction | None:
        if item.item_type == "separator":
            a = QAction(parent)
            a.setSeparator(True)
            return a

        icon_sz = self._toolbar_metrics().icon_size
        if item.item_type == "menu":
            label = tr("More") if item.tooltip == "More" and not item.label_override else tr(item.label_override or item.tooltip or "")  # i18n: dynamic
            menu = QMenu(label, parent)
            # Use a separate action instead of menu.menuAction(): PySide parents the
            # menuAction wrapper to the menu and the menu wrapper to that action once
            # action.menu() is called, and gc.collect() then destroys that isolated
            # cycle (and the C++ submenu) for nested menus. A parent-owned action with
            # setMenu() keeps both wrappers anchored to the parent's ownership tree.
            menu_action = QAction(label, parent)
            if item.icon_name:
                icon = get_action_icon(item.command_id or "", item.icon_name, size=icon_sz)
                menu.setIcon(icon)
                menu_action.setIcon(icon)
            menu_action.setMenu(menu)
            for child in item.children:
                child_action = self._create_toolbar_action(child, menu)
                if child_action:
                    menu.addAction(child_action)
            return menu_action

        if item.command_id is None and item.item_type not in ("separator", "menu", "spacer"):
            return None

        icon = QIcon(item.icon_path) if item.icon_path else get_action_icon(item.command_id or "", item.icon_name, size=icon_sz)
        if icon.isNull() and (item.label_override or item.tooltip or item.command_id):
            fallback_text = item.label_override or item.tooltip or item.command_id or ""
            icon = generate_fallback_icon(fallback_text, size=icon_sz)

        # Use description for tooltip/statustip if possible
        description = item.tooltip
        if not description and item.command_id:
            global_info = get_registry().get_info(CMD_ALIASES.get(item.command_id, item.command_id))
            if global_info and global_info.description:
                description = global_info.description
        if not description:
            description = item.command_id or ""

        translated_desc = tr(description)  # i18n: dynamic
        action_text = tr(item.label_override) if item.label_override else translated_desc  # i18n: dynamic
        action = QAction(icon, action_text, parent)
        action.setProperty("is_toolbar_action", True)
        action.setProperty("base_desc", translated_desc)
        if item.command_id:
            action.setProperty("command_id", item.command_id)

        # Suppress native Qt tooltips on toolbar actions in favor of rich InteractiveToolTip cards
        action.setToolTip("")
        action.setStatusTip(translated_desc)

        if item.item_type == "button" and item.command_id:
            CHECKABLE = {"cm_BriefView", "cm_ColumnsView", "cm_ThumbnailsView", "cm_FlatView"}
            if item.command_id in CHECKABLE:
                action.setCheckable(True)
                action.triggered.connect(lambda checked=False, cid=item.command_id: self.command_registry.execute(cid, checked=checked))
            else:
                action.triggered.connect(lambda checked=False, cid=item.command_id: self.command_registry.execute(cid))
        elif item.item_type == "external" and item.command_id:
            action.triggered.connect(lambda checked=False, i=item: self._execute_external(i))

        if hasattr(self, '_cmd_actions') and item.command_id:
            self._cmd_actions.setdefault(item.command_id, []).append(action)

        return action

    def show_context_menu(self, pos: QPoint, panel: FilePanel | None = None, background: bool = False, exec_menu: bool = True) -> QMenu | None:
        if not panel:
            panel = self.active_panel
        if not panel:
            return None
        if panel != self.active_panel and hasattr(self, "_set_active_panel"):
            self._set_active_panel(panel)

        menu = QMenu(self)

        model = panel.current_model()
        selected_paths = []
        is_archive = False
        if model:
            selected_entries = model.selected_entries()
            selected_paths = [e.path for e in selected_entries if e.name != ".."]
            if not selected_paths and not background:
                view = panel.current_view()
                if view:
                    row = view.currentIndex().row()
                    if row >= 0:
                        entry = model.entry_at(row)
                        if entry and entry.name != "..":
                            selected_paths = [entry.path]
                            if entry.path.lower().endswith(('.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.rar')):
                                is_archive = True
            elif selected_entries:
                if any(e.path.lower().endswith(('.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z', '.rar')) for e in selected_entries):
                    is_archive = True

        if not background:
            # --- Foreground Menu (File Selected) ---
            if model and getattr(model, "is_search_results", False) and selected_paths:
                act_goto = QAction(get_action_icon(None, "go-jump"), tr("&Go to File"), menu)
                act_goto.triggered.connect(lambda checked=False, p=selected_paths[0]: self._navigate_to_file(p))
                menu.addAction(act_goto)
                menu.addSeparator()

            act_open = QAction(get_action_icon("cm_Execute", "document-open"), tr("Open"), menu)
            act_open.triggered.connect(self.cmd_Execute)
            menu.addAction(act_open)

            # Add Open With submenu
            open_with_menu = menu.addMenu(get_action_icon("cm_Options", "preferences-system"), tr("Open With"))

            if selected_paths and sys.platform == "darwin":
                from atbcmder.platform.mac_utils import get_apps_for_file
                apps = get_apps_for_file(selected_paths[0])
                for app_name, app_path in apps:
                    act_app = open_with_menu.addAction(get_action_icon(None, "preferences-system"), app_name)
                    act_app.triggered.connect(lambda checked=False, p=app_path, paths=selected_paths: self._open_with_app(p, paths))
                if apps:
                    open_with_menu.addSeparator()

            # Add "Other..."
            act_other = open_with_menu.addAction(get_action_icon(None, "preferences-system"), tr("Other..."))
            act_other.triggered.connect(lambda checked=False, paths=selected_paths: self._open_with_other(paths))

            menu.addSeparator()

            act_pack = QAction(get_action_icon("cm_PackFiles"), tr("Pack here..."), menu)
            act_pack.triggered.connect(lambda checked=False, p=panel, s=selected_paths: self.cmd_PackHere(p, s))
            menu.addAction(act_pack)

            if is_archive:
                act_extract = QAction(get_action_icon("cm_ExtractFiles"), tr("Extract here..."), menu)
                act_extract.triggered.connect(lambda checked=False, p=panel, s=selected_paths: self.cmd_ExtractHere(p, s))
                menu.addAction(act_extract)

            menu.addSeparator()

            act_move = QAction(get_action_icon("cm_Move"), tr("Move"), menu)
            act_move.setShortcut(QKeySequence("F6"))
            act_move.triggered.connect(self.cmd_Move)
            menu.addAction(act_move)

            act_copy = QAction(get_action_icon("cm_Copy"), tr("Copy"), menu)
            act_copy.setShortcut(QKeySequence("F5"))
            act_copy.triggered.connect(self.cmd_Copy)
            menu.addAction(act_copy)

            act_rename = QAction(get_action_icon("cm_RenameOnly"), tr("Rename"), menu)
            act_rename.setShortcut(QKeySequence("Shift+F6"))
            act_rename.triggered.connect(self.cmd_RenameOnly)
            menu.addAction(act_rename)

            act_del = QAction(get_action_icon("cm_Delete"), tr("Delete"), menu)
            act_del.setShortcut(QKeySequence("F8"))
            act_del.triggered.connect(self.cmd_Delete)
            menu.addAction(act_del)

            menu.addSeparator()

            act_mkdir = QAction(get_action_icon("cm_MakeDir"), tr("New Folder"), menu)
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)
            menu.addAction(act_mkdir)

            act_newfile = QAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"), menu)
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)
            menu.addAction(act_newfile)

            menu.addSeparator()

            act_cut_clip = QAction(get_action_icon("cm_CutToClipboard", "edit-cut"), tr("Cut"), menu)
            act_cut_clip.setShortcut(QKeySequence("Ctrl+X"))
            act_cut_clip.triggered.connect(self.cmd_CutToClipboard)
            menu.addAction(act_cut_clip)

            act_copy_clip = QAction(get_action_icon("cm_CopyToClipboard", "edit-copy"), tr("Copy (to clipboard)"), menu)
            act_copy_clip.setShortcut(QKeySequence("Ctrl+C"))
            act_copy_clip.triggered.connect(self.cmd_CopyToClipboard)
            menu.addAction(act_copy_clip)

            act_paste = QAction(get_action_icon("cm_PasteFromClipboard", "edit-paste"), tr("Paste"), menu)
            act_paste.setShortcut(QKeySequence("Ctrl+V"))
            act_paste.triggered.connect(self.cmd_PasteFromClipboard)
            menu.addAction(act_paste)

            menu.addSeparator()

            act_props = QAction(get_action_icon("cm_FileProperties"), tr("Properties"), menu)
            act_props.setShortcut(QKeySequence("Alt+Enter"))
            act_props.triggered.connect(self.cmd_FileProperties)
            menu.addAction(act_props)

            if sys.platform == "darwin" or sys.platform.startswith("linux"):
                from ..platform.file_manager import reveal_in_file_manager_label
                menu.addSeparator()
                act_reveal = QAction(get_action_icon(None, "reveal-finder"), reveal_in_file_manager_label(), menu)
                act_reveal.triggered.connect(
                    lambda checked=False, paths=selected_paths: self._reveal_in_finder(paths)
                )
                menu.addAction(act_reveal)

            # If directory, add Analyze Disk Usage...
            dir_to_analyze = None
            if selected_paths:
                for p in selected_paths:
                    if os.path.isdir(p):
                        dir_to_analyze = p
                        break
            elif model:
                entry = model.get_active_entry()
                if entry and entry.is_dir and entry.name != "..":
                    dir_to_analyze = entry.path

            if dir_to_analyze:
                menu.addSeparator()
                act_analyze_disk = QAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."), menu)
                act_analyze_disk.triggered.connect(
                    lambda checked=False, p=dir_to_analyze: self._open_disk_analyze_panel(p)
                )
                menu.addAction(act_analyze_disk)

        else:
            # --- Background Menu (Empty Space) ---
            act_refresh = QAction(get_action_icon("cm_Refresh"), tr("Refresh"), menu)
            act_refresh.setShortcut(QKeySequence("F9"))
            act_refresh.triggered.connect(self.cmd_Refresh)
            menu.addAction(act_refresh)

            sort_menu = menu.addMenu(get_action_icon(None, "view-sort-ascending"), tr("Sort by"))

            act_sort_name = QAction(get_action_icon(None, "view-sort-ascending"), tr("Name"), sort_menu)
            act_sort_name.triggered.connect(self.cmd_SortByName)
            sort_menu.addAction(act_sort_name)

            act_sort_ext = QAction(get_action_icon(None, "view-sort-ascending"), tr("Extension"), sort_menu)
            act_sort_ext.triggered.connect(self.cmd_SortByExt)
            sort_menu.addAction(act_sort_ext)

            act_sort_size = QAction(get_action_icon(None, "view-sort-ascending"), tr("Size"), sort_menu)
            act_sort_size.triggered.connect(self.cmd_SortBySize)
            sort_menu.addAction(act_sort_size)

            act_sort_date = QAction(get_action_icon(None, "view-sort-ascending"), tr("Date"), sort_menu)
            act_sort_date.triggered.connect(self.cmd_SortByDate)
            sort_menu.addAction(act_sort_date)

            act_sort_attr = QAction(get_action_icon(None, "view-sort-ascending"), tr("Attributes"), sort_menu)
            act_sort_attr.triggered.connect(self.cmd_SortByAttr)
            sort_menu.addAction(act_sort_attr)

            menu.addSeparator()

            act_mkdir_bg = QAction(get_action_icon("cm_MakeDir"), tr("New Folder"), menu)
            act_mkdir_bg.setShortcut(QKeySequence("F7"))
            act_mkdir_bg.triggered.connect(self.cmd_MakeDir)
            menu.addAction(act_mkdir_bg)

            act_newfile_bg = QAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"), menu)
            act_newfile_bg.setShortcut(QKeySequence("Shift+F4"))
            act_newfile_bg.triggered.connect(self.cmd_EditNew)
            menu.addAction(act_newfile_bg)

            act_paste = QAction(get_action_icon("cm_PasteFromClipboard", "edit-paste"), tr("Paste"), menu)
            act_paste.setShortcut(QKeySequence("Ctrl+V"))
            act_paste.triggered.connect(self.cmd_PasteFromClipboard)
            menu.addAction(act_paste)

            menu.addSeparator()

            act_props = QAction(get_action_icon("cm_Properties"), tr("Properties"), menu)
            act_props.triggered.connect(self.cmd_Properties)
            menu.addAction(act_props)

            curr_dir = panel.current_model().current_path if panel and panel.current_model() else ""
            if curr_dir and os.path.isdir(curr_dir):
                menu.addSeparator()
                act_analyze_bg = QAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."), menu)
                act_analyze_bg.triggered.connect(
                    lambda checked=False, p=curr_dir: self._open_disk_analyze_panel(p)
                )
                menu.addAction(act_analyze_bg)

        menu.addSeparator()
        act_terminal = QAction(get_action_icon("cm_RunTerm"), tr("Open System Terminal Here"), menu)
        act_terminal.setEnabled(model is not None)
        act_terminal.triggered.connect(lambda checked=False, p=panel: self.cmd_RunTerm(panel=p))
        menu.addAction(act_terminal)

        def _enable_context_shortcuts(target_menu: QMenu) -> None:
            for act in target_menu.actions():
                if not act.shortcut().isEmpty():
                    act.setShortcutVisibleInContextMenu(True)
                sub = act.menu()
                if sub is not None:
                    _enable_context_shortcuts(sub)

        _enable_context_shortcuts(menu)

        if exec_menu and pos is not None:
            menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            try:
                menu.exec(pos)
            finally:
                _safe_delete_later(menu)
        return menu

    def _wire_vfs_editor_temp_lifecycle(self, editor: EditorWindow, vfs_path: str, tmp_path: str) -> None:
        """Upload temp edits back to VFS and defer temp-file removal while uploads run.

        A failed or cancelled upload keeps the editor dirty and the temp file on
        disk, so closing the window can never silently drop the user's edits.
        """
        state = {"active_uploads": 0, "pending_unlink": False, "upload_failed": False}

        def _unlink_if_idle() -> None:
            if state["active_uploads"] > 0:
                state["pending_unlink"] = True
                return
            _discard_vfs_temp(tmp_path)

        def _on_save(saved_path: str = "") -> None:
            if saved_path and os.path.realpath(saved_path) != os.path.realpath(tmp_path):
                # Save As made a local file; the temporary copy has nothing new to upload.
                self._on_editor_file_saved(saved_path)
                return
            state["active_uploads"] += 1
            if not hasattr(self, "_active_vfs_uploads"):
                self._active_vfs_uploads = set()
            self._active_vfs_uploads.add(tmp_path)
            try:
                while not self._upload_vfs_temp(vfs_path, tmp_path):
                    state["upload_failed"] = True
                    if not self._ask_retry_failed_upload(editor, vfs_path, tmp_path):
                        break
                else:
                    state["upload_failed"] = False
                    self._on_editor_file_saved(vfs_path)
                if state["upload_failed"]:
                    mark_unsaved = getattr(editor, "mark_unsaved", None)
                    if callable(mark_unsaved):
                        mark_unsaved()
            finally:
                state["active_uploads"] = max(0, state["active_uploads"] - 1)
                if state["active_uploads"] == 0:
                    self._active_vfs_uploads.discard(tmp_path)
                    if state["pending_unlink"]:
                        state["pending_unlink"] = False
                        _unlink_if_idle()

        def _on_closed() -> None:
            if state["upload_failed"] and os.path.exists(tmp_path):
                # Keep the only up-to-date copy and tell the user where it is.
                QMessageBox.warning(
                    self if isinstance(self, QWidget) else None,
                    tr("Changes Not Uploaded"),
                    safe_tr(
                        "Your changes to %(remote)s were not uploaded.\n\nA local copy was kept at:\n%(local)s",
                        {"remote": vfs_path, "local": tmp_path},
                    ),
                )
            else:
                _unlink_if_idle()
            self._on_editor_file_saved(vfs_path)

        editor.file_saved.connect(_on_save)
        editor.closed.connect(_on_closed)

    def _ask_retry_failed_upload(self, editor: QWidget, vfs_path: str, tmp_path: str) -> bool:
        """Offer Retry / Save a Local Copy / Keep Editing after a failed upload; True means retry."""
        box = QMessageBox(editor if isinstance(editor, QWidget) else None)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Upload Failed"))
        box.setText(safe_tr("Your changes could not be uploaded to %s.", vfs_path))
        box.setInformativeText(tr("Your edits are still open in the editor. Retry the upload or save a local copy."))
        retry = box.addButton(tr("Retry"), QMessageBox.ButtonRole.AcceptRole)
        save_copy = box.addButton(tr("Save Local Copy…"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr("Keep Editing"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(retry)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save_copy:
            dest, _ = QFileDialog.getSaveFileName(
                box.parentWidget(), tr("Save Local Copy"),
                os.path.join(os.path.expanduser("~"), os.path.basename(tmp_path)),
            )
            if dest:
                try:
                    shutil.copy2(tmp_path, dest)
                except OSError as exc:
                    QMessageBox.critical(box.parentWidget(), tr("Save Failed"), str(exc))
            return False
        return clicked is retry

    def _open_new_vfs_editor(self, vfs_path: str, filename: str) -> EditorWindow:
        """Create a new temporary file for a new VFS entry and open non-modal editor."""
        ext = Path(filename).suffix
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=vfs_temp_dir()) as tmp:
            tmp_path = tmp.name

        editor = EditorDialog(tmp_path, self)
        editor.setWindowTitle(f"{filename} — {tr('Editor')}")
        self._wire_vfs_editor_temp_lifecycle(editor, vfs_path, tmp_path)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._show_editor(editor)
        return editor

    def _open_vfs_editor(self, vfs_path: str) -> EditorWindow | None:
        """Download and open a remote VFS file for non-modal editing."""
        tmp_path = self._download_vfs_temp(vfs_path)
        if not tmp_path:
            return None

        filename = os.path.basename(vfs_path.split("://")[-1])
        if resolve_editor_kind(tmp_path) is EditorKind.IMAGE:
            from .image_editor import ImageEditorDialog
            editor = ImageEditorDialog(tmp_path, self)
            editor.setWindowTitle(f"{filename} — {tr('Image Editor')}")
        elif office_bridge.can_edit(tmp_path):
            from .office_editor import OfficeEditorDialog
            editor = OfficeEditorDialog(tmp_path, self)
            editor.set_display_name(filename)
        else:
            editor = EditorDialog(tmp_path, self)
            editor.setWindowTitle(f"{filename} — {tr('Editor')}")

        self._wire_vfs_editor_temp_lifecycle(editor, vfs_path, tmp_path)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._show_editor(editor)
        return editor

    def _extract_archive_vfs_temp(self, vfs_path: str) -> str | None:
        """Extract one archive member into a private temp folder; ``None`` after telling the user why."""
        from .drag_helper import DragPayloadHelper
        session_dir = make_archive_temp_dir()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            extracted = DragPayloadHelper.extract_vfs_file(vfs_path, session_dir)
        finally:
            QApplication.restoreOverrideCursor()
        if extracted and os.path.isfile(extracted):
            return extracted
        shutil.rmtree(session_dir, ignore_errors=True)
        self._show_panel_message(
            safe_tr("Could not extract %s from the archive.", os.path.basename(vfs_path.rstrip("/"))), 4000
        )
        return None

    def _open_archive_vfs_editor(self, vfs_path: str) -> EditorWindow | None:
        """F4 on an archive member: open an extracted copy read-only with an explanatory banner."""
        tmp_path = self._extract_archive_vfs_temp(vfs_path)
        if not tmp_path:
            return None
        if resolve_editor_kind(tmp_path) is not EditorKind.TEXT:
            # Images and binaries cannot be shown read-only in an editor: preview instead.
            self._show_panel_message(
                tr("Files inside an archive are read-only. Extract the file to edit it."), 5000
            )
            self._show_vfs_temp_in_viewer(tmp_path, vfs_path, force_internal=True)
            return None
        try:
            os.chmod(tmp_path, 0o444)
        except OSError:  # best effort; the editor is read-only regardless
            pass
        editor = EditorDialog(tmp_path, self)
        editor.setWindowTitle(f"{os.path.basename(tmp_path)} — {tr('Editor')}")
        editor.set_archive_read_only()
        editor.closed.connect(lambda: _discard_vfs_temp(tmp_path))
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._show_editor(editor)
        return editor

    def _open_editor(self, filepath: str) -> EditorWindow | None:
        """Open an editor window for the given filepath (local or VFS), tracking the instance."""
        if is_archive_vfs_path(filepath):
            return self._open_archive_vfs_editor(filepath)
        if filepath.startswith("vfs://"):
            return self._open_vfs_editor(filepath)

        # 1. User association for edit mode, or the global external editor from Options
        from atbcmder.core.file_associations import AssociationManager
        assoc_mgr = AssociationManager()
        custom_action = assoc_mgr.get_action_for_mode(filepath, mode="edit")
        if custom_action and not custom_action.is_internal:
            if self._launch_associated_action(custom_action, filepath, mode="edit"):
                return None

        kind = resolve_editor_kind(filepath)
        if kind is EditorKind.IMAGE:
            from .image_editor import ImageEditorDialog
            editor = ImageEditorDialog(filepath, self)
        elif office_bridge.can_edit(filepath):
            from .office_editor import OfficeEditorDialog
            editor = OfficeEditorDialog(filepath, self)
        else:
            if kind in (EditorKind.EXTERNAL_ONLY, EditorKind.OFFICE):
                if self._try_external_app_fallback(filepath, mode="edit"):
                    return None
            editor = EditorDialog(filepath, self)
        editor.file_saved.connect(self._on_editor_file_saved)
        self._show_editor(editor)
        return editor

    def _open_text_fallback(self, filepath: str, mode: str = "view") -> None:
        """Open *filepath* in the built-in text viewer or editor."""
        if mode == "view":
            file_list = self._get_panel_file_list()
            viewer = UniversalViewerDialog(filepath, self, file_list=file_list)
            self._show_viewer(viewer)
            # Switch to text mode after the viewer is shown
            viewer._set_hex_mode(False)
        else:
            editor = EditorDialog(filepath, self)
            editor.file_saved.connect(self._on_editor_file_saved)
            self._show_editor(editor)

    def _open_hex_fallback(self, filepath: str, mode: str = "view") -> None:
        """Open *filepath* in the built-in hex viewer as a last resort."""
        if mode == "view":
            file_list = self._get_panel_file_list()
            viewer = UniversalViewerDialog(filepath, self, file_list=file_list)
            self._show_viewer(viewer)
            # Switch to hex mode after the viewer is shown
            viewer._set_hex_mode(True)
        else:
            # For edit mode, open in the text editor (which can toggle to hex)
            editor = EditorDialog(filepath, self)
            editor.file_saved.connect(self._on_editor_file_saved)
            self._show_editor(editor)

    def _download_vfs_temp(self, vfs_path: str, driver: BaseNetworkVFS | None = None,
                           connect_error: str = "") -> str | None:
        """Download a remote VFS file to a local temporary file asynchronously with a progress & cancel dialog.

        Only an already-connected session is reused here; establishing a new
        connection happens inside the worker so the GUI never blocks on it.
        """
        url_obj = parse_vfs_url(vfs_path)
        parent_widget = self if isinstance(self, QWidget) else None
        if not url_obj:
            QMessageBox.critical(parent_widget, tr("Error"), safe_tr("Invalid VFS path: %s", vfs_path))
            return None

        if driver is None:
            driver = VFSSessionCache.get_session(vfs_path)

        remote_subpath = url_obj.path or "/"
        ext = Path(remote_subpath).suffix
        try:
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=vfs_temp_dir()) as tmp:
                tmp_path = tmp.name

            dlg = FileOpProgressDialog(tr("Downloading Remote File"), parent_widget)
            # Parentless: a cancelled transfer stalled in I/O may outlive this window.
            worker = VFSDownloadWorker(driver, remote_subpath, tmp_path, None, vfs_uri=vfs_path,
                                       connect_error=connect_error)
            _run_vfs_transfer(worker, dlg, parent_widget)

            if worker.cancelled:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                return None

            if not worker.success:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:  # best-effort cleanup; the operation's own result is already reported
                        pass
                QMessageBox.critical(parent_widget, tr("Download Error"), worker.error_msg or tr("Failed to download remote file."))
                return None

            return tmp_path
        except Exception as e:
            QMessageBox.critical(parent_widget, tr("Download Error"), str(e))
            return None

    def _upload_vfs_temp(self, vfs_path: str, local_path: str) -> bool:
        """Upload a local temporary file back to a remote VFS path asynchronously with a progress & cancel dialog."""
        url_obj = parse_vfs_url(vfs_path)
        parent_widget = self if isinstance(self, QWidget) else None
        if not url_obj:
            QMessageBox.critical(parent_widget, tr("Error"), safe_tr("Invalid VFS path: %s", vfs_path))
            return False

        # Reuse a live session only; the worker connects if needed (off the GUI thread).
        driver = VFSSessionCache.get_session(vfs_path)

        remote_subpath = url_obj.path or "/"
        try:
            dlg = FileOpProgressDialog(tr("Uploading Remote File"), parent_widget)
            # Parentless: a cancelled transfer stalled in I/O may outlive this window.
            worker = VFSUploadWorker(driver, local_path, remote_subpath, None, vfs_uri=vfs_path)
            _run_vfs_transfer(worker, dlg, parent_widget)

            if worker.cancelled:
                return False

            if not worker.success:
                QMessageBox.critical(parent_widget, tr("Upload Error"), worker.error_msg or tr("Failed to upload remote file."))
                return False

            return True
        except Exception as e:
            parent_widget = self if isinstance(self, QWidget) else None
            QMessageBox.critical(parent_widget, tr("Upload Error"), str(e))
            return False

    def _connect_vfs_in_background(self, vfs_path: str) -> tuple[BaseNetworkVFS | None, str, bool]:
        """Return ``(driver, error, cancelled)`` for *vfs_path* without blocking the GUI.

        A live cached session is returned immediately.  Otherwise the connect
        runs in :class:`VFSConnectWorker` behind a cancellable progress dialog;
        cancelling abandons the attempt (the worker finishes and self-deletes).
        """
        driver = VFSSessionCache.get_session(vfs_path)
        if driver is not None:
            return driver, "", False

        parent_widget = self if isinstance(self, QWidget) else None
        dlg = FileOpProgressDialog(tr("Connecting to Remote Server"), parent_widget)
        # Parentless: a cancelled connect may outlive this window; it is kept
        # alive and deleted by delete_thread_when_finished().
        worker = VFSConnectWorker(vfs_path)
        loop = QEventLoop(parent_widget)
        done = {"finished": False}

        def _on_finished(*_args: object) -> None:
            done["finished"] = True
            loop.quit()

        worker.finished_signal.connect(_on_finished)
        dlg.cancel_requested.connect(worker.cancel)
        dlg.cancel_requested.connect(loop.quit)

        dlg.show()
        try:
            worker.start()
            if not done["finished"] and not worker.isFinished():
                loop.exec()
        finally:
            dlg.close()
            _safe_delete_later(dlg)
            if worker.cancelled:
                # The connect cannot be aborted: let it finish, then delete it.
                delete_thread_when_finished(worker)
            else:
                worker.wait()
                _safe_delete_later(worker)

        if worker.cancelled:
            return None, "", True
        return worker.driver, worker.error_msg, False

    def _open_vfs_file(self, vfs_path: str, force_internal: bool = False, *, looking: bool = False) -> None:
        """Open a network or archive VFS file for viewing.

        *looking* is True for F3, which shows the headers of a program instead of
        passing the program to the system.

        For mount-based drivers (e.g. SambaMounter via ``mount_smbfs``) the
        remote file is already accessible as a regular local path — we use
        that directly so the media player can stream / seek without waiting
        for the whole file to download first. Archive members are extracted
        to a private temp folder.
        """
        if is_archive_vfs_path(vfs_path):
            tmp_path = self._extract_archive_vfs_temp(vfs_path)
            if tmp_path:
                self._show_vfs_temp_in_viewer(tmp_path, vfs_path, force_internal, looking=looking)
            return

        # --- Connect off the GUI thread (reuses a live session instantly) -----
        driver, error, cancelled = self._connect_vfs_in_background(vfs_path)
        if cancelled:
            return
        if driver is None:
            # Every network scheme has a native driver; retrying through the
            # fsspec fallback would only block on a second connect timeout.
            QMessageBox.critical(self if isinstance(self, QWidget) else None, tr("Download Error"),
                                 error or tr("Could not connect to network share."))
            return

        # --- Fast path: driver exposes a real local mount path ---------------
        url_obj = parse_vfs_url(vfs_path)
        if url_obj:
            mounted_path = driver.local_path(url_obj.path)
            if mounted_path and os.path.isfile(mounted_path):
                # Open the mounted file directly — no temp copy needed.
                from atbcmder.core.file_type_detector import is_viewer_supported
                if not force_internal and not is_viewer_supported(mounted_path, programs=looking):
                    from PySide6.QtCore import QUrl
                    from PySide6.QtGui import QDesktopServices
                    QDesktopServices.openUrl(QUrl.fromLocalFile(mounted_path))
                    return

                viewer = UniversalViewerDialog(mounted_path, self)
                self._show_viewer(viewer)
                return

        # --- Slow path: download to temp file first --------------------------
        if not self._confirm_large_download(vfs_path):
            return
        tmp_path = self._download_vfs_temp(vfs_path, driver)
        if tmp_path:
            self._show_vfs_temp_in_viewer(tmp_path, vfs_path, force_internal, looking=looking)

    def _confirm_large_download(self, vfs_path: str) -> bool:
        """Ask before a file of unusual size is downloaded only to be looked at."""
        from atbcmder.core.remote_preview import confirm_limit
        from .universal_viewer.structured_panel import format_size
        model = self.active_panel.current_model() if self.active_panel else None
        entry = model.get_active_entry() if model is not None else None
        size = int(getattr(entry, "size", 0) or 0) if getattr(entry, "path", "") == vfs_path else 0
        if size <= confirm_limit():
            return True
        name = os.path.basename(vfs_path.rstrip("/"))
        answer = QMessageBox.question(
            self if isinstance(self, QWidget) else None, tr("Large File"),
            safe_tr("%s is on a server and %s large.", name, format_size(size)) + "\n" + tr("Download it now?"))
        return answer == QMessageBox.StandardButton.Yes

    def _show_vfs_temp_in_viewer(
        self, tmp_path: str, vfs_path: str, force_internal: bool = False, *, looking: bool = False,
    ) -> None:
        """View a downloaded/extracted VFS temp copy and delete it when the viewer goes away."""
        from atbcmder.core.file_type_detector import is_viewer_supported
        if not force_internal and not is_viewer_supported(tmp_path, programs=looking):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            if QDesktopServices.openUrl(QUrl.fromLocalFile(tmp_path)):
                # The external app may still read it: delete on exit instead.
                self._track_external_vfs_temp(tmp_path)
            else:
                _discard_vfs_temp(tmp_path)
                self._show_panel_message(safe_tr("Could not open file with default application: %s", vfs_path), 4000)
            return

        dlg = UniversalViewerDialog(tmp_path, self)
        dlg.set_source_uri(vfs_path)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.destroyed.connect(lambda: _discard_vfs_temp(tmp_path))
        self._show_viewer(dlg)

    def _track_external_vfs_temp(self, tmp_path: str) -> None:
        """Remember a temp copy handed to an external app so it is deleted on exit."""
        if not hasattr(self, "_external_vfs_temps"):
            self._external_vfs_temps = set()
        self._external_vfs_temps.add(tmp_path)

    def _cleanup_temp_paths(self, attr_name: str) -> None:
        """Delete tracked scratch files unless an upload is actively using them."""
        paths = getattr(self, attr_name, None)
        if not paths:
            return
        active_uploads = getattr(self, "_active_vfs_uploads", set())
        for tmp_path in list(paths):
            if tmp_path in active_uploads:
                continue
            _discard_vfs_temp(tmp_path)
            paths.discard(tmp_path)

    def _open_audio_paths(self, audio_paths: list[str]) -> None:
        """Open or prepend-and-play local audio file paths in the shared AudioPlayerDialog."""
        if not audio_paths:
            return
        if self._active_audio_player is not None and shiboken_is_valid(self._active_audio_player):
            self._active_audio_player.prepend_and_play(audio_paths)
        else:
            self._active_audio_player = AudioPlayerDialog(audio_paths, 0, self)
            self._active_audio_player.background_requested.connect(self._on_audio_background_requested)
            self._active_audio_player.track_changed.connect(self._on_audio_track_changed)
            self._active_audio_player.metadata_updated.connect(self._on_audio_metadata_updated)
            self._active_audio_player.finished.connect(self._on_audio_player_finished)
            self._active_audio_player.finished.connect(lambda *_a: self._cleanup_temp_paths("_audio_vfs_temps"))
            self._active_audio_player.show()

    def _resolve_vfs_audio_path(self, vfs_path: str) -> str | None:
        """Resolve a network or archive vfs:// audio path to a playable local path."""
        if not vfs_path.startswith("vfs://"):
            return vfs_path
        if "://" in vfs_path[6:]:
            driver, error, cancelled = self._connect_vfs_in_background(vfs_path)
            if cancelled:
                return None
            if driver is None:
                QMessageBox.critical(
                    self if isinstance(self, QWidget) else None,
                    tr("Download Error"),
                    error or tr("Could not connect to network share."),
                )
                return None
            url_obj = parse_vfs_url(vfs_path)
            if url_obj:
                mounted_path = driver.local_path(url_obj.path)
                if mounted_path and os.path.isfile(mounted_path):
                    return mounted_path
            tmp_path = self._download_vfs_temp(vfs_path, driver)
            if tmp_path:
                if not hasattr(self, "_audio_vfs_temps"):
                    self._audio_vfs_temps = set()
                self._audio_vfs_temps.add(tmp_path)
            return tmp_path
        from .drag_helper import DragPayloadHelper
        extracted = DragPayloadHelper.extract_vfs_file(vfs_path, str(vfs_temp_dir()))
        if extracted and os.path.exists(extracted):
            if not hasattr(self, "_audio_vfs_temps"):
                self._audio_vfs_temps = set()
            self._audio_vfs_temps.add(extracted)
            return extracted
        return None


    def _open_file(self, filepath: str) -> None:
        """Open a file — uses internal viewer for supported formats, falls back to system default."""
        if filepath.startswith("vfs://"):
            self._open_vfs_file(filepath)
            return

        # Check user-configured custom file associations
        from atbcmder.core.file_associations import AssociationManager
        assoc_mgr = AssociationManager()
        for assoc in assoc_mgr.match(filepath):
            if assoc.pattern != "*" and assoc.default_action:
                default_action = assoc.default_action
                if default_action.is_internal:
                    get_registry().execute(default_action.command)
                else:
                    self._launch_associated_action(default_action, filepath)
                return

        from atbcmder.core.file_type_detector import is_viewer_supported

        if not is_viewer_supported(filepath):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            work_dir = os.path.dirname(filepath)
            write_log(
                f"Launch external: Filename={filepath} / Param= / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            success = QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(filepath)))
            result = "Success!" if success else "Failed!"
            write_log(
                f"Result external: Result={result} / Filename={filepath} / Param= / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            if not success:
                self._show_panel_message(safe_tr("Could not open file with default application: %s", filepath), 4000)
            return

        if filepath.lower().endswith(AUDIO_EXTS):
            self._open_audio_paths([filepath])
            return

        from atbcmder.ui.universal_viewer import UniversalViewerDialog
        file_list = self._get_panel_file_list()
        self._show_viewer(UniversalViewerDialog(filepath, self, file_list=file_list))

    def cmd_ShowTabsList(self) -> None:
        """Pop up a menu listing all tabs of the active panel for quick navigation."""
        panel = self.active_panel
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        idx = panel.tab_widget.currentIndex()
        for i, tab in enumerate(panel.tabs):
            text = panel.tab_widget.tabText(i)
            path = tab.model.current_path if tab.model else ""
            display = f"{i+1}. {text} — {path}" if text != path else f"{i+1}. {path}"
            act = menu.addAction(display)
            act.setData(i)
            if i == idx:
                act.setCheckable(True)
                act.setChecked(True)
        try:
            result = menu.exec(self.mapToGlobal(QPoint(0, 0)))
            if result is not None:
                panel.tab_widget.setCurrentIndex(result.data())
        finally:
            _safe_delete_later(menu)


    def cmd_View(self) -> None:
        """F3: view the current file, honouring associations and the external viewer."""
        self._view_current(force_internal=False)

    def cmd_InternalViewer(self) -> None:
        """Shift+F3: always use the built-in viewer, skipping associations and external tools."""
        self._view_current(force_internal=True)

    def _view_current(self, force_internal: bool) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return

        selected_entries = model.selected_entries()
        entries = list(selected_entries) if selected_entries else []
        if not entries:
            row = view.currentIndex().row()
            if row >= 0:
                entry_at_row = model.entry_at(row)
                if entry_at_row is not None:
                    entries = [entry_at_row]

        entries = [e for e in entries if e is not None and getattr(e, "name", "") != ".."]
        if not entries:
            return

        raw_audio_paths = [] if force_internal else [
            e.path for e in entries if not e.is_dir and e.path.lower().endswith(AUDIO_EXTS)
        ]

        if raw_audio_paths:
            audio_paths: list[str] = []
            for p in raw_audio_paths:
                resolved = self._resolve_vfs_audio_path(p) if p.startswith("vfs://") else p
                if resolved:
                    audio_paths.append(resolved)
            self._open_audio_paths(audio_paths)
            return

        row = view.currentIndex().row()
        entry = model.entry_at(row) if row >= 0 else None
        if entry is None or getattr(entry, "name", "") == "..":
            entry = entries[0]
        if entry and not entry.is_dir:
            if entry.path.startswith("vfs://"):
                self._open_vfs_file(entry.path, force_internal=force_internal, looking=True)
                return

            if not force_internal:
                # User association for view mode, or the global external viewer from Options
                from atbcmder.core.file_associations import AssociationManager
                assoc_mgr = AssociationManager()
                custom_action = assoc_mgr.get_action_for_mode(entry.path, mode="view")
                if custom_action and not custom_action.is_internal:
                    if self._launch_associated_action(custom_action, entry.path, mode="view"):
                        return

            file_list = self._get_panel_file_list()
            # Check if file type is natively viewable; if not, try external app
            if not force_internal:
                from atbcmder.core.file_type_detector import is_viewer_supported
                if not is_viewer_supported(entry.path, programs=True):
                    if self._try_external_app_fallback(entry.path, mode="view"):
                        return
            self._show_viewer(UniversalViewerDialog(entry.path, self, file_list=file_list))

    def _handle_copy_move(self, move: bool) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return

        opp = self._opposite_panel()
        opp_model = opp.current_model() if opp else None
        dest_dir = opp_model.current_path if (opp_model and not opp_model.current_path.startswith("search://")) else ""

        # Show the full TC-style CopyDialog instead of a simple QInputDialog.
        dlg = CopyDialog(sources, dest_dir, move=move, parent=self)
        dlg.exec()
        result = dlg.result
        if not result.accepted or not result.dest_path:
            return

        dest_path = result.dest_path
        if dest_path.startswith("search://"):
            QMessageBox.warning(
                self,
                tr("Move") if move else tr("Copy"),
                tr("Cannot copy into search results. Choose a real folder as the target."),
            )
            return
        opts = result.options

        # Determine if this is a copy-and-rename or VFS file-target transfer.
        # Never probe VFS synchronously on the GUI thread; VFS workers check
        # remote target types off-thread when dest_may_be_file=True.
        is_vfs_dest = dest_path.startswith("vfs://") or "://" in dest_path
        target_dest = dest_path
        dispatch_kwargs: dict[str, object] = {}

        if is_vfs_dest:
            dest_may_be_file = (
                len(sources) == 1
                and not dest_path.endswith("/")
                and (not dest_dir or dest_path.rstrip("/") != dest_dir.rstrip("/"))
            )
            if dest_may_be_file:
                dispatch_kwargs["dest_may_be_file"] = True
        else:
            if (
                not os.path.isabs(target_dest)
                and dest_dir
                and not (dest_dir.startswith("vfs://") or "://" in dest_dir)
            ):
                target_dest = os.path.join(dest_dir, target_dest)

            if len(sources) == 1 and not (target_dest.endswith("/") or target_dest.endswith(os.sep)):
                dest_is_dir = os.path.isdir(target_dest)
                src_name = os.path.basename(sources[0].rstrip("/\\"))
                dest_name = os.path.basename(target_dest.rstrip("/\\"))
                if dest_name and not dest_is_dir:
                    target_dest = os.path.dirname(target_dest) or dest_dir
                    if dest_name != src_name:
                        dispatch_kwargs["rename_to"] = dest_name

        if result.queue_index is not None:
            # Add to background transfer queue.
            self._enqueue_copy_move(sources, target_dest, move, opts, result.queue_index, **dispatch_kwargs)
        else:
            # Foreground execution (Start button).
            self._execute_copy_move(sources, target_dest, move, opts, **dispatch_kwargs)

    def _start_copy_move_worker(self, worker: QThread, title: str) -> None:
        self._op_dialog = FileOpProgressDialog(title, self)
        self._op_dialog.enable_detailed_metrics(True)
        self._op_worker = worker
        self._op_dialog_title = title

        if hasattr(self._op_worker, "progress_detailed"):
            self._op_worker.progress_detailed.connect(self._op_dialog.update_progress_detailed)
        if hasattr(self._op_worker, "progress_updated"):
            self._op_worker.progress_updated.connect(
                lambda done, total, fname: self._op_dialog.update_progress_detailed(
                    fname, float(done), float(total), 1, 1, 0.0, 0.0
                )
            )

        if hasattr(self._op_worker, "conflict_detected"):
            self._op_worker.conflict_detected.connect(self._on_conflict_detected)
        if hasattr(self._op_worker, "dir_conflict_detected"):
            self._op_worker.dir_conflict_detected.connect(self._on_dir_conflict_detected)

        _connect_worker_completion(self._op_worker, self._on_operation_finished)


        if hasattr(self._op_worker, "cancel"):
            self._op_dialog.cancel_requested.connect(self._op_worker.cancel)
        if hasattr(self._op_worker, "pause"):
            self._op_dialog.pause_requested.connect(self._op_worker.pause)
        if hasattr(self._op_worker, "resume"):
            self._op_dialog.resume_requested.connect(self._op_worker.resume)

        self._op_dialog.background_requested.connect(
            lambda d=self._op_dialog, w=self._op_worker, t=title: self._on_background_requested(d, w, t)
        )

        self._active_workers.add(worker)
        self._worker_dialogs[worker] = self._op_dialog
        for panel in (self.left_panel, self.right_panel):
            if panel:
                for model in panel.all_models():
                    model.set_file_op_in_progress(True)
        self._op_worker.start()
        self._op_dialog.exec()

    def _execute_copy_move(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool,
        opts: CopyOptions | None = None,
        rename_to: str = "",
        dest_may_be_file: bool = False,
    ) -> None:
        op_name = tr("Move") if move else tr("Copy")

        is_vfs = any(s.startswith("vfs://") for s in sources) or dest_dir.startswith("vfs://") or "://" in dest_dir
        if is_vfs:
            worker_kwargs: dict[str, object] = {}
            if rename_to:
                worker_kwargs["rename_to"] = rename_to
            if dest_may_be_file:
                worker_kwargs["dest_may_be_file"] = True
            # Imported here: it loads fsspec and every archive driver, which startup never needs.
            from ..core.stream_copy_worker import StreamCopyWorker
            worker = StreamCopyWorker(sources, dest_dir, is_move=move, options=opts, **worker_kwargs)
        else:
            from ..core.transfer_dispatcher import TransferDispatcher
            disp_kwargs = {"rename_to": rename_to} if rename_to else {}
            worker = TransferDispatcher.create_worker(sources, dest_dir, move=move, options=opts, **disp_kwargs)

        self._start_copy_move_worker(worker, safe_tr("%s Progress", op_name))

    def cmd_Delete(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return

        local_paths = [p for p in sources if not p.startswith("vfs://")]
        vfs_paths = [p for p in sources if p.startswith("vfs://")]

        if local_paths:
            if self._cfg.get("operations", "confirm_delete", default=True):
                msg = QMessageBox(self)
                msg.setWindowTitle(tr("Confirm Delete"))
                present_as_sheet(msg)
                msg.setText(safe_tr("Are you sure you want to delete %d item(s)?", len(local_paths)))
                msg.setIcon(QMessageBox.Icon.Question)
                msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                msg.setDefaultButton(QMessageBox.StandardButton.Yes)
                yes_btn = msg.button(QMessageBox.StandardButton.Yes)
                no_btn = msg.button(QMessageBox.StandardButton.No)
                bb = msg.findChild(QDialogButtonBox)
                if bb and bb.layout() and yes_btn and no_btn:
                    bb.layout().removeWidget(yes_btn)
                    bb.layout().removeWidget(no_btn)
                    bb.layout().addWidget(yes_btn)
                    bb.layout().addWidget(no_btn)
                if no_btn:
                    msg.setEscapeButton(no_btn)
                for btn in msg.buttons():
                    btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                if yes_btn:
                    yes_btn.setFocus()
                if msg.exec() != QMessageBox.StandardButton.Yes:
                    return

            self._op_dialog = FileOpProgressDialog(tr("Delete Progress"), self)
            self._op_worker = DeleteWorker(local_paths, use_trash=self._cfg.get("operations", "use_trash", default=True))

            self._op_worker.progress.connect(self._op_dialog.update_progress)
            self._op_worker.finished.connect(self._on_operation_finished)
            self._op_worker.trash_unavailable.connect(self._on_trash_unavailable)
            self._op_dialog.cancel_requested.connect(self._op_worker.cancel)

            self._active_workers.add(self._op_worker)
            self._worker_dialogs[self._op_worker] = self._op_dialog
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for model in panel.all_models():
                        model.set_file_op_in_progress(True)
            self._op_worker.start()
            self._op_dialog.exec()

        if vfs_paths:
            msg = QMessageBox(self)
            msg.setWindowTitle(tr("Confirm Network Delete"))
            present_as_sheet(msg)
            msg.setText(tr("Are you sure you want to PERMANENTLY delete the selected files from the network share?\n(Network files cannot be sent to the Trash)"))
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            msg.setDefaultButton(QMessageBox.StandardButton.Yes)
            yes_btn = msg.button(QMessageBox.StandardButton.Yes)
            no_btn = msg.button(QMessageBox.StandardButton.No)
            if yes_btn:
                yes_btn.setProperty("role", "destructive")
                yes_btn.setProperty("prominent", True)
            bb = msg.findChild(QDialogButtonBox)
            if bb and bb.layout() and yes_btn and no_btn:
                bb.layout().removeWidget(yes_btn)
                bb.layout().removeWidget(no_btn)
                bb.layout().addWidget(yes_btn)
                bb.layout().addWidget(no_btn)
            if no_btn:
                msg.setEscapeButton(no_btn)
            for btn in msg.buttons():
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            if yes_btn:
                yes_btn.setFocus()
            if msg.exec() == QMessageBox.StandardButton.Yes:
                self._op_dialog = FileOpProgressDialog(tr("Delete Network Files"), self)
                self._op_worker = VFSDeleteWorker(vfs_paths)

                self._op_worker.progress.connect(self._op_dialog.update_progress)
                self._op_worker.finished.connect(self._on_operation_finished)
                self._op_dialog.cancel_requested.connect(self._op_worker.cancel)

                self._active_workers.add(self._op_worker)
                self._worker_dialogs[self._op_worker] = self._op_dialog
                for panel in (self.left_panel, self.right_panel):
                    if panel:
                        for model in panel.all_models():
                            model.set_file_op_in_progress(True)
                self._op_worker.start()
                self._op_dialog.exec()

    def cmd_About(self) -> None:
        dlg = AboutDialog(self)
        dlg.exec()

    def cmd_Wipe(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        res = QMessageBox.question(
            self, tr("Confirm Wipe"),
            safe_tr("Are you sure you want to PERMANENTLY WIPE (secure delete) %d item(s)? Data cannot be recovered.", len(sources)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if res != QMessageBox.StandardButton.Yes:
            return

        self._op_dialog = FileOpProgressDialog(tr("Wipe Progress"), self)
        self._op_worker = WipeWorker(sources, passes=3)

        self._op_worker.progress.connect(self._op_dialog.update_progress)
        self._op_worker.finished.connect(self._on_operation_finished)
        self._op_dialog.cancel_requested.connect(self._op_worker.cancel)

        self._active_workers.add(self._op_worker)
        self._worker_dialogs[self._op_worker] = self._op_dialog
        for panel in (self.left_panel, self.right_panel):
            if panel:
                for model in panel.all_models():
                    model.set_file_op_in_progress(True)
        self._op_worker.start()
        self._op_dialog.exec()

    def cmd_CopyNoAsk(self) -> None:
        self._transfer_to_opposite_without_dialog(move=False)

    def cmd_MoveNoConfirm(self) -> None:
        """Move the selection to the opposite panel without the dialog, overwriting existing files."""
        self._transfer_to_opposite_without_dialog(move=True)

    def _transfer_to_opposite_without_dialog(self, move: bool) -> None:
        sources = self._get_selected_or_current_paths()
        dest = self._opposite_panel().current_model().current_path
        title = tr("Move") if move else tr("Copy")
        if dest.startswith("search://"):
            # A search tab is a virtual listing, not a directory (issue #230).
            QMessageBox.warning(self, title, tr("Cannot copy into search results. Choose a real folder as the target."))
            return
        if sources and dest:
            is_vfs = any(s.startswith("vfs://") for s in sources) or dest.startswith("vfs://") or "://" in dest
            if move and not is_vfs and all(
                os.path.normpath(os.path.dirname(s)) == os.path.normpath(dest) for s in sources
            ):
                QMessageBox.warning(self, title, tr("The source and target folders are the same."))
                return
            if is_vfs:
                from ..core.stream_copy_worker import StreamCopyWorker
                worker = StreamCopyWorker(sources, dest, is_move=move)
            else:
                from ..core.transfer_dispatcher import TransferDispatcher
                from ..core.copy_options import CopyOptions, ConflictMode
                opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE)
                worker = TransferDispatcher.create_worker(sources, dest, move=move, options=opts)
            self._start_copy_move_worker(worker, tr("Move") if move else tr("Copy Progress"))

    def cmd_CopySamePanel(self) -> None:
        sources = self._get_selected_or_current_paths()
        model = self.active_panel.current_model() if self.active_panel else None
        dest = model.current_path if model else ""
        if dest.startswith("search://"):
            QMessageBox.warning(
                self,
                tr("Copy"),
                tr("Cannot copy into search results. Choose a real folder as the target."),
            )
            return
        if sources and dest:
            is_vfs = any(s.startswith("vfs://") for s in sources) or dest.startswith("vfs://") or "://" in dest
            if is_vfs:
                from ..core.stream_copy_worker import StreamCopyWorker
                worker = StreamCopyWorker(sources, dest, is_move=False)
            else:
                from ..core.transfer_dispatcher import TransferDispatcher
                from ..core.copy_options import CopyOptions, ConflictMode
                opts = CopyOptions(conflict_file=ConflictMode.OVERWRITE)
                worker = TransferDispatcher.create_worker(sources, dest, move=False, options=opts)
            self._start_copy_move_worker(worker, tr("Copy Progress"))

    def cmd_SetFileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_CompareContents(self) -> None:
        """Open side-by-side diff viewer for two files."""
        active = self.active_panel
        opp = self._opposite_panel()
        if not active or not opp:
            return

        left_p = getattr(self, "left_panel", None)

        active_selected = self._get_panel_selected_files(active)
        opp_selected = self._get_panel_selected_files(opp)

        left_path: str | None = None
        right_path: str | None = None

        # Case 1: Active panel has 2+ selected files, opposite panel has no selections
        # Compare first two selected files in active panel
        if len(active_selected) >= 2 and len(opp_selected) == 0:
            left_path = active_selected[0]
            right_path = active_selected[1]
        else:
            # Settle the active panel file
            active_file: str | None = active_selected[0] if active_selected else self._get_panel_cursor_file(active)
            if not active_file:
                notify_in_window(self, tr("Please select two files to compare (one in each panel, or two in the active panel)."))
                return

            # Settle the opposite panel file
            opp_file: str | None = None
            if opp_selected:
                opp_file = opp_selected[0]
            else:
                # If no file is explicitly selected on opposite side, try matching by same name first
                fname = os.path.basename(active_file)
                opp_model = opp.current_model()
                if opp_model and hasattr(opp_model, "current_path"):
                    candidate = os.path.join(opp_model.current_path, fname)
                    if os.path.isfile(candidate) and not candidate.startswith("vfs://"):
                        opp_file = candidate

                # If still not found, fall back to opposite panel's cursor file
                if not opp_file:
                    opp_file = self._get_panel_cursor_file(opp)

            if not opp_file:
                notify_in_window(self, tr("Please select two files to compare (one in each panel, or two in the active panel)."))
                return

            # Assign Left to Left panel, Right to Right panel
            if active == left_p:
                left_path = active_file
                right_path = opp_file
            else:
                left_path = opp_file
                right_path = active_file

        if left_path.startswith("vfs://") or right_path.startswith("vfs://"):
            notify_in_window(self, tr("Compare by contents currently only supports local files."))
            return

        if not os.path.isfile(left_path):
            QMessageBox.warning(
                self, tr("Compare Contents"),
                safe_tr("File not found: %s", left_path))
            return

        if not os.path.isfile(right_path):
            QMessageBox.warning(
                self, tr("Compare Contents"),
                safe_tr("File not found: %s", right_path))
            return

        dlg = DiffViewerDialog(left_path, right_path, self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_ShowCmdLineHistory(self) -> None:
        items = self._cmd_history.get_all()
        if not items:
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for cmd in reversed(items[-20:]):
            act = menu.addAction(cmd)
            act.triggered.connect(lambda checked=False, c=cmd: (self.cmd_edit.setText(c), self.cmd_edit.setFocus()))
        global_pos = self.cmd_edit.mapToGlobal(QPoint(0, -menu.sizeHint().height()))
        try:
            menu.exec(global_pos)
        finally:
            _safe_delete_later(menu)

    def cmd_DirHotListWithConfig(self) -> None:
        """Show hotlist popup with a 'Configure...' entry at bottom."""
        from PySide6.QtWidgets import QMenu
        panel = self.active_panel
        if not panel:
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        bookmarks = self._cfg.get("bookmarks", default=[])
        if bookmarks:
            for path in bookmarks:
                act = menu.addAction(path)
                act.triggered.connect(lambda checked=False, p=path: panel.current_model().navigate_to(p))
            menu.addSeparator()
        act_cfg = menu.addAction(tr("Configure Directory Hotlist..."))
        act_cfg.triggered.connect(self.cmd_WorkWithDirectoryHotlist)
        try:
            menu.exec(panel.btn_hotlist.mapToGlobal(panel.btn_hotlist.rect().bottomLeft()))
        finally:
            _safe_delete_later(menu)

    def cmd_AddNewSearch(self) -> None:
        """Open a new independent search dialog instance."""
        path = self.active_panel.current_model().current_path if self.active_panel.current_model() else os.getcwd()
        if path.startswith("search://"):
            from ..core.config import _default_panel_path
            path = _default_panel_path()
        dlg = self._new_search_dialog(path)
        dlg.show()

    def _new_search_dialog(self, path: str):
        """Create a search dialog wired to the panels and tracked for shutdown."""
        dlg = SearchDialog(path, self)
        dlg.go_to_file_requested.connect(self._navigate_to_file)
        dlg.view_file_requested.connect(self._on_search_view_file)
        dlg.edit_file_requested.connect(self._on_search_edit_file)
        dlg.feed_to_listbox_requested.connect(self._on_search_feed_to_listbox)
        dlg.destroyed.connect(lambda: self._search_dialogs.remove(dlg) if dlg in self._search_dialogs else None)
        self._search_dialogs.append(dlg)
        return dlg

    def _close_search_dialogs(self) -> None:
        """Close every search dialog so its worker is cancelled before quitting."""
        for dlg in list(self._search_dialogs):
            try:
                dlg.close()
            except RuntimeError:
                pass  # already deleted
        self._search_dialogs.clear()
    def cmd_OperationsViewer(self) -> None:
        """Show the background operations viewer (modeless, one reusable instance)."""
        dlg = getattr(self, "_queue_viewer_dlg", None)
        if dlg is None or not shiboken_is_valid(dlg):
            dlg = QueueViewerDialog(self)
            self._queue_viewer_dlg = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def cmd_ViewLogFile(self) -> None:
        """View the application log file in the internal viewer."""
        log_path = self._log_file_path()
        if log_path.exists():
            dlg = UniversalViewerDialog(str(log_path), self)
            self._show_viewer(dlg)
        else:
            notify_in_window(self, tr("Log file does not exist yet."))
    def cmd_OpenBar(self) -> None:
        """Open a .bar toolbar file as a popup menu."""
        filename, _ = QFileDialog.getOpenFileName(self, tr("Open Toolbar File"), "", tr("Bar Files (*.bar);;All Files (*)"))
        if not filename:
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        try:
            for line in Path(filename).read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith(";"):
                    continue
                parts = line.split(",")
                if len(parts) >= 2:
                    cmd_str = parts[1].strip()
                    act = menu.addAction(parts[0].strip())
                    work_dir = self.active_panel.current_model().current_path
                    act.triggered.connect(
                        lambda checked=False, c=cmd_str, cwd=work_dir: self._launch_external(
                            # C1-1 fix: split into argv list — no shell=True
                            __import__('shlex').split(c) if c else [c],
                            cwd,
                        )
                    )
            menu.exec(self.mapToGlobal(QPoint(100, 100)))
        finally:
            _safe_delete_later(menu)

    def _update_network_menu_state(self) -> None:
        """Update network menu actions based on active path and active sessions."""
        try:
            from atbcmder.vfs.session_cache import VFSSessionCache
            cur_panel = self.active_panel
            cur_path = cur_panel.current_model().current_path if cur_panel and cur_panel.current_model() else ""
            is_network = cur_path.startswith("vfs://") or "://" in cur_path
            has_sessions = bool(list(VFSSessionCache.iter_session_items()))
            if hasattr(self, "act_net_disconnect"):
                self.act_net_disconnect.setEnabled(is_network or has_sessions)
        except Exception as exc:  # Menu enablement is cosmetic; the command re-checks state.
            logger.debug("Failed to update network menu state: %s", exc)

    def cmd_NetworkDisconnect(self) -> None:
        """Disconnect from a network resource."""
        from atbcmder.vfs.session_cache import VFSSessionCache

        cur_panel = self.active_panel
        cur_path = cur_panel.current_model().current_path if cur_panel and cur_panel.current_model() else ""

        if cur_path.startswith("vfs://") or "://" in cur_path:
            VFSSessionCache.disconnect(cur_path)
            home_dir = real_home()
            if cur_panel and cur_panel.current_model():
                cur_panel.current_model().navigate_to(home_dir)
            self._show_panel_message(safe_tr("Disconnected from %s", cur_path), 4000)
            return

        active_sessions = list(VFSSessionCache.iter_session_items())
        if not active_sessions:
            notify_in_window(self, tr("No active network connections found."))
            return

        from PySide6.QtWidgets import QInputDialog
        items = [key for key, _ in active_sessions]
        item, ok = QInputDialog.getItem(
            self,
            tr("Network Disconnect"),
            tr("Select network connection to disconnect:"),
            items,
            0,
            False,
        )
        if ok and item:
            self._close_network_session(item)

    def cmd_ExportConfiguration(self) -> None:
        """Export the full configuration to a ZIP backup file with optional Keychain credentials."""
        dlg = ExportConfigDialog(self)
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return

            filename = dlg.target_path
            include_creds = dlg.include_credentials
            pwd = dlg.credential_password
        finally:
            _safe_delete_later(dlg)

        try:
            self._cfg.export_all_to_zip(
                filename,
                include_credentials=include_creds,
                credential_password=pwd,
                # The dialog only accepts a password-less credential export
                # after the user confirmed the unencrypted-backup warning.
                allow_plaintext_credentials=include_creds and not pwd,
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Export Configuration"),
                safe_tr("Failed to export configuration: %s", str(exc)),
            )
            return

        if include_creds:
            msg = safe_tr("Configuration and credentials successfully exported to %s", filename)
        else:
            msg = safe_tr("Configuration exported to %s", filename)
        self._show_panel_message(msg, 5000)

    # ------------------------------------------------------------------
    # Advanced Tool Dialog Triggers
    # ------------------------------------------------------------------

    def cmd_Search(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        path = model.current_path
        if path.startswith("search://"):
            from ..core.config import _default_panel_path
            path = _default_panel_path()
        dlg = self._new_search_dialog(path)
        dlg.exec()

    def _on_search_view_file(self, filepath: str) -> None:
        if not filepath or not os.path.exists(filepath):
            return
        if filepath.lower().endswith(AUDIO_EXTS):
            self._open_audio_paths([filepath])
            return
        self._show_viewer(UniversalViewerDialog(filepath, self))

    def cmd_MultiRename(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            notify_in_window(self, tr("Please select files to rename first."))
            return
        dlg = MultiRenameDialog(sources, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.active_panel.current_model().refresh()

    def cmd_Properties(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if entry and entry.name != "..":
            dlg = PropertiesDialog(entry.path, self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                model.refresh()

    def cmd_ChecksumCalc(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dlg = ChecksumDialog(sources, verify_mode=False, parent=self)
        dlg.exec()

    def cmd_ChecksumVerify(self) -> None:
        dlg = ChecksumDialog([], verify_mode=True, parent=self)
        dlg.exec()
        self.active_panel.current_model().refresh()

    def cmd_Split(self) -> None:
        sources = self._get_selected_or_current_paths()
        initial_file = sources[0] if sources else ""
        dlg = SplitLinkDialog(initial_file, self)
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.active_panel.current_model().refresh()
        finally:
            _safe_delete_later(dlg)

    def cmd_Combine(self) -> None:
        dlg = SplitLinkDialog("", self)
        dlg.radio_combine.setChecked(True)
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.active_panel.current_model().refresh()
        finally:
            _safe_delete_later(dlg)

    def cmd_SyncDirs(self) -> None:
        left_dir = self.left_panel.current_model().current_path
        right_dir = self.right_panel.current_model().current_path
        selected_names: list[str] = []
        if self.active_panel:
            model = self.active_panel.current_model()
            if model:
                selected_entries = model.selected_entries()
                selected_names = [e.name for e in selected_entries if getattr(e, "name", "") not in ("", "..")]
        dlg = SyncDirsDialog(left_dir, right_dir, selected_items=selected_names, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.left_panel.current_model().refresh()
            self.right_panel.current_model().refresh()

    def _run_archive_dialog(
        self,
        sources: list[str],
        dest_dir: str,
        extract_mode: bool,
        panels_to_refresh: list,
    ) -> None:
        """Show an ArchiveDialog and wire it to the background indicator mechanism.

        The dialog is shown modally.  During the execution phase the user can click
        «Background» to collapse it into the right panel's drive-bar mini indicator
        (exactly the same as Copy/Move).  When the worker finishes in the background
        the relevant panels are refreshed automatically.
        """
        op_label = tr("Extract") if extract_mode else tr("Pack")
        dlg = ArchiveDialog(sources, dest_dir, extract_mode=extract_mode, parent=self)

        # Wire background_requested so the machinery in _on_background_requested can
        # grab the dialog AND the worker (via dlg.worker) once Start has been clicked.
        # We use a lambda that defers reading dlg.worker until the signal fires (i.e.
        # after _on_start has created the worker).
        def _maybe_background() -> None:
            worker = dlg.worker
            if worker is None:
                return
            dlg._is_backgrounded = True
            # Disconnect dialog controls from the worker (same pattern as copy/move).
            for sig in (dlg.cancel_requested, dlg.pause_requested, dlg.resume_requested):
                safe_disconnect(sig)
            # Hide the dialog.
            dlg.accept()
            # Register mini progress indicator in the drive bar.
            self._add_archive_bg_indicator(worker, dlg, op_label, panels_to_refresh)

        dlg.background_requested.connect(_maybe_background)

        # Wire cancel/pause/resume signals for completeness (archive workers only support cancel).
        def _wire_controls() -> None:
            if dlg.worker is None:
                return
            try:
                dlg.cancel_requested.connect(dlg.worker.cancel)
            except (TypeError, RuntimeError):
                pass

        # Re-wire controls every time _on_start creates a new worker (retry scenario).
        # We piggyback on the start_btn click signal.
        dlg.start_btn.clicked.connect(_wire_controls)

        # Show as a standard blocking exec — worker runs in QThread inside.
        try:
            result = dlg.exec()
            is_bg = getattr(dlg, "_is_backgrounded", False) is True
            # If dialog accepted in foreground (not merely hidden into background), refresh panels.
            if result == QDialog.DialogCode.Accepted and not is_bg:
                for panel in panels_to_refresh:
                    if panel and panel.current_model():
                        panel.current_model().refresh()
        finally:
            if getattr(dlg, "_is_backgrounded", False) is not True:
                _safe_delete_later(dlg)


    # ------------------------------------------------------------------
    # Shell Executor
    # ------------------------------------------------------------------

    def show_semantic_filter(self, initial_text: str = "") -> None:
        if self.cmd_line_widget.isHidden():
            self.cmd_VisSemanticCommand(True)
        if not self._cfg.get("semantic_filter", "enabled", default=True):
            self._show_semantic_status(
                tr("Semantic Filter is disabled in Preferences"), 4000
            )
            return
        if not configured_ai_providers():
            self._show_ai_provider_setup_prompt()
            return
        self._semantic_input_active = True
        self.cmd_edit.setPlaceholderText(tr("Describe files to find..."))
        self.cmd_edit.setText(initial_text)
        self.cmd_edit.setFocus()
        self.cmd_edit.setCursorPosition(len(initial_text))
        self._show_semantic_status(tr("Semantic Filter"), 2000)

    def _run_semantic_filter(self, text: str) -> None:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if not panel or not model:
            return
        if model.current_path.startswith("vfs://"):
            self._show_semantic_status(
                tr("Semantic Filter only supports local macOS folders"), 5000
            )
            return

        self._pending_recursive_semantic = None
        current = self._semantic_worker
        if current and current.isRunning():
            current.requestInterruption()
        self._semantic_worker = None
        self._semantic_worker_panel = None
        self._semantic_worker_model = None

        intent = RuleBasedSemanticParser().parse(text)
        if intent.recursive_scope and not intent.global_scope:
            if model.is_semantic_results:
                model.exit_semantic_results()
            if not model.flat_view or model.is_loading:
                self._pending_recursive_semantic = (
                    text, panel, model, model.current_path
                )
                if not model.flat_view:
                    model.set_flat_view(True)
                self._show_semantic_status(tr("Building Flat View..."))
                QTimer.singleShot(0, self._run_pending_recursive_semantic)
                return

        worker = SemanticSearchWorker(text, model.current_path, self._cfg, self)
        scope = model.current_path
        self._semantic_worker = worker
        self._semantic_worker_panel = panel
        self._semantic_worker_model = model
        self._semantic_workers.add(worker)
        worker.search_completed.connect(
            lambda result, active=worker, target=panel, target_model=model, search_scope=scope:
            self._on_semantic_search_completed(
                active, target, target_model, search_scope, result
            )
        )
        worker.search_failed.connect(
            lambda message, active=worker: self._on_semantic_search_failed(active, message)
        )
        worker.finished.connect(lambda active=worker: self._on_semantic_worker_finished(active))
        self._show_semantic_status(tr("Searching with Spotlight..."))
        if self._semantic_worker_panel:
            self._semantic_worker_panel._loading_timer.start()
        worker.start()

    def _on_toolbar_context_menu(self, pos: QPoint) -> None:
        """Show context menu for main toolbar to quickly toggle components."""
        menu = QMenu(self.main_toolbar)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        act_status = menu.addAction(tr("Show System Status in Toolbar"))
        act_status.setCheckable(True)
        act_status.setChecked(getattr(self, "_status_widget_visible", True))
        act_status.triggered.connect(self.cmd_VisSystemStatus)

        menu.addSeparator()

        act_config = menu.addAction(tr("Configure Toolbar..."))
        act_config.triggered.connect(lambda: self.cmd_Options("Toolbar"))

        act_toggle_bar = menu.addAction(tr("Show/Hide &Toolbar"))
        act_toggle_bar.setCheckable(True)
        act_toggle_bar.setChecked(self.main_toolbar.isVisible())
        act_toggle_bar.triggered.connect(self.cmd_VisButtonbar)

        try:
            menu.exec(self.main_toolbar.mapToGlobal(pos))
        finally:
            _safe_delete_later(menu)

    def _on_stub_command_executed(self, cmd_name: str) -> None:
        from shiboken6 import isValid

        if not isValid(self):
            return
        sb = self.statusBar() if hasattr(self, "statusBar") and callable(self.statusBar) else None
        if sb is not None:
            from atbcmder.core.cmd_registry import command_display_name

            sb.showMessage(safe_tr("%s is not yet implemented.", command_display_name(cmd_name)), 4000)

    def _should_quit_after_close(self) -> bool:
        """Preserve non-exiting/test window closes on the shared QApplication."""
        is_test_env = "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        return not getattr(self, "_skip_app_quit", False) and not is_test_env

    def closeEvent(self, event: QCloseEvent) -> None:
        reclaimer = get_memory_reclaim_coordinator(QApplication.instance())
        with reclaimer.suspend():
            self._close_event(event)

    def _close_event(self, event: QCloseEvent) -> None:
        if hasattr(self, "_tutorial_engine") and self._tutorial_engine and self._tutorial_engine.is_running:
            self._tutorial_engine.stop()

        # Check for active file operations before closing
        has_active_operations = self._has_active_operations()
        if has_active_operations:
            count = (
                len(self._background_ops)
                + (1 if (self._op_worker and self._op_worker.isRunning()) else 0)
                + get_queue_manager().total_pending()
            )
            msg = QMessageBox(self)
            msg.setWindowTitle(tr("Confirm Exit"))
            msg.setIcon(QMessageBox.Icon.Question)
            msg.setText(
                safe_tr("There are %d file operation(s) still in progress.\n\n"
                   "Are you sure you want to interrupt and exit?", count)
            )
            msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            msg.setDefaultButton(QMessageBox.StandardButton.No)
            for btn in msg.buttons():
                btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            if msg.exec() != QMessageBox.StandardButton.Yes:
                event.ignore()
                return

        # Prompt open editors before committing exit so unsaved edits can cancel close.
        for editor in list(getattr(self, "_open_editors", ())):
            if not shiboken_is_valid(editor):
                continue
            try:
                if not editor.close():
                    event.ignore()
                    return
            except RuntimeError:
                pass

        # A viewer with unsaved database edits can cancel too; closing runs each panel's cleanup().
        for viewer in list(getattr(self, "_open_viewers", ())):
            if shiboken_is_valid(viewer):
                try:
                    if viewer.close() is False:
                        event.ignore()
                        return
                except RuntimeError:
                    pass

        # Exit is committed after confirmation, before cancellation pumps events.
        # aboutToQuit remains the fallback; non-exiting closes only suspend.
        if self._should_quit_after_close():
            get_memory_reclaim_coordinator(QApplication.instance()).stop()
        if has_active_operations:
            self._cancel_all_operations()
        self._stop_script_runs()
        console = getattr(self, "_fullscreen_console", None)
        if console is not None:
            console.close()  # stops the shell (cm_ToggleFullscreenConsole)

        for calc_attr in ("_active_space_calc", "_active_dir_calc"):
            calc = getattr(self, calc_attr, None)
            if calc is not None:
                if hasattr(calc, "cancel"):
                    calc.cancel()
                _safe_delete_later(calc)
                setattr(self, calc_attr, None)

        self._cleanup_temp_paths("_external_vfs_temps")
        self._cleanup_temp_paths("_audio_vfs_temps")

        try:
            vfs_mod = sys.modules.get("atbcmder.vfs.vfs_manager")
            vfs_mgr = getattr(getattr(vfs_mod, "VFSManager", None), "_instance", None)
            if vfs_mgr is not None:
                vfs_mgr.clear_cache()
        except Exception as e:  # Process is exiting; the cache dies with it.
            logger.debug(f"Failed to clear VFS cache on exit: {e}")

        self._cfg.set("panels", "left_path", self.left_panel.current_model().current_path)
        self._cfg.set("panels", "right_path", self.right_panel.current_model().current_path)

        if (self.isHidden() or self.isMinimized()) and self._last_normal_geometry and not self._last_normal_geometry.isEmpty():
            self._cfg.set("window", "width", self._last_normal_geometry.width())
            self._cfg.set("window", "height", self._last_normal_geometry.height())
            self._cfg.set("window", "maximized", getattr(self, "_was_maximized", False))
        else:
            self._cfg.set("window", "width", self.width())
            self._cfg.set("window", "height", self.height())
            self._cfg.set("window", "maximized", self.isMaximized())

        if hasattr(self, 'splitter'):
            sizes = self.splitter.sizes()
            if sum(sizes) > 0:
                ratio = sizes[0] / sum(sizes)
                self._cfg.set("window", "splitter_ratio", ratio)
                self._cfg.set("window", "panel_ratio", ratio)
        elif hasattr(self, 'middle_toolbar_bar'):
            ratio = self.middle_toolbar_bar.get_ratio()
            self._cfg.set("window", "panel_ratio", ratio)
            self._cfg.set("window", "splitter_ratio", ratio)

        session_timer = getattr(self, "_session_save_timer", None)
        if session_timer is not None and session_timer.isActive():
            session_timer.stop()
        for panel in (self.left_panel, self.right_panel):
            if hasattr(panel, "flush_pending_column_widths"):
                panel.flush_pending_column_widths()

        self._cfg.save()
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
        except Exception as e:
            logger.warning("Failed to save session state on close: %s", e)
        if hasattr(self, "_i18n_unsub") and callable(self._i18n_unsub):
            try:
                self._i18n_unsub()
            except Exception as exc:  # Best-effort teardown; nothing left to clean up.
                logger.debug("Failed to unsubscribe i18n on close: %s", exc)
        app = QApplication.instance()
        if app is not None:
            safe_disconnect(app.focusChanged, self._on_focus_changed)
            safe_disconnect(app.applicationStateChanged, self._on_app_state_changed)
            if getattr(self, "_edit_focus_connected", False):
                safe_disconnect(app.focusChanged, self._update_edit_menu_state)
                self._edit_focus_connected = False

        if hasattr(self, 'hotkey_worker') and self.hotkey_worker:
            self.hotkey_worker.stop()
            self.hotkey_worker = None

        for worker in tuple(self._semantic_workers):
            if worker.isRunning():
                worker.requestInterruption()
                worker.wait(3000)

        self._close_search_dialogs()

        self._window_edge_resize.dispose()

        for panel in (self.left_panel, self.right_panel):
            if hasattr(panel, "is_quick_view_active") and panel.is_quick_view_active():
                panel.set_quick_view_mode(False)
            if hasattr(panel, "shutdown_cursor_detail"):
                panel.shutdown_cursor_detail()
            for tab in panel.tabs:
                if getattr(tab, "model", None):
                    tab.model.shutdown()

        # Stop AtbSysBridge and system tools
        try:
            bridge_mod = sys.modules.get("atbcmder.core.atbsys.bridge")
            bridge = getattr(getattr(bridge_mod, "AtbSysBridge", None), "_instance", None)
            if bridge is not None:
                bridge.stop_all()
        except Exception as e:  # Process is exiting; bridge workers die with it.
            logger.debug("Failed to stop AtbSysBridge on exit: %s", e)

        for attr in ("_system_status_panel", "_disk_analyze_panel", "_clean_panel"):
            panel = getattr(self, attr, None)
            if panel:
                try:
                    panel.close()
                except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                    logger.debug("Failed to close %s on exit: %s", attr, exc)

        if self._cached_tool_panel("_recent_changes_panel") is not None:
            self._recent_changes_panel.close()

        uninstall_panel = getattr(self, "_uninstall_panel", None)
        if uninstall_panel:
            try:
                uninstall_panel.close()
            except Exception as exc:  # best-effort teardown; the process/stream may already be gone
                logger.debug("Failed to close _uninstall_panel on exit: %s", exc)

        write_log(
            f"Program shutdown ({getpass.getuser()}/{platform.node()})",
            categories=[LogCategory.START_SHUTDOWN],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )

        super().closeEvent(event)

        # When closing the main window, we explicitly quit the application
        # since we set quitOnLastWindowClosed(False) for the tray icon to work.
        # We use QTimer.singleShot to ensure the event loop finishes processing the close event safely.
        # Tests can set win._skip_app_quit = True to prevent killing the shared QApplication.
        if event.isAccepted() and self._should_quit_after_close():
            self.hide()
            QTimer.singleShot(0, QApplication.instance().quit)


# ------------------------------------------------------------------------------
# Module-level PEP 562 lazy exports for dialog classes
# ------------------------------------------------------------------------------
_LAZY_MODULE_DIALOGS = {
    "QMediaPlayer": lambda: __import__("PySide6.QtMultimedia", fromlist=["QMediaPlayer"]).QMediaPlayer,
    # pynput-backed hotkey fallback; importing pynput costs ~45 MB RSS.
    "_PlatformGlobalHotKeys": _load_pynput_hotkeys,
    "_HAS_PYNPUT": lambda: _load_pynput_hotkeys() is not None,
}


def __getattr__(name: str):
    if name in _LAZY_MODULE_DIALOGS:
        val = _LAZY_MODULE_DIALOGS[name]()
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

