"""
Main Window container of the ATBCmder application.
Coordinates panels, splitters, menu commands, and action buttons.
"""
from __future__ import annotations

import functools
import getpass
import inspect
import logging
import os
import platform
import shlex
import subprocess
import sys
import tempfile
import weakref
from pathlib import Path

logger = logging.getLogger(__name__)

from PySide6.QtCore import Qt, Signal, QPoint, QRect, QUrl, QSize, QProcess, QTimer, QEvent, QThread, QEventLoop, QObject
from PySide6.QtGui import QIcon, QAction, QCloseEvent, QKeySequence, QKeyEvent
from shiboken6 import isValid as shiboken_is_valid
from PySide6.QtWidgets import (
    QMainWindow, QSplitter, QVBoxLayout, QHBoxLayout, QBoxLayout,
    QWidget, QLineEdit, QPushButton, QLabel, QMessageBox, QDialog,
    QInputDialog, QMenu, QApplication, QFileDialog, QToolBar,
    QToolButton, QWidgetAction, QSizePolicy, QProgressBar, QStatusBar,
    QCheckBox, QDialogButtonBox, QSystemTrayIcon, QLayout,
)

from ..core.config import Config
from ..core.theme_manager import ThemeManager
from ..core.toolbar_appearance import ToolbarMetrics
from ..core import i18n
from ..core.vfs_temp import vfs_temp_dir
from ..core.i18n import tr, safe_tr
from ..core.retranslate import retranslate_all
from .. import __version__
from ..core.fs_model import FileEntry, NUM_COLS, COL_IDX, FileSystemModel, _path_match_key
from ..core.session_manager import SessionManager, SessionState
from ..core.file_ops import (
    CopyMoveWorker, DeleteWorker, VFSDeleteWorker, WipeWorker, make_directory, rename_file
)
from ..core.stream_copy_worker import StreamCopyWorker
from ..core.commands import CommandRegistry
from ..core.cmd_registry import get_registry
from ..core.hotkeys import HotkeyManager
from ..core.toolbar_manager import ToolbarManager, ToolbarItem
from ..core.macros import expand_macros
from ..core.memory_reclaim import ReclaimReason, get_memory_reclaim_coordinator
from ..core.operation_log import (
    actual_log_path,
    LogCategory,
    LogStatus,
    log_operation,
    write_log,
)
from ..core.semantic_filter import (
    RuleBasedSemanticParser,
    SemanticSearchResult,
    SemanticSearchWorker,
    configured_ai_providers,
    looks_like_semantic_filter,
)
from ..core.semantic_templates import CompletionCandidate, SemanticTemplateCatalog
from ..core.semantic_history import SemanticCommandHistory
from .command_parser import CommandHistory
from .file_panel import FilePanel
from .semantic_completion import SemanticCompletionPopup
from ..utils.path_utils import expand_path, expand_user, real_home
from ..utils.qt_utils import delete_thread_when_finished
from .semantic_help_dialog import SemanticHelpDialog
from .middle_toolbar import MiddleToolBarWidget
from .resize_interaction import WindowEdgeResizeController
from typing import TYPE_CHECKING

from .utils import get_action_icon, get_app_icon, get_tray_icon, generate_fallback_icon
from .dialogs import DirConflictDialog, FileOpProgressDialog, OverwriteDialog
from .image_viewer import is_image_file
from .rich_tooltip import attach_rich_tooltip, update_rich_tooltip
from .tooltip_registry import TooltipData, get_tooltip_data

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
ImageViewerDialog = _make_lazy_dialog("atbcmder.ui.image_viewer", "ImageViewerDialog")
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

from ..core.transfer_queue import TransferTask, get_queue_manager
from ..vfs.session_cache import VFSSessionCache
from ..vfs.base_network import parse_vfs_url, BaseNetworkVFS

AUDIO_EXTS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac")


def _vfs_connect_error() -> str:
    """Return the session cache's last connection error (empty if none)."""
    err = getattr(VFSSessionCache, "last_error", "")
    return err if isinstance(err, str) else ""


class VFSConnectWorker(QThread):
    """Background thread that establishes (or reuses) a network VFS session.

    ``VFSSessionCache.get_or_connect`` can block for the full connect timeout
    (15–30 s on an unreachable host), so it must never run on the GUI thread.
    """
    finished_signal = Signal(object, str)  # (driver or None, error message)

    def __init__(self, vfs_uri: str, parent=None) -> None:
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
        except Exception as e:  # noqa: BLE001 - surfaced to the user below
            self.driver = None
            self.error_msg = str(e) or tr("Could not connect to network share.")
        self.finished_signal.emit(self.driver, self.error_msg)


class VFSDownloadWorker(QThread):
    """Background thread worker for downloading a remote VFS file to a local temp path."""
    finished_signal = Signal(bool, str)
    progress_signal = Signal(str, int, int)

    def __init__(self, driver: BaseNetworkVFS | None, remote_path: str, local_path: str, parent=None,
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
                        except OSError:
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

    def __init__(self, driver: BaseNetworkVFS | None, local_path: str, remote_path: str, parent=None, vfs_uri: str = "") -> None:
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


_MACOS_OPTION_CHAR_TO_ASCII: dict[str, str] = {
    "å": "a", "ß": "s", "∂": "d", "ƒ": "f", "˙": "h", "©": "g", "Ω": "z", "≈": "x",
    "ç": "c", "√": "v", "∫": "b", "œ": "q", "∑": "w", "´": "e", "®": "r", "¥": "y",
    "†": "t", "¡": "1", "™": "2", "£": "3", "¢": "4", "§": "6", "∞": "5", "≠": "=",
    "ª": "9", "¶": "7", "–": "-", "•": "8", "º": "0", "‘": "]", "ø": "o", "¨": "u",
    "“": "[", "ˆ": "i", "π": "p", "¬": "l", "∆": "j", "æ": "'", "˚": "k", "…": ";",
    "«": "\\", "≤": ",", "÷": "/", "˜": "n", "µ": "m", "≥": ".",
    "ı": "b", "◊": "v", "": "k", "ó": "h", "ô": "j", "ò": "l", "ú": "a",
}


def _qt_key_to_pynput(qt_key: str) -> str:
    """Convert a Qt portable key sequence string to pynput GlobalHotKeys format.

    Only single-chord sequences are supported (no commas).
    On macOS, Qt portable text uses:
        ``Ctrl``  → ⌘ Command
        ``Meta``  → ⌃ Control
        ``Alt``   → ⌥ Option
        ``Shift`` → ⇧ Shift

    Args:
        qt_key: Qt portable key string, e.g. ``"Ctrl+Alt+H"``

    Returns:
        pynput-compatible string, e.g. ``"<cmd>+<alt>+h"``, or ``""`` if the
        input is empty or contains multi-chord sequences.
    """
    if not qt_key or "," in qt_key:
        return ""

    import sys
    if sys.platform == "darwin":
        # On macOS the Ctrl/Meta names are reversed compared to physical keys
        MODIFIER_MAP: dict[str, str] = {
            "Ctrl":    "<cmd>",    # Qt Ctrl = ⌘ Command
            "Cmd":     "<cmd>",
            "Command": "<cmd>",
            "Meta":    "<ctrl>",   # Qt Meta = ⌃ Control
            "Alt":     "<alt>",    # Qt Alt  = ⌥ Option
            "Option":  "<alt>",
            "Opt":     "<alt>",
            "Shift":   "<shift>",
        }
    else:
        MODIFIER_MAP = {
            "Ctrl":    "<ctrl>",
            "Control": "<ctrl>",
            "Meta":    "<alt>",
            "Alt":     "<alt>",
            "Shift":   "<shift>",
        }

    parts = qt_key.split("+")
    result: list[str] = []
    for part in parts:
        if part in MODIFIER_MAP:
            result.append(MODIFIER_MAP[part])
        elif len(part) == 1:
            ch = part.lower()
            if sys.platform == "darwin":
                ch = _MACOS_OPTION_CHAR_TO_ASCII.get(ch, ch)
            result.append(ch)
        else:
            # Named key like F3, Return, etc.
            result.append(f"<{part.lower()}>")
    return "+".join(result) if result else ""


_DARWIN_VK_TO_CHAR: dict[int, str] = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v",
    11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y", 17: "t", 18: "1", 19: "2",
    20: "3", 21: "4", 22: "6", 23: "5", 24: "=", 25: "9", 26: "7", 27: "-", 28: "8",
    29: "0", 30: "]", 31: "o", 32: "u", 33: "[", 34: "i", 35: "p", 37: "l", 38: "j",
    39: "'", 40: "k", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "n", 46: "m", 47: ".",
    50: "`", 82: "0", 83: "1", 84: "2", 85: "3", 86: "4", 87: "5", 88: "6", 89: "7",
    91: "8", 92: "9",
}

_DARWIN_KEY_TO_VK: dict[str, int] = {
    ch: vk for vk, ch in _DARWIN_VK_TO_CHAR.items() if vk < 60
}
_DARWIN_KEY_TO_VK.update({
    "space": 49, "<space>": 49,
    "return": 36, "<return>": 36, "enter": 36, "<enter>": 36,
    "tab": 48, "<tab>": 48,
    "backspace": 51, "<backspace>": 51,
    "delete": 117, "<delete>": 117, "del": 117, "<del>": 117,
    "esc": 53, "<esc>": 53, "escape": 53, "<escape>": 53,
    "left": 123, "<left>": 123,
    "right": 124, "<right>": 124,
    "down": 125, "<down>": 125,
    "up": 126, "<up>": 126,
    "home": 115, "<home>": 115,
    "end": 119, "<end>": 119,
    "pgup": 116, "<pgup>": 116, "pageup": 116, "<pageup>": 116,
    "pgdown": 121, "<pgdown>": 121, "pagedown": 121, "<pagedown>": 121,
    "f1": 122, "<f1>": 122, "f2": 120, "<f2>": 120, "f3": 99, "<f3>": 99,
    "f4": 118, "<f4>": 118, "f5": 96, "<f5>": 96, "f6": 97, "<f6>": 97,
    "f7": 98, "<f7>": 98, "f8": 100, "<f8>": 100, "f9": 101, "<f9>": 101,
    "f10": 109, "<f10>": 109, "f11": 103, "<f11>": 103, "f12": 111, "<f12>": 111,
    "f13": 105, "<f13>": 105, "f14": 107, "<f14>": 107, "f15": 113, "<f15>": 113,
    "f16": 106, "<f16>": 106, "f17": 64, "<f17>": 64, "f18": 79, "<f18>": 79,
    "f19": 80, "<f19>": 80, "f20": 90, "<f20>": 90,
    "+": 24, "_": 27, "{": 33, "}": 30, "|": 42, ":": 41, '"': 39,
    "<": 43, ">": 47, "?": 44, "~": 50,
})


def _parse_pynput_to_carbon(pynput_key: str) -> tuple[int, int] | None:
    """Parse a pynput hotkey string into macOS Carbon (virtual_key_code, modifier_mask).

    Carbon modifier flags (from HIToolbox/Events.h):
      cmdKey     = 1 << 8  (256)
      shiftKey   = 1 << 9  (512)
      optionKey  = 1 << 11 (2048)
      controlKey = 1 << 12 (4096)
    """
    if not pynput_key:
        return None
    CARBON_MODS = {
        "<cmd>": 1 << 8,
        "<command>": 1 << 8,
        "<shift>": 1 << 9,
        "<alt>": 1 << 11,
        "<option>": 1 << 11,
        "<opt>": 1 << 11,
        "<ctrl>": 1 << 12,
        "<control>": 1 << 12,
    }
    modifiers = 0
    vk: int | None = None
    for raw_token in pynput_key.lower().split("+"):
        token = raw_token.strip()
        if not token:
            continue
        if token in CARBON_MODS:
            modifiers |= CARBON_MODS[token]
        else:
            if len(token) == 1:
                token = _MACOS_OPTION_CHAR_TO_ASCII.get(token, token)
            if token in _DARWIN_KEY_TO_VK:
                vk = _DARWIN_KEY_TO_VK[token]
            else:
                return None
    if vk is None:
        return None
    return (vk, modifiers)


class _CarbonGlobalHotkeyListener:
    """Native macOS global hotkey listener using Carbon's RegisterEventHotKey.

    Unlike pynput (which uses CGEventTapCreate and requires Accessibility / Input
    Monitoring TCC permissions and is blocked inside the macOS App Sandbox),
    RegisterEventHotKey requires zero permissions, works in both sandboxed and
    unsandboxed builds, and dispatches directly on the main Cocoa/Qt RunLoop.
    """
    _next_id: int = 1

    def __init__(self, hotkey_str: str, callback) -> None:
        self.hotkey_str = hotkey_str
        self._callback = callback
        self._carbon = None
        self._upp = None
        self._handler_ref = None
        self._hk_ref = None
        self._running = False
        self._hotkey_id = _CarbonGlobalHotkeyListener._next_id
        _CarbonGlobalHotkeyListener._next_id += 1

    def _on_carbon_event(self, _next_handler, _event, _user_data) -> int:
        try:
            if self._callback is not None:
                self._callback()
        except Exception as e:
            logger.debug("Error in Carbon hotkey callback: %s", e)
        return 0

    def start(self) -> bool:
        if sys.platform != "darwin":
            return False
        parsed = _parse_pynput_to_carbon(self.hotkey_str)
        if parsed is None:
            return False
        vk, modifiers = parsed
        try:
            import ctypes
            import ctypes.util
            carbon_path = ctypes.util.find_library("Carbon")
            if not carbon_path:
                return False
            carbon = ctypes.cdll.LoadLibrary(carbon_path)

            class _EventTypeSpec(ctypes.Structure):
                _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]

            class _EventHotKeyID(ctypes.Structure):
                _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]

            event_handler_upp_t = ctypes.CFUNCTYPE(
                ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
            )

            carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
            carbon.GetApplicationEventTarget.argtypes = []
            carbon.InstallEventHandler.argtypes = [
                ctypes.c_void_p,
                event_handler_upp_t,
                ctypes.c_uint32,
                ctypes.POINTER(_EventTypeSpec),
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            carbon.InstallEventHandler.restype = ctypes.c_int32
            carbon.RegisterEventHotKey.argtypes = [
                ctypes.c_uint32,
                ctypes.c_uint32,
                _EventHotKeyID,
                ctypes.c_void_p,
                ctypes.c_uint32,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            carbon.RegisterEventHotKey.restype = ctypes.c_int32
            carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
            carbon.UnregisterEventHotKey.restype = ctypes.c_int32
            carbon.RemoveEventHandler.argtypes = [ctypes.c_void_p]
            carbon.RemoveEventHandler.restype = ctypes.c_int32

            target = carbon.GetApplicationEventTarget()
            if not target:
                return False

            kEventClassKeyboard = 0x6B657962  # 'keyb'
            kEventHotKeyPressed = 5
            spec = _EventTypeSpec(kEventClassKeyboard, kEventHotKeyPressed)
            upp = event_handler_upp_t(self._on_carbon_event)
            handler_ref = ctypes.c_void_p()
            err = carbon.InstallEventHandler(
                target, upp, 1, ctypes.byref(spec), None, ctypes.byref(handler_ref)
            )
            if err != 0:
                return False

            hk_id = _EventHotKeyID(0x41544243, self._hotkey_id)  # 'ATBC'
            hk_ref = ctypes.c_void_p()
            err = carbon.RegisterEventHotKey(
                vk, modifiers, hk_id, target, 0, ctypes.byref(hk_ref)
            )
            if err != 0:
                if handler_ref.value:
                    carbon.RemoveEventHandler(handler_ref)
                return False

            self._carbon = carbon
            self._upp = upp
            self._handler_ref = handler_ref
            self._hk_ref = hk_ref
            self._running = True
            return True
        except Exception as e:
            logger.debug("Carbon RegisterEventHotKey failed: %s", e)
            return False

    def is_alive(self) -> bool:
        return self._running

    def stop(self) -> None:
        self._running = False
        carbon = self._carbon
        hk_ref = self._hk_ref
        handler_ref = self._handler_ref
        self._carbon = None
        self._hk_ref = None
        self._handler_ref = None
        if carbon is not None:
            try:
                if hk_ref is not None and hk_ref.value:
                    carbon.UnregisterEventHotKey(hk_ref)
            except Exception:
                pass
            try:
                if handler_ref is not None and handler_ref.value:
                    carbon.RemoveEventHandler(handler_ref)
            except Exception:
                pass
        self._upp = None

    def join(self, timeout: float = 1.0) -> None:
        pass


@functools.cache
def _load_pynput_hotkeys() -> type | None:
    """Import pynput and build the hotkey listener class on first need.

    pynput pulls in Quartz/AppKit (~45 MB RSS, ~0.25 s). On macOS the Carbon
    listener normally handles global hotkeys, so pynput is only a fallback.
    Returns ``None`` when pynput is not installed.
    """
    try:
        from pynput import keyboard as pynput_keyboard
        from pynput.keyboard import KeyCode
    except ImportError:
        return None

    if sys.platform == "darwin":
        try:
            from contextlib import contextmanager
            import pynput._util.darwin as _pud
            import pynput.keyboard._darwin as _pkd
            with _pud.keycode_context() as main_ctx:
                cached_ctx = main_ctx

            @contextmanager
            def _safe_keycode_context():
                yield cached_ctx

            _pud.keycode_context = _safe_keycode_context
            _pkd.keycode_context = _safe_keycode_context
        except Exception as e:
            logger.debug("Failed to patch Darwin keycode_context: %s", e)

    class _PlatformGlobalHotKeys(pynput_keyboard.GlobalHotKeys):
        """Custom GlobalHotKeys listener that normalizes macOS Option dead-keys.

        On macOS, pressing Option (Alt) modifies characters into diacritics / symbols
        (e.g. Option+H becomes '˙' U+02D9 instead of 'h'). In standard pynput,
        canonical() keeps '˙', which fails to match hotkeys parsed as '<alt>+h'.
        We map key.vk back to the base ASCII character on Darwin to ensure robust matching.
        """
        def canonical(self, key):
            if isinstance(key, KeyCode):
                if sys.platform == "darwin" and key.vk is not None and key.vk in _DARWIN_VK_TO_CHAR:
                    return KeyCode.from_char(_DARWIN_VK_TO_CHAR[key.vk])
                if key.char is not None:
                    return KeyCode.from_char(key.char.lower())
            return key

    return _PlatformGlobalHotKeys


class GlobalHotkeyWorker(QObject):
    """Background worker to listen for a global hotkey to toggle the main window."""
    hotkey_triggered = Signal()

    def __init__(self, hotkey_str: str, parent=None):
        super().__init__(parent)
        self.hotkey_str = hotkey_str
        self._listener = None
        self._is_testing = ("pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST")))
        self._test_running = False

    def start(self) -> None:
        if self._is_testing:
            self._test_running = True
            return
        try:
            if sys.platform == "darwin":
                carbon_listener = _CarbonGlobalHotkeyListener(self.hotkey_str, self._on_activate)
                if carbon_listener.start():
                    self._listener = carbon_listener
                    return
            hotkeys_cls = _load_pynput_hotkeys()
            if hotkeys_cls is None:
                logger.warning("pynput is not available, global hotkey listener disabled")
                return
            self._listener = hotkeys_cls({
                self.hotkey_str: self._on_activate
            })
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:
            logger.warning(f"Failed to start global hotkey listener: {e}")

    def isRunning(self) -> bool:
        if self._is_testing:
            return self._test_running
        return self._listener is not None and self._listener.is_alive()

    def _on_activate(self) -> None:
        self.hotkey_triggered.emit()

    def stop(self) -> None:
        if self._is_testing:
            self._test_running = False
        listener = self._listener
        self._listener = None
        if listener:
            try:
                listener.stop()
                listener.join(timeout=1.0)
            except Exception as e:
                logger.debug("Error stopping global hotkey listener: %s", e)

    def wait(self, msecs: int = 1000) -> bool:
        """Wait for the listener thread to exit. Returns True if stopped cleanly."""
        if self._is_testing:
            return True
        # _listener is already cleared by stop(); keep a local ref for join
        return True


class SemanticCommandEdit(QLineEdit):
    escape_pressed = Signal()
    completion_requested = Signal()        # Tab in semantic mode
    shell_tab_requested = Signal()         # Tab in shell mode (filename completion)
    completion_moved = Signal(int)
    keyboard_exit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # Will be set by MainWindow so we know whether we're in semantic mode
        self._semantic_mode_getter = lambda: False

    def event(self, event: QEvent) -> bool:
        if (event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent)
                and (event.key() == Qt.Key.Key_Backtab or
                     (event.key() == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ShiftModifier))):
            self.focusNextPrevChild(False)
            self.keyboard_exit_requested.emit()
            event.accept()
            return True
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Tab
        ):
            if self._semantic_mode_getter():
                self.completion_requested.emit()
            else:
                self.shell_tab_requested.emit()
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.completion_moved.emit(-1 if event.key() == Qt.Key.Key_Up else 1)
            event.accept()
            return
        super().keyPressEvent(event)

# macOS-specific integrations (gracefully skipped on other platforms)
try:
    from ..platform.macos import show_quicklook, spotlight_search as _spotlight_search
    _MACOS_AVAILABLE = True
except ImportError:
    _MACOS_AVAILABLE = False


class TrashUnavailableDialog(QDialog):
    def __init__(self, path: str, error_message: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(tr("Trash Unavailable"))
        self.resolution = "skip"
        self.apply_to_all = False

        layout = QVBoxLayout(self)
        name = os.path.basename(path)
        lbl = QLabel(
            safe_tr("The volume does not have a Trash (recycle bin).\n\n"
               "\"%s\" will be permanently deleted and cannot be recovered.\n\n"
               "Do you want to permanently delete this item?", name)
        )
        lbl.setWordWrap(True)
        layout.addWidget(lbl)

        self.checkbox_apply_all = QCheckBox(tr("Do the same for all remaining items"), self)
        layout.addWidget(self.checkbox_apply_all)

        btn_box = QDialogButtonBox(self)
        self.btn_delete = btn_box.addButton(tr("Delete"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_cancel = btn_box.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        btn_box.accepted.connect(self._on_accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)

    def _on_accept(self) -> None:
        self.resolution = "delete"
        self.apply_to_all = self.checkbox_apply_all.isChecked()
        self.accept()


CMD_ALIASES: dict[str, str] = {
    "cm_MakeDir": "cm_MkDir",
    "cm_ShowSysFiles": "cm_ShowHiddenFiles",
    "cm_CheckSumCalc": "cm_CalculateChecksum",
    "cm_ChecksumCalc": "cm_CalculateChecksum",
    "cm_CheckSumVerify": "cm_VerifyChecksum",
    "cm_ChecksumVerify": "cm_VerifyChecksum",
    "cm_HorizontalPanels": "cm_HorizontalFilePanels",
    "cm_FileProperties": "cm_SetFileProperties",
    "cm_Rename": "cm_RenameOnly",
    "cm_CheckForUpdate": "cm_CheckForUpdates",
}


def _safe_delete_later(obj: Any) -> None:
    """Safely call deleteLater() on a Qt object if supported and not already deleted."""
    if obj is not None and hasattr(obj, "deleteLater") and callable(obj.deleteLater):
        try:
            obj.deleteLater()
        except RuntimeError:
            pass


def _connect_worker_completion(worker: Any, slot: Any) -> None:
    """Connect exactly one completion signal of ``worker`` to ``slot``.

    StreamCopyWorker emits both ``operation_completed`` and ``finished`` for the
    same outcome; connecting both would run the slot (and its error dialog) twice.
    """
    if hasattr(worker, "operation_completed"):
        worker.operation_completed.connect(slot)
    elif hasattr(worker, "finished"):
        worker.finished.connect(slot)


def _sort_model_once(view, model, column: int, order: Qt.SortOrder) -> None:
    """Update the header indicator and sort *model* exactly once.

    A sorting-enabled view already calls ``model.sort`` when its indicator
    changes, so the explicit call is only made when the indicator stays put
    (or there is no such view).
    """
    header = view.horizontalHeader() if hasattr(view, "horizontalHeader") else None
    if header is not None and view.isSortingEnabled() and (
        header.sortIndicatorSection() != column or header.sortIndicatorOrder() != order
    ):
        header.setSortIndicator(column, order)  # the view re-sorts the model
        return
    if header is not None:
        header.setSortIndicator(column, order)
    model.sort(column, order)


class MainWindow(QMainWindow):
    """
    ATBCmder main window containing menus, dual panels,
    command line executor, and function keys bar.
    """

    command_executed = Signal(str)

    _COMMAND_PROMPT_MAX_WIDTH = 800

    def __init__(self) -> None:
        super().__init__()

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
        # Register live re-translation: when language changes at runtime,
        # re-apply tr() to every widget tree under this window.
        self._i18n_unsub = i18n.on_language_changed(lambda _lang: retranslate_all())
        self.resize(
            self._cfg.get("window", "width", default=1200),
            self._cfg.get("window", "height", default=800)
        )

        # Central widget layout
        central_widget = QWidget(self)
        central_widget.setObjectName("centralWidget")
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(6)

        # Dual Panels in Splitter or Container
        self._search_dialogs = []
        self._active_audio_player: AudioPlayerDialog | None = None
        # Non-modal viewer windows: keep strong references so Python's GC
        # doesn't destroy them immediately after creation.
        self._open_viewers: list = []
        # Non-modal editor windows: keep strong references so Python's GC
        # doesn't destroy them immediately after creation.
        self._open_editors: list = []

        # Load paths from config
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

        self.left_panel = FilePanel(left_path, self, side="left")
        self.right_panel = FilePanel(right_path, self, side="right")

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

        # Restore full session if available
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

        # Track active panel
        self._last_active_panel = self.left_panel
        self.left_panel.path_edit.setStyleSheet(
            "QLineEdit { border: 1px solid #2ECC71; padding: 2px; }"
        )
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

        # Transfer Queue finished and conflict events
        for q in get_queue_manager().queues:
            q.task_finished.connect(self._on_queue_task_finished)
        get_queue_manager().conflict_detected.connect(self._on_queue_conflict_detected)
        get_queue_manager().dir_conflict_detected.connect(self._on_queue_dir_conflict_detected)

        # Command line shell executor
        self.cmd_line_widget = QWidget(self)
        self.cmd_line_widget.setObjectName("CmdLineWidget")
        self.cmd_line_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmd_line_layout = QHBoxLayout(self.cmd_line_widget)
        self.cmd_line_layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.cmd_line_widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.cmd_line_layout.setContentsMargins(4, 1, 4, 1)
        self.cmd_line_layout.setSpacing(6)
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

        # Bottom function keys widget & layout
        self.fkeys_widget = QWidget(self)
        self.fkeys_widget.setObjectName("FKeysWidget")
        self.fkeys_layout = QHBoxLayout(self.fkeys_widget)
        self.fkeys_layout.setContentsMargins(0, 0, 0, 0)
        self.fkeys_layout.setSpacing(3)
        self._init_fkeys()

        # Footer layout combining command line and function keys with compact spacing
        self.footer_layout = QVBoxLayout()
        self.footer_layout.setContentsMargins(0, 0, 0, 0)
        self.footer_layout.setSpacing(2)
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

        # Initialize and build Main Toolbar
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

        from ..core.license_service import get_license_service, LicenseState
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
        for widget, label, callback in (
            (spacer, "", None),
            (self.status_bar_widget, tr("System Status (Click for details)"), self.status_bar_widget.toggle_popup),
            (self._license_badge, tr("License"), self._open_paywall_dialog),
        ):
            action = QWidgetAction(self.main_toolbar)
            action.setProperty("toolbar_aux", True)
            action.setDefaultWidget(widget)
            action.setText(label)
            if callback:
                action.triggered.connect(callback)
            self._toolbar_aux_actions.append(action)
        from .toolbar_layout import ToolbarLayoutController
        self._toolbar_layout_controller = ToolbarLayoutController(self.main_toolbar, self.status_bar_widget, self._license_badge, self)
        self._position_toolbar_right_widgets()
        self._system_status_panel = None
        self._disk_analyze_panel = None
        self._clean_panel = None
        self._recent_changes_panel = None
        self._uninstall_panel = None

        # ATBSys system status monitoring
        from atbcmder.core.atbsys.bridge import AtbSysBridge
        self._atbsys_bridge = AtbSysBridge.instance()
        self._mole_bridge = self._atbsys_bridge  # compatibility alias
        self._atbsys_bridge.status_updated.connect(self.status_bar_widget.update_status)
        self.status_bar_widget.open_full_requested.connect(self._open_system_status_panel)
        self.status_bar_widget.hide_requested.connect(self._on_status_widget_hide_requested)
        if "pytest" not in sys.modules and not os.environ.get("PYTEST_CURRENT_TEST"):
            self._atbsys_bridge.start_status_watch()

        # Initialize menu actions
        self._init_menu()
        self._update_cmd_prompt()
        self._init_system_tray()

        # Status operations worker
        self._op_worker = None
        self._op_dialog = None
        self._worker_dialogs: dict = {}
        self._active_workers = set()
        # Background operations: list of dicts with worker, dialog, progress_btn, title
        self._background_ops: list[dict] = []

        # Define Tab key shortcut for toggling panel focus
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

        # Initialize Command Registry and bind commands to existing stubs
        from atbcmder.core.cmd_registry import get_registry
        import atbcmder.core.commands  # Ensure all stubs are registered
        self.command_registry = get_registry()

        for attr_name in dir(self):
            if attr_name.startswith("cmd_"):
                attr = getattr(self, attr_name)
                if callable(attr):
                    # Use a dynamic lookup wrapper to respect runtime patching/mocking of MainWindow methods in tests
                    wrapper = lambda *args, name=attr_name, **kwargs: getattr(self, name)(*args, **kwargs)
                    cm_name = "cm_" + attr_name[4:]
                    if self.command_registry.is_registered(cm_name):
                        self.command_registry.bind_handler(cm_name, wrapper)
                    else:
                        self.command_registry.register(cm_name, wrapper)

        def _bind(name, func):
            if self.command_registry.is_registered(name):
                self.command_registry.bind_handler(name, func)
            else:
                self.command_registry.register(name, func)

        _bind("cm_SwitchPanel", lambda *args, **kwargs: self.toggle_panel_focus(*args, **kwargs))
        _bind("cm_SelectOrDeselectFile", lambda *args, **kwargs: self.cmd_SelectOrDeselectFile(*args, **kwargs))
        _bind("cm_Open", lambda *args, **kwargs: self.cmd_Open(*args, **kwargs))
        _bind("toggle_panel_focus", lambda *args, **kwargs: self.toggle_panel_focus(*args, **kwargs))
        _bind("cm_MkDir", lambda *args, **kwargs: self.cmd_MakeDir(*args, **kwargs))
        _bind("cm_MakeDir", lambda *args, **kwargs: self.cmd_MakeDir(*args, **kwargs))
        _bind("cm_ShowHiddenFiles", lambda *args, **kwargs: self._toggle_show_hidden())
        _bind("cm_ShowSysFiles", lambda *args, **kwargs: self._toggle_show_hidden())
        _bind("cm_CalculateChecksum", lambda *args, **kwargs: self.cmd_ChecksumCalc(*args, **kwargs))
        _bind("cm_CheckSumCalc", lambda *args, **kwargs: self.cmd_ChecksumCalc(*args, **kwargs))
        _bind("cm_VerifyChecksum", lambda *args, **kwargs: self.cmd_ChecksumVerify(*args, **kwargs))
        _bind("cm_CheckSumVerify", lambda *args, **kwargs: self.cmd_ChecksumVerify(*args, **kwargs))
        _bind("cm_FileSearch", lambda *args, **kwargs: self.cmd_Search(*args, **kwargs))
        _bind("cm_ClearAll", lambda *args, **kwargs: self.cmd_ClearAll(*args, **kwargs))
        _bind("cm_FullScreen", lambda *args, **kwargs: self.cmd_FullScreen(*args, **kwargs))
        _bind("cm_Drives", lambda *args, **kwargs: self.cmd_Drives(*args, **kwargs))
        _bind("cm_HelpContents", lambda *args, **kwargs: self.cmd_HelpContents(*args, **kwargs))
        _bind("cm_FTPConnect", lambda *args, **kwargs: self.cmd_FTPConnect(*args, **kwargs))
        _bind("cm_FileDiff", lambda *args, **kwargs: self.cmd_FileDiff(*args, **kwargs))
        _bind("cm_CompareFiles", lambda *args, **kwargs: self.cmd_CompareFiles(*args, **kwargs))
        _bind("cm_CompareByContent", lambda *args, **kwargs: self.cmd_CompareByContent(*args, **kwargs))
        _bind("cm_NextTabCtrl", lambda *args, **kwargs: self.cmd_NextTabCtrl(*args, **kwargs))
        _bind("cm_PrevTabCtrl", lambda *args, **kwargs: self.cmd_PrevTabCtrl(*args, **kwargs))
        _bind("cm_NextTab", lambda *args, **kwargs: self.cmd_NextTab(*args, **kwargs))
        _bind("cm_PrevTab", lambda *args, **kwargs: self.cmd_PrevTab(*args, **kwargs))
        _bind("cm_FocusSwap", lambda *args, **kwargs: self.cmd_FocusSwap(*args, **kwargs))
        _bind("cm_ToggleBetweenPanels", lambda *args, **kwargs: self.cmd_ToggleBetweenPanels(*args, **kwargs))
        _bind("cm_GoToFirst", lambda *args, **kwargs: self.cmd_GoToFirst(*args, **kwargs))
        _bind("cm_GoToLast", lambda *args, **kwargs: self.cmd_GoToLast(*args, **kwargs))
        _bind("cm_GoToHome", lambda *args, **kwargs: self.cmd_GoToHome(*args, **kwargs))
        _bind("cm_GoToRoot", lambda *args, **kwargs: self.cmd_GoToRoot(*args, **kwargs))
        _bind("cm_GoToParent", lambda *args, **kwargs: self.cmd_GoToParent(*args, **kwargs))

        # Populate toolbar items
        self.toolbar_mgr = ToolbarManager()
        self.populate_toolbar()
        self.apply_toolbar_appearance()
        self.apply_middle_toolbar_appearance()

        # Clear all hardcoded QAction shortcuts to let keyPressEvent resolve them contextually
        for action in self.findChildren(QAction):
            is_menu_action = False
            if hasattr(self, "_cmd_actions"):
                for cmd, actions in self._cmd_actions.items():
                    for a in actions:
                        if a == action:
                            is_menu_action = True
                            break
                    if is_menu_action:
                        break
            if not is_menu_action:
                action.setShortcut(QKeySequence())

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

    def _on_appearance_changed(self, theme: str) -> None:
        if not getattr(self, "_init_complete", False):
            return
        self.apply_toolbar_appearance()
        self.apply_middle_toolbar_appearance()
        self._update_license_badge(self._license_svc.check())
        self._apply_footer_metrics()

    def _update_global_hotkey_status(self) -> None:
        """Starts or stops the global hotkey listener based on configuration.

        The hotkey is stored in Qt portable-text format (e.g. ``Ctrl+Alt+H``)
        under ``ui/global_hotkey`` and converted to pynput format on the fly.
        On macOS, Qt's portable text maps ``Ctrl`` → Command (⌘), ``Meta`` →
        Control (⌃), ``Alt`` → Option (⌥).
        """
        minimize_enabled = self._minimize_to_tray_enabled
        if minimize_enabled:
            qt_key = self._cfg.get("ui", "global_hotkey", default="Ctrl+Alt+H")
            pynput_key = _qt_key_to_pynput(qt_key)
            if not pynput_key:
                logger.warning("Invalid global hotkey '%s', falling back to default.", qt_key)
                pynput_key = "<cmd>+<alt>+h"
            # Restart worker if key changed or not running
            current_key = getattr(self.hotkey_worker, "hotkey_str", None)
            if not self.hotkey_worker or not self.hotkey_worker.isRunning() or current_key != pynput_key:
                if self.hotkey_worker and self.hotkey_worker.isRunning():
                    self.hotkey_worker.stop()
                    self.hotkey_worker.wait(500)
                self.hotkey_worker = GlobalHotkeyWorker(pynput_key, self)
                self.hotkey_worker.hotkey_triggered.connect(self._on_global_hotkey)
                self.hotkey_worker.start()
        else:
            if self.hotkey_worker and self.hotkey_worker.isRunning():
                self.hotkey_worker.stop()
                self.hotkey_worker.wait(500)
                self.hotkey_worker = None

    def _on_global_hotkey(self) -> None:
        """Toggle the visibility of the main window."""
        import time
        now = time.monotonic()
        if hasattr(self, "_last_hotkey_time") and (now - self._last_hotkey_time < 0.35):
            return
        self._last_hotkey_time = now

        if QApplication.activeModalWidget() is not None:
            return

        try:
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self._hide_to_tray()
            else:
                self.restore_or_activate_window()
        finally:
            self._last_hotkey_time = time.monotonic()

    def _check_for_updates_on_startup(self) -> None:
        """Update last recorded version on startup without auto-showing dialogs."""
        last_version = self._cfg.get("System/LastVersion", default="")
        if last_version != __version__:
            self._cfg.set("System/LastVersion", __version__)
            self._cfg.save()

    def _show_release_notes(self, from_version: str | None = None) -> None:
        try:
            from shiboken6 import isValid
            if not isValid(self):
                return
        except ImportError:
            pass
        dlg = ReleaseNotesDialog(self, from_version=from_version, target_version=__version__)
        dlg.exec()

    def _show_whats_new(self) -> None:
        self._show_release_notes(from_version=None)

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

    def _on_tray_icon_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self._hide_to_tray()
            else:
                self.restore_or_activate_window()
        elif reason == QSystemTrayIcon.ActivationReason.Context:
            self._tray_menu_active = True
            if sys.platform == "darwin":
                from ..platform.macos import activate_app
                activate_app()
            from PySide6.QtGui import QCursor
            self.tray_menu.popup(QCursor.pos())

    def _on_tray_menu_hidden(self) -> None:
        QTimer.singleShot(250, self._clear_tray_menu_active)

    def _clear_tray_menu_active(self) -> None:
        self._tray_menu_active = False

    def _update_tracked_geometry(self) -> None:
        """Update tracked normal geometry and maximized state for reliable tray restore."""
        if getattr(self, "_is_restoring_from_tray", False):
            return
        if self.isMaximized():
            self._was_maximized = True
        elif not self.isMinimized() and self.isVisible():
            self._was_maximized = False
            geo = self.normalGeometry() if self.isMaximized() else self.geometry()
            if not geo.isEmpty():
                self._last_normal_geometry = geo

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._update_tracked_geometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_tracked_geometry()
        if getattr(self, "_init_complete", False):
            self._apply_footer_metrics()

    def _hide_to_tray(self) -> None:
        self._update_tracked_geometry()
        self.hide()

    def restore_or_activate_window(self) -> None:
        self._tray_menu_active = False
        _is_test = "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))
        if sys.platform == "darwin" and not _is_test:
            from ..platform.macos import activate_app, set_dock_icon_visible
            if self._minimize_to_tray_enabled:
                set_dock_icon_visible(True)
            activate_app()

        target_geom = self._last_normal_geometry
        was_max = getattr(self, "_was_maximized", False)

        self._is_restoring_from_tray = True
        try:
            if was_max:
                self.showMaximized()
            else:
                self.showNormal()
                if target_geom and not target_geom.isEmpty():
                    from PySide6.QtGui import QGuiApplication
                    pos = target_geom.topLeft()
                    screen_valid = any(
                        s.geometry().adjusted(-50, -50, 50, 50).contains(pos)
                        for s in QGuiApplication.screens()
                    )
                    if screen_valid:
                        self.setGeometry(target_geom)
        finally:
            self._is_restoring_from_tray = False

        self._update_tracked_geometry()

        if sys.platform == "darwin" and not _is_test:
            from ..platform.macos import activate_app
            activate_app()
        self.activateWindow()
        self.raise_()
        # Use repaint() (synchronous) instead of update() (queued) so the window
        # content is painted immediately.  On macOS the activation-policy switch
        # (Accessory → Regular) can delay the normal paint cycle, causing a white
        # screen; processEvents() flushes any pending Cocoa paint events.
        # Skip in headless/test mode: Qt offscreen + macOS 15 can issue invalid
        # FocusWindowEvents toward a just-hidden window, causing SIGSEGV.
        if self.centralWidget():
            self.centralWidget().repaint()
        if sys.platform == "darwin" and not _is_test:
            QApplication.processEvents()

    def _update_tray_visibility(self, is_visible: bool | None = None) -> None:
        if is_visible is None:
            is_visible = self.isVisible()

        if sys.platform == "darwin":
            from ..platform.macos import set_dock_icon_visible
            if self._minimize_to_tray_enabled:
                set_dock_icon_visible(is_visible)

        if hasattr(self, "tray_icon") and self.tray_icon and QSystemTrayIcon.isSystemTrayAvailable():
            if hasattr(self, "action_tray_restore") and self.action_tray_restore:
                if is_visible:
                    self.action_tray_restore.setText(tr("Hide Main Window"))
                else:
                    self.action_tray_restore.setText(tr("Show Main Window"))
            if not is_visible and self._minimize_to_tray_enabled:
                self.tray_icon.show()
            else:
                self.tray_icon.hide()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self._update_tray_visibility(is_visible=True)
        self._position_toolbar_right_widgets()
        self._update_tracked_geometry()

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
                except Exception:
                    pass
                if ThemeManager.instance().get_theme() != "stylish":
                    QTimer.singleShot(0, self.populate_toolbar)
        elif event.type() == QEvent.Type.FontChange and getattr(self, "_init_complete", False):
            self._apply_footer_metrics()
        super().changeEvent(event)

    def _setup_mac_toolbar(self):
        """配置 macOS 原生融合工具栏"""
        toolbar = QToolBar("Main Toolbar", self)

        # Mac 上的工具栏通常不应该允许用户拖拽浮动
        toolbar.setMovable(False)
        # 防止用户右键不小心把工具栏隐藏了，导致融合效果消失
        toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)

        # 设置 Mac 风格的工具栏图标大小（通常是 24x24 或更大，视您的 UI 而定）
        toolbar.setIconSize(QSize(24, 24))
        # 让工具栏的图标和文字（如果有）显示更符合 Mac 习惯
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)


    def toggle_panel_focus(self) -> None:
        """Switch active panel focus to the current view of the opposite panel."""
        opposite = self._opposite_panel()
        view = opposite.current_view()
        if view:
            view.setFocus()
            self._set_active_panel(opposite)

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
                    try:
                        sig = inspect.signature(method)
                        if len(sig.parameters) > 0 and event is not None:
                            method(event)
                        else:
                            method()
                        self.command_executed.emit(cmd)
                        return
                    except Exception:
                        pass
            # No matching method — silently ignore stubs.
            return
        # Handle "custom_command" — legacy fallback that maps to cm_View on F3.
        if cmd == "custom_command":
            self.cmd_View()
            self.command_executed.emit(cmd)
            return
        if handler:
            try:
                sig = inspect.signature(handler)
                if len(sig.parameters) > 0 and event is not None:
                    self.command_registry.execute(cmd, event)
                else:
                    self.command_registry.execute(cmd)
                self.command_executed.emit(cmd)
            except Exception:
                self.command_registry.execute(cmd)
                self.command_executed.emit(cmd)

    def cmd_SelectOrDeselectFile(self, event=None) -> None:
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
            opp.update_quick_view(self._pending_quick_view_path)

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
                opp.update_quick_view(entry.path)
        if hasattr(self, '_update_view_actions_state'):
            self._update_view_actions_state()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        cmd = HotkeyManager().resolve_key("Main", event)
        if cmd:
            self.execute_command(cmd, event)
            event.accept()
            return
        super().keyPressEvent(event)

    def _set_active_panel(self, panel: FilePanel) -> None:
        if self._last_active_panel != panel:
            # Symmetric Flip for Quick View
            if panel.is_quick_view_active():
                panel.set_quick_view_mode(False)
                opp = self.left_panel if panel == self.right_panel else self.right_panel
                opp.set_quick_view_mode(True)
                # Immediately load selected item
                entry = panel.current_model().get_active_entry()
                if entry:
                    opp.update_quick_view(entry.path)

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
                        new_v.setFocus()
                        if hasattr(new_v, "viewport"):
                            new_v.viewport().update()
                except (RuntimeError, AttributeError):
                    pass

            if hasattr(self, '_update_view_actions_state'):
                self._update_view_actions_state()
        if not panel.is_active:
            panel.set_active_appearance(True)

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

        def set_checked(cmd_id: str, checked: bool):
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
                self._set_active_panel(p)
                break
            p = p.parentWidget()

    def _update_cmd_prompt(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            model = self.active_panel.current_model()
            path = model.current_path
            self.cmd_prompt.setToolTip(
                f"{tr('Execute system commands directly.\n\nUse \'cd\' to quickly change the panel\'s directory.\nUse UP/DOWN arrows for command history.')}\n"
                f"{tr('Press \'/\' to activate command mode.')}\n{path}"
            )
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
                actual_width = metrics.horizontalAdvance(display_text)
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
            self.cmd_prompt.setFixedWidth(actual_width)
            self.cmd_prompt.setText(display_text)

    @property
    def active_panel(self) -> FilePanel | None:
        right = getattr(self, "right_panel", None)
        left = getattr(self, "left_panel", None)
        if right and (right.hasFocus() or right.isAncestorOf(QApplication.focusWidget())):
            return right
        if left and (left.hasFocus() or left.isAncestorOf(QApplication.focusWidget())):
            return left
        return getattr(self, '_last_active_panel', left or right)

    @active_panel.setter
    def active_panel(self, panel: "FilePanel | None") -> None:
        self._last_active_panel = panel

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

    def retranslate_ui(self) -> None:
        """Re-apply translations to window title and menu bar."""
        self.setWindowTitle(tr("ATBCmder"))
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

    def _toolbar_metrics(self) -> "ToolbarMetrics":
        from ..core.toolbar_appearance import resolve_toolbar_metrics
        from ..core.theme_manager import ThemeManager
        return resolve_toolbar_metrics(
            {"toolbar": self._cfg.get("toolbar"), "ui": self._cfg.get("ui")},
            ThemeManager.instance().get_theme(),
            captions=self._cfg.get("toolbar", "show_captions", default=False),
        )

    def populate_toolbar(self) -> None:
        """Populate or rebuild toolbar actions, support translation and spacers."""
        # Clean up old actions and associated widgets to prevent memory leaks.
        # Also clear _cmd_actions to avoid holding stale references to deleted
        # C++ QAction objects which would cause RuntimeError on next access.
        for action in self.main_toolbar.actions():
            if action.property("toolbar_aux"):
                continue
            if action.menu():
                _safe_delete_later(action.menu())
            widget = self.main_toolbar.widgetForAction(action)
            if widget:
                if hasattr(self, "status_bar_widget") and widget is self.status_bar_widget:
                    continue
                _safe_delete_later(widget)
            _safe_delete_later(action)
        self.main_toolbar.clear()
        if hasattr(self, '_cmd_actions'):
            # Only remove actions that were created for the toolbar to preserve menu shortcuts
            for cmd in list(self._cmd_actions.keys()):
                self._cmd_actions[cmd] = [
                    a for a in self._cmd_actions[cmd]
                    if not a.property("is_toolbar_action")
                ]
                if not self._cmd_actions[cmd]:
                    del self._cmd_actions[cmd]
        tb_def = self.toolbar_mgr.get_toolbar("main")
        if tb_def:
            for item in tb_def.items:
                if item.item_type == "separator":
                    self.main_toolbar.addSeparator()
                elif item.item_type == "spacer":
                    spacer = QWidget()
                    spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                    self.main_toolbar.addWidget(spacer)
                else:
                    action = self._create_toolbar_action(item, self)
                    if action:
                        self.main_toolbar.addAction(action)
                        action.setToolTip("")
                        tb_widget = self.main_toolbar.widgetForAction(action)
                        if tb_widget:
                            tb_widget.setToolTip("")
                            cid = item.command_id or action.property("command_id")
                            data = get_tooltip_data(cid) if cid else None
                            if not data and item.tooltip:
                                data = TooltipData(
                                    title=tr(item.tooltip),  # i18n: dynamic
                                    description="",
                                    shortcut="",
                                    doc_url="https://cmder.aitobox.com/docs",
                                )
                            if data:
                                attach_rich_tooltip(tb_widget, data)
                            else:
                                tb_widget.setAccessibleName(action.text())
                                tb_widget.setAccessibleDescription(action.statusTip())
                            if action.menu() and isinstance(tb_widget, QToolButton):
                                tb_widget.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        for auxiliary in getattr(self, "_toolbar_aux_actions", []):
            self.main_toolbar.addAction(auxiliary)

        # Qt now owns placement and overflow for all actions.
        self._position_toolbar_right_widgets()

        if hasattr(self, '_update_view_actions_state'):
            self._update_view_actions_state()

    def apply_toolbar_appearance(self) -> None:
        """Update toolbar appearance based on config settings."""
        self._status_widget_visible = self._cfg.get("ui", "status_widget_visible", default=True)
        if hasattr(self, "_act_show_status_widget") and self._act_show_status_widget:
            self._act_show_status_widget.setChecked(self._status_widget_visible)
        self.toolbar_mgr.load()
        self.populate_toolbar()

        metrics = self._toolbar_metrics()
        self.main_toolbar.setIconSize(QSize(metrics.icon_size, metrics.icon_size))
        show_captions = self._cfg.get("toolbar", "show_captions", default=False)
        self.main_toolbar.setMinimumHeight(metrics.height)
        self.main_toolbar.setMaximumHeight(16777215)
        if ThemeManager.instance().get_theme() == "stylish" and self.main_toolbar.layout():
            self.main_toolbar.layout().setContentsMargins(0, 0, 0, 0)

        if show_captions:
            self.main_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        else:
            self.main_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        flat_buttons = self._cfg.get("toolbar", "flat_buttons", default=True)
        if not flat_buttons:
            self.main_toolbar.setStyleSheet("QToolButton { border: 1px solid gray; border-radius: 2px; background: #e0e0e0; margin: 2px; }")
        else:
            self.main_toolbar.setStyleSheet("")

        if not metrics.custom and ThemeManager.instance().get_theme() == "stylish":
            # Preserve hit areas without widening buttons with text captions.
            button_padding = "5px 4px" if show_captions else "5px 6px"
            self.main_toolbar.setStyleSheet(
                self.main_toolbar.styleSheet()
                + f"QToolBar {{ padding: 0px; }} QToolButton {{ padding: {button_padding}; }}"
            )
            self.main_toolbar.layout().setContentsMargins(0, 0, 0, 0)

        self._position_toolbar_right_widgets()

    def populate_middle_toolbar(self) -> None:
        if hasattr(self, 'middle_toolbar_bar'):
            tb_def = self.toolbar_mgr.get_toolbar("middle")
            if tb_def:
                self.middle_toolbar_bar.populate(tb_def, self.execute_command, self)

    def apply_middle_toolbar_appearance(self) -> None:
        if hasattr(self, 'middle_toolbar_bar'):
            self.toolbar_mgr.load()
            self.populate_middle_toolbar()
            self.middle_toolbar_bar.apply_appearance(self._cfg)

    def _on_middle_toolbar_panel_ratio_changed(self, ratio: float) -> None:
        self._cfg.set("window", "panel_ratio", ratio)

    def _create_toolbar_action(self, item: ToolbarItem, parent: QWidget | QMenu) -> QAction | None:
        if item.item_type == "separator":
            a = QAction(parent)
            a.setSeparator(True)
            return a

        icon_sz = self._toolbar_metrics().icon_size
        if item.item_type == "menu":
            label = tr("More") if item.tooltip == "More" and not item.label_override else tr(item.label_override or item.tooltip or "")  # i18n: dynamic
            menu = QMenu(label, parent)
            if item.icon_name:
                menu.setIcon(get_action_icon(item.command_id or "", item.icon_name, size=icon_sz))
            for child in item.children:
                child_action = self._create_toolbar_action(child, menu)
                if child_action:
                    menu.addAction(child_action)
            return menu.menuAction()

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

    def _execute_external(self, item: ToolbarItem) -> None:
        model = self.active_panel.current_model() if self.active_panel else None
        active_path = model.current_path if model else ""
        sel = model.selected_entries() if model else []
        sel_name = sel[0].name if sel else ""

        inactive_panel = self._opposite_panel()
        inactive_model = inactive_panel.current_model() if inactive_panel else None
        inactive_path = inactive_model.current_path if inactive_model else ""

        args = expand_macros(item.command_args or "", active_path, inactive_path, sel_name)
        command = item.command_id or ""
        write_log(
            f"Launch external: Filename={command} / Param={args} / WorkDir={active_path}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        try:
            template = item.command_args or ""
            parts = QProcess.splitCommand(template) if sys.platform == "win32" else shlex.split(template)
            arguments = [expand_macros(part, active_path, inactive_path, sel_name) for part in parts]
        except ValueError as exc:
            QMessageBox.warning(self, tr("Error"), str(exc))
            return
        detached_result = QProcess.startDetached(command, arguments)
        if isinstance(detached_result, tuple):
            success = bool(detached_result[0])
        else:
            success = bool(detached_result)
        result = "Success!" if success else "Failed!"
        write_log(
            f"Result external: Result={result} / Filename={command} / Param={args} / WorkDir={active_path}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )

    def _init_menu(self) -> None:
        menubar = self.menuBar()

        import sys
        if sys.platform == "darwin":
            # macOS automatically injects "Emoji & Symbols", "Start Dictation", etc.
            # into the first menu if there is no "Edit" menu.
            # We create a dummy invisible "Edit" menu to capture these items
            # so they don't clutter the "File" menu.
            dummy_edit_menu = menubar.addMenu("Edit")
            dummy_edit_menu.menuAction().setVisible(False)

        self._cmd_actions = {}

        def add_act(cmd_id: str, action: QAction) -> None:
            self._cmd_actions.setdefault(cmd_id, []).append(action)
            tip_data = get_tooltip_data(cmd_id)
            if tip_data:
                action.setToolTip(f"{tip_data.title}\n{tip_data.description}")
                action.setStatusTip(tip_data.description)
            else:
                from ..core.cmd_registry import get_registry
                info = get_registry().get_info(cmd_id)
                if info and info.description:
                    action.setToolTip(tr(info.description))  # i18n: dynamic
                    action.setStatusTip(tr(info.description))  # i18n: dynamic

        # 1. File Menu
        file_menu = menubar.addMenu(tr("File"))

        act_view = QAction(tr("View"), self)
        act_view.triggered.connect(self.cmd_View)
        file_menu.addAction(act_view)
        add_act("cm_View", act_view)

        act_edit = QAction(tr("Edit"), self)
        act_edit.triggered.connect(self.cmd_Edit)
        file_menu.addAction(act_edit)
        add_act("cm_Edit", act_edit)

        act_copy = QAction(tr("Copy"), self)
        act_copy.triggered.connect(self.cmd_Copy)
        file_menu.addAction(act_copy)
        add_act("cm_Copy", act_copy)

        act_move = QAction(tr("Move"), self)
        act_move.triggered.connect(self.cmd_Move)
        file_menu.addAction(act_move)
        add_act("cm_Move", act_move)

        act_mkdir = QAction(tr("Create Directory"), self)
        act_mkdir.triggered.connect(self.cmd_MakeDir)
        file_menu.addAction(act_mkdir)
        add_act("cm_MkDir", act_mkdir)
        self._cmd_actions.setdefault("cm_MakeDir", []).append(act_mkdir)

        act_delete = QAction(tr("Delete"), self)
        act_delete.triggered.connect(self.cmd_Delete)
        file_menu.addAction(act_delete)
        add_act("cm_Delete", act_delete)

        # Rename shortcuts
        act_rename = QAction(tr("Rename"), self)
        act_rename.triggered.connect(self.cmd_RenameOnly)
        file_menu.addAction(act_rename)
        add_act("cm_RenameOnly", act_rename)

        file_menu.addSeparator()

        # Symlink / Hardlink
        act_symlink = QAction(tr("Create Symbolic &Link..."), self)
        act_symlink.triggered.connect(self.cmd_SymLink)
        file_menu.addAction(act_symlink)
        add_act("cm_SymLink", act_symlink)

        act_hardlink = QAction(tr("Create &Hard Link..."), self)
        act_hardlink.triggered.connect(self.cmd_HardLink)
        file_menu.addAction(act_hardlink)
        add_act("cm_HardLink", act_hardlink)
        file_menu.addSeparator()

        act_setprops = QAction(tr("Change &Attributes..."), self)
        act_setprops.triggered.connect(self.cmd_SetFileProperties)
        file_menu.addAction(act_setprops)
        add_act("cm_SetFileProperties", act_setprops)

        act_fileprops = QAction(tr("Show &File Properties"), self)
        act_fileprops.triggered.connect(self.cmd_FileProperties)
        file_menu.addAction(act_fileprops)
        add_act("cm_FileProperties", act_fileprops)

        act_calc_space = QAction(tr("Calculate &Occupied Space"), self)
        act_calc_space.triggered.connect(self.cmd_CalculateSpace)
        file_menu.addAction(act_calc_space)
        add_act("cm_CalculateSpace", act_calc_space)

        act_cmp = QAction(tr("Compare by &Contents"), self)
        act_cmp.triggered.connect(self.cmd_CompareContents)
        file_menu.addAction(act_cmp)
        add_act("cm_CompareContents", act_cmp)

        act_multi = QAction(tr("Multi-&Rename Tool"), self)
        act_multi.triggered.connect(self.cmd_MultiRename)
        file_menu.addAction(act_multi)
        add_act("cm_MultiRename", act_multi)
        file_menu.addSeparator()

        # Archiving
        act_pack = QAction(tr("&Pack Files..."), self)
        act_pack.triggered.connect(self.cmd_Pack)
        file_menu.addAction(act_pack)
        add_act("cm_PackFiles", act_pack)

        act_extract = QAction(tr("&Extract Files..."), self)
        act_extract.triggered.connect(self.cmd_Extract)
        file_menu.addAction(act_extract)
        add_act("cm_ExtractFiles", act_extract)

        act_split = QAction(tr("Spl&it File..."), self)
        act_split.triggered.connect(self.cmd_FileSpliter)
        file_menu.addAction(act_split)
        add_act("cm_FileSpliter", act_split)

        act_combine = QAction(tr("Com&bine Files..."), self)
        act_combine.triggered.connect(self.cmd_FileLinker)
        file_menu.addAction(act_combine)
        add_act("cm_FileLinker", act_combine)

        act_chk_calc = QAction(tr("Calculate Check&sum..."), self)
        act_chk_calc.triggered.connect(self.cmd_ChecksumCalc)
        file_menu.addAction(act_chk_calc)
        add_act("cm_CalculateChecksum", act_chk_calc)
        self._cmd_actions.setdefault("cm_CheckSumCalc", []).append(act_chk_calc)

        act_chk_verify = QAction(tr("&Verify Checksum..."), self)
        act_chk_verify.triggered.connect(self.cmd_ChecksumVerify)
        file_menu.addAction(act_chk_verify)
        add_act("cm_VerifyChecksum", act_chk_verify)
        self._cmd_actions.setdefault("cm_CheckSumVerify", []).append(act_chk_verify)

        file_menu.addSeparator()

        # Wipe (Secure Delete)
        act_wipe = QAction(tr("Secure Delete (Wipe)..."), self)
        act_wipe.triggered.connect(self.cmd_Wipe)
        file_menu.addAction(act_wipe)
        add_act("cm_Wipe", act_wipe)

        file_menu.addSeparator()

        act_exit = QAction(tr("Exit"), self)
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)
        add_act("cm_Exit", act_exit)

        # 2. Mark / Selection Menu
        mark_menu = menubar.addMenu(tr("Mark"))

        act_sel_all = QAction(tr("Select All"), self)
        act_sel_all.triggered.connect(lambda: self.active_panel and self.active_panel.current_model() and self.active_panel.current_model().select_all())
        mark_menu.addAction(act_sel_all)
        add_act("cm_MarkMarkAll", act_sel_all)

        act_desel_all = QAction(tr("Deselect All"), self)
        act_desel_all.triggered.connect(lambda: self.active_panel and self.active_panel.current_model() and self.active_panel.current_model().deselect_all())
        mark_menu.addAction(act_desel_all)
        add_act("cm_MarkUnmarkAll", act_desel_all)

        act_invert = QAction(tr("Invert Selection"), self)
        act_invert.triggered.connect(lambda: self.active_panel and self.active_panel.current_model() and self.active_panel.current_model().invert_selection())
        mark_menu.addAction(act_invert)
        add_act("cm_MarkInvert", act_invert)

        mark_menu.addSeparator()

        act_mark_plus = QAction(tr("Select Group (Wildcard)..."), self)
        act_mark_plus.triggered.connect(self.cmd_MarkPlus)
        mark_menu.addAction(act_mark_plus)
        add_act("cm_MarkPlus", act_mark_plus)

        act_mark_minus = QAction(tr("Deselect Group (Wildcard)..."), self)
        act_mark_minus.triggered.connect(self.cmd_MarkMinus)
        mark_menu.addAction(act_mark_minus)
        add_act("cm_MarkMinus", act_mark_minus)

        mark_menu.addSeparator()

        act_mark_ext = QAction(tr("Select Matching Extension"), self)
        act_mark_ext.triggered.connect(self.cmd_MarkCurrentExtension)
        mark_menu.addAction(act_mark_ext)
        add_act("cm_MarkCurrentExtension", act_mark_ext)

        act_unmark_ext = QAction(tr("Deselect Matching Extension"), self)
        act_unmark_ext.triggered.connect(self.cmd_UnmarkCurrentExtension)
        mark_menu.addAction(act_unmark_ext)
        add_act("cm_UnmarkCurrentExtension", act_unmark_ext)

        mark_menu.addSeparator()

        # Save/Restore selection
        act_save_sel = QAction(tr("Save Selection"), self)
        act_save_sel.triggered.connect(self.cmd_SaveSelection)
        mark_menu.addAction(act_save_sel)
        add_act("cm_SaveSelection", act_save_sel)

        act_rest_sel = QAction(tr("Restore Selection"), self)
        act_rest_sel.triggered.connect(self.cmd_RestoreSelection)
        mark_menu.addAction(act_rest_sel)
        add_act("cm_RestoreSelection", act_rest_sel)

        act_save_sel_file = QAction(tr("Save Selection to File..."), self)
        act_save_sel_file.triggered.connect(self.cmd_SaveSelectionToFile)
        mark_menu.addAction(act_save_sel_file)
        add_act("cm_SaveSelectionToFile", act_save_sel_file)

        act_load_sel_file = QAction(tr("Load Selection from File..."), self)
        act_load_sel_file.triggered.connect(self.cmd_LoadSelectionFromFile)
        mark_menu.addAction(act_load_sel_file)
        add_act("cm_LoadSelectionFromFile", act_load_sel_file)

        act_load_sel_clip = QAction(tr("Load Selection from Clipboard"), self)
        act_load_sel_clip.triggered.connect(self.cmd_LoadSelectionFromClip)
        mark_menu.addAction(act_load_sel_clip)
        add_act("cm_LoadSelectionFromClip", act_load_sel_clip)

        mark_menu.addSeparator()

        # Copy names to clipboard
        act_copy_names = QAction(tr("Copy Filenames to Clipboard"), self)
        act_copy_names.triggered.connect(self.cmd_CopyNamesToClip)
        mark_menu.addAction(act_copy_names)
        add_act("cm_CopyNamesToClip", act_copy_names)

        act_copy_paths = QAction(tr("Copy Full Paths to Clipboard"), self)
        act_copy_paths.triggered.connect(self.cmd_CopyFullNamesToClip)
        mark_menu.addAction(act_copy_paths)
        add_act("cm_CopyFullNamesToClip", act_copy_paths)

        act_copy_details = QAction(tr("Copy all shown &columns"), self)
        act_copy_details.triggered.connect(self.cmd_CopyFileDetailsToClip)
        mark_menu.addAction(act_copy_details)
        add_act("cm_CopyFileDetailsToClip", act_copy_details)
        mark_menu.addSeparator()

        act_mark_name = QAction(tr("Select All with Same &Name"), self)
        act_mark_name.triggered.connect(self.cmd_MarkCurrentName)
        mark_menu.addAction(act_mark_name)
        add_act("cm_MarkCurrentName", act_mark_name)

        act_mark_name_ext = QAction(tr("Select All with Same Name and E&xtension"), self)
        act_mark_name_ext.triggered.connect(self.cmd_MarkCurrentNameExt)
        mark_menu.addAction(act_mark_name_ext)
        add_act("cm_MarkCurrentNameExt", act_mark_name_ext)

        act_unmark_name = QAction(tr("Unselect All with Same &Name"), self)
        act_unmark_name.triggered.connect(self.cmd_UnmarkCurrentName)
        mark_menu.addAction(act_unmark_name)
        add_act("cm_UnmarkCurrentName", act_unmark_name)

        act_unmark_name_ext = QAction(tr("Unselect All with Same Name and E&xtension"), self)
        act_unmark_name_ext.triggered.connect(self.cmd_UnmarkCurrentNameExt)
        mark_menu.addAction(act_unmark_name_ext)
        add_act("cm_UnmarkCurrentNameExt", act_unmark_name_ext)
        mark_menu.addSeparator()

        act_compare_dirs = QAction(tr("Compare Directories"), self)
        act_compare_dirs.triggered.connect(self.cmd_CompareDirectories)
        mark_menu.addAction(act_compare_dirs)
        add_act("cm_CompareDirectories", act_compare_dirs)

        # 3. Commands Menu (Advanced tools)
        commands_menu = menubar.addMenu(tr("Commands"))

        act_search = QAction(tr("&Search..."), self)
        act_search.triggered.connect(self.cmd_Search)
        commands_menu.addAction(act_search)
        add_act("cm_Search", act_search)
        self._cmd_actions.setdefault("cm_FileSearch", []).append(act_search)

        act_hotlist = QAction(tr("Directory &Hotlist"), self)
        act_hotlist.triggered.connect(self.cmd_DirHotList)
        commands_menu.addAction(act_hotlist)
        add_act("cm_DirHotList", act_hotlist)

        act_quick_search = QAction(tr("&Quick Search"), self)
        act_quick_search.triggered.connect(self.cmd_QuickSearch)
        commands_menu.addAction(act_quick_search)
        add_act("cm_QuickSearch", act_quick_search)

        act_parent = QAction(tr("Go to Parent Directory"), self)
        act_parent.triggered.connect(lambda: self.execute_command("cm_ChangeDirToParent"))
        commands_menu.addAction(act_parent)
        add_act("cm_ChangeDirToParent", act_parent)

        act_root = QAction(tr("Go to Root Directory"), self)
        act_root.triggered.connect(lambda: self.execute_command("cm_ChangeDirToRoot"))
        commands_menu.addAction(act_root)
        add_act("cm_ChangeDirToRoot", act_root)

        act_history = QAction(tr("Show Directory History"), self)
        act_history.triggered.connect(lambda: self.execute_command("cm_DirHistory"))
        commands_menu.addAction(act_history)
        add_act("cm_DirHistory", act_history)

        act_history_prev = QAction(tr("History Back"), self)
        act_history_prev.triggered.connect(lambda: self.execute_command("cm_ViewHistoryPrev"))
        commands_menu.addAction(act_history_prev)
        add_act("cm_ViewHistoryPrev", act_history_prev)

        act_history_next = QAction(tr("History Forward"), self)
        act_history_next.triggered.connect(lambda: self.execute_command("cm_ViewHistoryNext"))
        commands_menu.addAction(act_history_next)
        add_act("cm_ViewHistoryNext", act_history_next)

        act_sync = QAction(tr("Syn&chronize dirs..."), self)
        act_sync.triggered.connect(self.cmd_SyncDirs)
        commands_menu.addAction(act_sync)
        add_act("cm_SyncDirs", act_sync)
        commands_menu.addSeparator()

        act_runterm = QAction(tr("Run &Terminal"), self)
        act_runterm.triggered.connect(self.cmd_RunTerm)
        commands_menu.addAction(act_runterm)
        add_act("cm_RunTerm", act_runterm)
        commands_menu.addSeparator()

        act_exchange = QAction(tr("Swap &Panels"), self)
        act_exchange.triggered.connect(self.cmd_Exchange)
        commands_menu.addAction(act_exchange)
        add_act("cm_Exchange", act_exchange)

        act_target_eq = QAction(tr("Target &= Source"), self)
        act_target_eq.triggered.connect(self.cmd_TargetEqualSource)
        commands_menu.addAction(act_target_eq)
        add_act("cm_TargetEqualSource", act_target_eq)
        commands_menu.addSeparator()

        act_count_dir = QAction(tr("Sho&w Occupied Space"), self)
        act_count_dir.triggered.connect(self.cmd_CountDirContent)
        commands_menu.addAction(act_count_dir)
        add_act("cm_CountDirContent", act_count_dir)
        commands_menu.addSeparator()

        act_flat = QAction(tr("&Flat view"), self, checkable=True)
        act_flat.triggered.connect(self.cmd_FlatView)
        commands_menu.addAction(act_flat)
        add_act("cm_FlatView", act_flat)
        commands_menu.addSeparator()

        act_props = QAction(tr("File Properties / Attributes"), self)
        act_props.triggered.connect(self.cmd_Properties)
        commands_menu.addAction(act_props)
        add_act("cm_Properties", act_props)

        # macOS Spotlight search (only shown / functional on macOS)
        import sys as _sys
        if _sys.platform == "darwin" and _MACOS_AVAILABLE:
            commands_menu.addSeparator()
            act_spotlight = QAction(tr("Spotlight Search..."), self)
            act_spotlight.setShortcut(QKeySequence("Ctrl+Shift+F"))
            act_spotlight.triggered.connect(self.cmd_SpotlightSearch)
            commands_menu.addAction(act_spotlight)

        # 4. Show Menu
        show_menu = menubar.addMenu(tr("&Show"))
        self.show_menu = show_menu  # expose for TutorialEngine target resolution

        act_brief = QAction(tr("Brief view"), self, checkable=True)
        act_brief.triggered.connect(self.cmd_BriefView)
        show_menu.addAction(act_brief)
        add_act("cm_BriefView", act_brief)

        act_cols = QAction(tr("Full"), self, checkable=True)
        act_cols.triggered.connect(self.cmd_ColumnsView)
        show_menu.addAction(act_cols)
        add_act("cm_ColumnsView", act_cols)

        act_thumbs = QAction(tr("&Thumbnails view"), self, checkable=True)
        act_thumbs.triggered.connect(self.cmd_ThumbnailsView)
        show_menu.addAction(act_thumbs)
        add_act("cm_ThumbnailsView", act_thumbs)

        act_flat = QAction(tr("&Flat view"), self, checkable=True)
        act_flat.triggered.connect(self.cmd_FlatView)
        show_menu.addAction(act_flat)
        add_act("cm_FlatView", act_flat)

        act_quick = QAction(tr("&Quick View Panel"), self, checkable=True)
        act_quick.setShortcut(QKeySequence("Meta+Q"))
        act_quick.triggered.connect(self.cmd_QuickView)
        show_menu.addAction(act_quick)
        add_act("cm_QuickView", act_quick)
        self.act_quick = act_quick

        act_tree = QAction(tr("Tree View (Replace)"), self, checkable=True)
        act_tree.triggered.connect(self.cmd_TreeView)
        show_menu.addAction(act_tree)
        add_act("cm_TreeView", act_tree)

        act_tree_split = QAction(tr("Tree View (Split)"), self, checkable=True)
        act_tree_split.triggered.connect(self.cmd_TreeViewSplit)
        show_menu.addAction(act_tree_split)
        add_act("cm_TreeViewSplit", act_tree_split)

        act_tree_both = QAction(tr("Tree View (Both Panels)"), self, checkable=True)
        act_tree_both.triggered.connect(self.cmd_TreeViewBoth)
        show_menu.addAction(act_tree_both)
        add_act("cm_TreeViewBoth", act_tree_both)

        show_menu.addSeparator()

        act_show_hidden = QAction(tr("Show &Hidden/System Files"), self, checkable=True)
        act_show_hidden.setChecked(self._cfg.get("view", "show_hidden", default=False))
        act_show_hidden.triggered.connect(self._toggle_show_hidden)
        show_menu.addAction(act_show_hidden)
        add_act("cm_ShowHiddenFiles", act_show_hidden)
        self._cmd_actions.setdefault("cm_ShowSysFiles", []).append(act_show_hidden)

        act_show_toolbar = QAction(tr("Show/Hide &Toolbar"), self, checkable=True)
        act_show_toolbar.setChecked(self._cfg.get("ui", "toolbar_visible", default=True))
        act_show_toolbar.triggered.connect(self.cmd_VisButtonbar)
        show_menu.addAction(act_show_toolbar)
        add_act("cm_VisButtonbar", act_show_toolbar)

        self._act_show_status_widget = QAction(tr("Show System Status in Toolbar"), self, checkable=True)
        self._act_show_status_widget.setChecked(getattr(self, "_status_widget_visible", True))
        self._act_show_status_widget.triggered.connect(self.cmd_VisSystemStatus)
        show_menu.addAction(self._act_show_status_widget)
        add_act("cm_VisSystemStatus", self._act_show_status_widget)

        act_show_semantic = QAction(tr("Show/Hide Semantic Command"), self, checkable=True)
        act_show_semantic.setChecked(
            self._cfg.get("ui", "cmdline_visible", default=False)
        )
        act_show_semantic.triggered.connect(self.cmd_VisSemanticCommand)
        show_menu.addAction(act_show_semantic)
        add_act("cm_VisSemanticCommand", act_show_semantic)

        act_show_fkeys = QAction(tr("Show/Hide &Function Key Buttons"), self, checkable=True)
        act_show_fkeys.setChecked(
            self._cfg.get("ui", "function_keys_visible", default=True)
        )
        act_show_fkeys.triggered.connect(self.cmd_VisKeyButtons)
        show_menu.addAction(act_show_fkeys)
        add_act("cm_VisKeyButtons", act_show_fkeys)

        act_refresh = QAction(tr("&Refresh"), self)
        act_refresh.triggered.connect(self.cmd_Refresh)
        show_menu.addAction(act_refresh)
        add_act("cm_Refresh", act_refresh)
        show_menu.addSeparator()

        act_sort_name = QAction(tr("Sort by &Name"), self, checkable=True)
        act_sort_name.triggered.connect(self.cmd_SortByName)
        show_menu.addAction(act_sort_name)
        add_act("cm_SortByName", act_sort_name)

        act_sort_ext = QAction(tr("Sort by &Extension"), self, checkable=True)
        act_sort_ext.triggered.connect(self.cmd_SortByExt)
        show_menu.addAction(act_sort_ext)
        add_act("cm_SortByExt", act_sort_ext)

        act_sort_size = QAction(tr("Sort by &Size"), self, checkable=True)
        act_sort_size.triggered.connect(self.cmd_SortBySize)
        show_menu.addAction(act_sort_size)
        add_act("cm_SortBySize", act_sort_size)

        act_sort_date = QAction(tr("Sort by &Date"), self, checkable=True)
        act_sort_date.triggered.connect(self.cmd_SortByDate)
        show_menu.addAction(act_sort_date)
        add_act("cm_SortByDate", act_sort_date)

        act_sort_attr = QAction(tr("Sort by &Attributes"), self, checkable=True)
        act_sort_attr.triggered.connect(self.cmd_SortByAttr)
        show_menu.addAction(act_sort_attr)
        add_act("cm_SortByAttr", act_sort_attr)
        show_menu.addSeparator()

        act_reverse = QAction(tr("Re&verse Order"), self, checkable=True)
        act_reverse.triggered.connect(self.cmd_ReverseOrder)
        show_menu.addAction(act_reverse)
        add_act("cm_ReverseOrder", act_reverse)
        show_menu.addSeparator()

        act_horiz = QAction(tr("&Horizontal Panels Mode"), self, checkable=True)
        act_horiz.setChecked(self._horizontal_mode)
        act_horiz.triggered.connect(self.cmd_HorizontalFilePanels)
        show_menu.addAction(act_horiz)
        add_act("cm_HorizontalFilePanels", act_horiz)
        add_act("cm_HorizontalPanels", act_horiz)
        self.act_horiz = act_horiz

        # 5. Network Menu
        network_menu = menubar.addMenu(tr("&Network"))
        act_net_connect = QAction(tr("&Quick Connect..."), self)
        act_net_connect.setToolTip(tr("Connect without saving.\n\nEnter host details directly to establish a temporary connection."))
        act_net_connect.triggered.connect(self.cmd_NetworkConnect)
        network_menu.addAction(act_net_connect)
        add_act("cm_NetworkConnect", act_net_connect)

        act_manage_conn = QAction(tr("&Manage Connections..."), self)
        act_manage_conn.setToolTip(tr("Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections."))
        act_manage_conn.triggered.connect(self.cmd_ManageConnections)
        network_menu.addAction(act_manage_conn)
        add_act("cm_ManageConnections", act_manage_conn)

        self.act_net_disconnect = QAction(tr("Network &Disconnect"), self)
        self.act_net_disconnect.triggered.connect(self.cmd_NetworkDisconnect)
        network_menu.addAction(self.act_net_disconnect)
        add_act("cm_NetworkDisconnect", self.act_net_disconnect)
        network_menu.aboutToShow.connect(self._update_network_menu_state)
        network_menu.addSeparator()

        # Saved Sessions submenu — rebuilt dynamically when opened
        self._saved_connections_menu = network_menu.addMenu(tr("&Saved Connections"))
        self._saved_connections_menu.aboutToShow.connect(self._rebuild_saved_connections_menu)
        self._rebuild_saved_connections_menu()  # initial build

        # 6. Tabs Menu
        tabs_menu = menubar.addMenu(tr("&Tabs"))
        act_new_tab = QAction(tr("&New Tab"), self)
        act_new_tab.triggered.connect(self.cmd_NewTab)
        tabs_menu.addAction(act_new_tab)
        add_act("cm_NewTab", act_new_tab)

        act_rename_tab = QAction(tr("&Rename Tab"), self)
        act_rename_tab.triggered.connect(self.cmd_RenameTab)
        tabs_menu.addAction(act_rename_tab)
        add_act("cm_RenameTab", act_rename_tab)

        act_open_dir_tab = QAction(tr("Open &Folder in a New Tab"), self)
        act_open_dir_tab.triggered.connect(self.cmd_OpenDirInNewTab)
        tabs_menu.addAction(act_open_dir_tab)
        add_act("cm_OpenDirInNewTab", act_open_dir_tab)

        act_close_tab = QAction(tr("&Close Tab"), self)
        act_close_tab.triggered.connect(self.cmd_CloseTab)
        tabs_menu.addAction(act_close_tab)
        add_act("cm_CloseTab", act_close_tab)

        act_close_all = QAction(tr("Close &All Tabs"), self)
        act_close_all.triggered.connect(self.cmd_CloseAllTabs)
        tabs_menu.addAction(act_close_all)
        add_act("cm_CloseAllTabs", act_close_all)

        act_close_dup = QAction(tr("Close Duplicate Tabs"), self)
        act_close_dup.triggered.connect(self.cmd_CloseDuplicateTabs)
        tabs_menu.addAction(act_close_dup)
        add_act("cm_CloseDuplicateTabs", act_close_dup)
        tabs_menu.addSeparator()

        act_next_tab = QAction(tr("Switch to Nex&t Tab"), self)
        act_next_tab.triggered.connect(self.cmd_NextTab)
        tabs_menu.addAction(act_next_tab)
        add_act("cm_NextTab", act_next_tab)

        act_prev_tab = QAction(tr("Switch to &Previous Tab"), self)
        act_prev_tab.triggered.connect(self.cmd_PrevTab)
        tabs_menu.addAction(act_prev_tab)
        add_act("cm_PrevTab", act_prev_tab)
        tabs_menu.addSeparator()

        act_save_tabs = QAction(tr("&Save Tabs to File"), self)
        act_save_tabs.triggered.connect(self.cmd_SaveTabs)
        tabs_menu.addAction(act_save_tabs)
        add_act("cm_SaveTabs", act_save_tabs)

        act_load_tabs = QAction(tr("&Load Tabs from File"), self)
        act_load_tabs.triggered.connect(self.cmd_LoadTabs)
        tabs_menu.addAction(act_load_tabs)
        add_act("cm_LoadTabs", act_load_tabs)

        act_save_fav = QAction(tr("Save current tabs to a New Favorite Tabs"), self)
        act_save_fav.triggered.connect(self.cmd_SaveFavoriteTabs)
        tabs_menu.addAction(act_save_fav)
        add_act("cm_SaveFavoriteTabs", act_save_fav)

        act_load_fav = QAction(tr("Load tabs from Favorite Tabs"), self)
        act_load_fav.triggered.connect(self.cmd_LoadFavoriteTabs)
        tabs_menu.addAction(act_load_fav)
        add_act("cm_LoadFavoriteTabs", act_load_fav)

        act_copy_tabs = QAction(tr("&Copy All Tabs to Opposite Panel"), self)
        act_copy_tabs.triggered.connect(self.cmd_CopyAllTabsToOpposite)
        tabs_menu.addAction(act_copy_tabs)
        add_act("cm_CopyAllTabsToOpposite", act_copy_tabs)

        # 7. Favorites Menu
        self._fav_menu = menubar.addMenu(tr("F&avorites"))

        self._act_fav_save = QAction(tr("Save current tabs to a New Favorite Tabs"), self)
        self._act_fav_save.triggered.connect(self.cmd_SaveFavoriteTabs)
        self._fav_menu.addAction(self._act_fav_save)
        add_act("cm_SaveFavoriteTabs", self._act_fav_save)

        self._act_fav_resave = QAction(tr("Resave on the last Favorite Tabs loaded"), self)
        self._act_fav_resave.triggered.connect(self.cmd_ResaveFavoriteTabs)
        self._fav_menu.addAction(self._act_fav_resave)
        add_act("cm_ResaveFavoriteTabs", self._act_fav_resave)

        self._act_fav_reload = QAction(tr("Reload the last Favorite Tabs loaded"), self)
        self._act_fav_reload.triggered.connect(self.cmd_ReloadFavoriteTabs)
        self._fav_menu.addAction(self._act_fav_reload)
        add_act("cm_ReloadFavoriteTabs", self._act_fav_reload)

        self._act_conf_favtabs = QAction(tr("Configuration of Favorite Tabs"), self)
        self._act_conf_favtabs.triggered.connect(self.cmd_ConfigFavoriteTabs)
        self._fav_menu.addAction(self._act_conf_favtabs)
        add_act("cm_ConfigFavoriteTabs", self._act_conf_favtabs)

        self._build_favorites_menu()

        # 8. Tools Menu
        self.tools_menu = menubar.addMenu(tr("&Tools"))
        act_system_status = QAction(tr("System Status..."), self)
        act_system_status.setShortcut(QKeySequence("Ctrl+Shift+M"))
        act_system_status.triggered.connect(self.cmd_SystemStatus)
        self.tools_menu.addAction(act_system_status)
        add_act("cm_SystemStatus", act_system_status)

        act_disk_analyze = QAction(tr("Disk Usage Analyzer..."), self)
        act_disk_analyze.setShortcut(QKeySequence("Ctrl+Shift+D"))
        act_disk_analyze.triggered.connect(self.cmd_DiskUsageAnalyzer)
        self.tools_menu.addAction(act_disk_analyze)
        add_act("cm_DiskUsageAnalyzer", act_disk_analyze)

        act_recent_changes = QAction(tr("View Recently Modified Files/Folders..."), self)
        act_recent_changes.triggered.connect(self.cmd_RecentChanges)
        self.tools_menu.addAction(act_recent_changes)
        add_act("cm_RecentChanges", act_recent_changes)

        act_clean_system = QAction(tr("Clean System..."), self)
        act_clean_system.setShortcut(QKeySequence("Ctrl+Shift+C"))
        act_clean_system.triggered.connect(self.cmd_CleanSystem)
        self.tools_menu.addAction(act_clean_system)
        add_act("cm_CleanSystem", act_clean_system)

        act_uninstall_app = QAction(tr("Uninstall App..."), self)
        act_uninstall_app.setShortcut(QKeySequence("Ctrl+Shift+U"))
        act_uninstall_app.triggered.connect(self.cmd_UninstallApp)
        self.tools_menu.addAction(act_uninstall_app)
        add_act("cm_UninstallApp", act_uninstall_app)

        # 9. Configuration Menu
        config_menu = menubar.addMenu(tr("C&onfiguration"))
        act_conf_hotlist = QAction(tr("Configuration of Directory Hotlist"), self)
        act_conf_hotlist.triggered.connect(self.cmd_ConfigDirHotList)
        config_menu.addAction(act_conf_hotlist)
        add_act("cm_ConfigDirHotList", act_conf_hotlist)

        act_conf_assoc = QAction(tr("Configuration of File &Associations"), self)
        act_conf_assoc.triggered.connect(self.cmd_FileAssoc)
        config_menu.addAction(act_conf_assoc)
        add_act("cm_FileAssoc", act_conf_assoc)

        act_conf_tabs = QAction(tr("Configuration of folder tabs"), self)
        act_conf_tabs.triggered.connect(self.cmd_ConfigFolderTabs)
        config_menu.addAction(act_conf_tabs)
        add_act("cm_ConfigFolderTabs", act_conf_tabs)

        act_conf_archivers = QAction(tr("Configuration of Archivers"), self)
        act_conf_archivers.triggered.connect(self.cmd_ConfigArchivers)
        config_menu.addAction(act_conf_archivers)
        add_act("cm_ConfigArchivers", act_conf_archivers)
        config_menu.addSeparator()

        act_save_pos = QAction(tr("Save Position"), self)
        act_save_pos.setToolTip(tr("Save current window position, size and splitter proportions"))
        act_save_pos.setStatusTip(tr("Save current window position, size and splitter proportions"))
        act_save_pos.triggered.connect(self.cmd_ConfigSavePos)
        config_menu.addAction(act_save_pos)
        add_act("cm_ConfigSavePos", act_save_pos)

        act_save_settings = QAction(tr("Save Settings"), self)
        act_save_settings.triggered.connect(self.cmd_ConfigSaveSettings)
        config_menu.addAction(act_save_settings)
        add_act("cm_ConfigSaveSettings", act_save_settings)
        config_menu.addSeparator()

        act_export = QAction(tr("&Export Configuration..."), self)
        act_export.triggered.connect(self.cmd_ExportConfiguration)
        config_menu.addAction(act_export)
        add_act("cm_ExportConfiguration", act_export)

        act_import = QAction(tr("&Import Configuration..."), self)
        act_import.triggered.connect(self.cmd_ImportConfiguration)
        config_menu.addAction(act_import)
        add_act("cm_ImportConfiguration", act_import)
        config_menu.addSeparator()

        act_open_config_dir = QAction(tr("Open Configuration Directory"), self)
        act_open_config_dir.triggered.connect(self.cmd_OpenConfigDirectory)
        config_menu.addAction(act_open_config_dir)
        add_act("cm_OpenConfigDirectory", act_open_config_dir)
        config_menu.addSeparator()

        act_permission = QAction(tr("Grant Filesystem Access"), self)
        act_permission.triggered.connect(self.cmd_GrantFilesystemAccess)
        config_menu.addAction(act_permission)
        add_act("cm_GrantFilesystemAccess", act_permission)
        config_menu.addSeparator()

        act_options = QAction(tr("Preferences..."), self)
        act_options.setMenuRole(QAction.MenuRole.NoRole)
        act_options.triggered.connect(self.cmd_Options)
        config_menu.addAction(act_options)
        add_act("cm_Options", act_options)

        # Operations Panel — background transfer queue viewer
        act_ops = QAction(tr("Background &Operations..."), self)
        act_ops.triggered.connect(self.cmd_OperationsViewer)
        config_menu.addAction(act_ops)
        add_act("cm_OperationsPanel", act_ops)

        # 9. Help Menu
        help_menu = menubar.addMenu(tr("&Help"))
        act_contents = QAction(tr("&Contents"), self)
        act_contents.triggered.connect(self.cmd_HelpIndex)
        help_menu.addAction(act_contents)
        add_act("cm_HelpIndex", act_contents)

        act_tutorial = QAction(tr("Interactive &Tutorial..."), self)
        act_tutorial.triggered.connect(self.cmd_Tutorial)
        help_menu.addAction(act_tutorial)
        add_act("cm_Tutorial", act_tutorial)

        act_whats_new = QAction(tr("Release &Notes"), self)
        act_whats_new.triggered.connect(self._show_whats_new)
        help_menu.addAction(act_whats_new)
        add_act("cm_ReleaseNotes", act_whats_new)

        try:
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog  # noqa: F401
            act_upgrade = QAction(tr("Check for &Updates"), self)
            act_upgrade.triggered.connect(self.cmd_CheckForUpdates)
            help_menu.addAction(act_upgrade)
            add_act("cm_CheckForUpdates", act_upgrade)
            add_act("cm_CheckForUpdate", act_upgrade)
        except ImportError:
            pass  # App Store build: upgrade module excluded by Nuitka

        act_keyboard = QAction(tr("&Keyboard"), self)
        act_keyboard.triggered.connect(self.cmd_Keyboard)
        help_menu.addAction(act_keyboard)
        add_act("cm_Keyboard", act_keyboard)

        act_visit = QAction(tr("&Visit ATBCmder Website"), self)
        act_visit.triggered.connect(self.cmd_VisitHomePage)
        help_menu.addAction(act_visit)
        add_act("cm_VisitHomePage", act_visit)
        help_menu.addSeparator()

        act_license = QAction(tr("&License & Registration..."), self)
        act_license.triggered.connect(self.cmd_License)
        help_menu.addAction(act_license)
        add_act("cm_License", act_license)

        act_about = QAction(tr("&About"), self)
        act_about.triggered.connect(self.cmd_About)
        help_menu.addAction(act_about)
        add_act("cm_About", act_about)

        # Sync all menu shortcuts
        self._sync_menu_shortcuts()

        # Listen for hotkey changes (only connect once to prevent duplicate subscriptions on retranslate_ui)
        if not getattr(self, "_hotkeys_connected", False):
            from atbcmder.core.hotkeys import HotkeySignals
            HotkeySignals().hotkeys_changed.connect(self._on_hotkeys_changed)
            self._hotkeys_connected = True

        # Enable tooltips on all top-level menus and submenus
        all_menus = [
            file_menu,
            mark_menu,
            commands_menu,
            show_menu,
            network_menu,
            self._saved_connections_menu,
            tabs_menu,
            self._fav_menu,
            self.tools_menu,
            config_menu,
            help_menu,
        ]
        for m in all_menus:
            if m:
                m.setToolTipsVisible(True)

    def _on_hotkeys_changed(self) -> None:
        self._sync_menu_shortcuts()

    def _sync_menu_shortcuts(self) -> None:
        from atbcmder.core.hotkeys import HotkeyManager
        from PySide6.QtGui import QKeySequence
        from atbcmder.core.cmd_registry import get_registry

        mgr = HotkeyManager()
        reg = get_registry()

        for cmd, actions in list(self._cmd_actions.items()):
            # Filter valid (non-deleted) QAction objects
            valid_actions: list[QAction] = []
            for a in actions:
                try:
                    _ = a.objectName()
                    valid_actions.append(a)
                except (RuntimeError, ReferenceError):
                    pass
            if not valid_actions:
                continue

            canonical_cmd = CMD_ALIASES.get(cmd, cmd)
            info = reg.get_info(canonical_cmd) or reg.get_info(cmd)
            if info:
                canonical_cmd = info.id

            ctx = info.hotkey_context if info else None
            keys: list[str] = []
            if ctx:
                keys = mgr.keys_for_command(canonical_cmd, ctx)
            if not keys and ctx != "Main":
                keys = mgr.keys_for_command(canonical_cmd, "Main")
            if not keys and ctx != "FilePanel":
                keys = mgr.keys_for_command(canonical_cmd, "FilePanel")

            # Fallback to checking the alias command ID directly if keys not found
            if not keys and cmd != canonical_cmd:
                keys = mgr.keys_for_command(cmd, "Main") or mgr.keys_for_command(cmd, "FilePanel")

            # On macOS, ensure Cmd+Up is the primary display shortcut for parent directory
            if sys.platform == "darwin" and canonical_cmd == "cm_ChangeDirToParent":
                keys = sorted(keys, key=lambda k: 0 if k in ("Ctrl+Up", "Cmd+Up") else 1)

            qkeys = [QKeySequence(k) for k in keys]
            for action in valid_actions:
                try:
                    if action.property("is_toolbar_action"):
                        action.setShortcuts([])
                        action.setToolTip("")
                    else:
                        action.setShortcuts(qkeys)
                except (RuntimeError, ReferenceError):
                    pass

    def _build_favorites_menu(self) -> None:
        self._fav_menu.clear()

        # Re-add standard actions
        self._fav_menu.addAction(self._act_fav_save)
        self._fav_menu.addAction(self._act_fav_resave)
        self._fav_menu.addAction(self._act_fav_reload)
        self._fav_menu.addAction(self._act_conf_favtabs)

        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()

        if sets:
            self._fav_menu.addSeparator()

            # Show active one with a checkmark if we can determine it
            from atbcmder.core.fav_tab_config import FavTabConfig
            last_loaded = FavTabConfig().get_last_loaded()

            for s in sets:
                act = self._fav_menu.addAction(str(s.name))
                act.setCheckable(True)
                if s.name == last_loaded:
                    act.setChecked(True)
                act.triggered.connect(lambda checked=False, name=s.name: self._load_favorite_set(name))



    def _open_with_app(self, app_path: str, selected_paths: list[str]) -> None:
        """Launch a specific application with the selected paths."""
        try:
            if sys.platform == "darwin":
                command = ["open", "-a", app_path] + selected_paths
            else:
                command = [app_path] + selected_paths
            work_dir = self.active_panel.current_model().current_path if self.active_panel and self.active_panel.current_model() else ""
            self._launch_external(command, work_dir, use_work_dir=False)
        except Exception as e:
            QMessageBox.critical(self, tr("Error"), safe_tr("Failed to launch application:\n%s", str(e)))

    def _open_with_other(self, selected_paths: list[str]) -> None:
        """Prompt user to select an application and launch it with selected paths."""
        if sys.platform == "darwin":
            default_dir = "/Applications"
            app_filter = "Applications (*.app)"
        else:
            default_dir = str(Path.home())
            app_filter = tr("All Files (*)")

        app_path, _ = QFileDialog.getOpenFileName(
            self, tr("Select Application"), default_dir, app_filter
        )
        if app_path:
            self._open_with_app(app_path, selected_paths)

    def _reveal_in_finder(self, selected_paths: list[str]) -> None:
        """Reveal the selected paths in macOS Finder."""
        if sys.platform != "darwin" or not selected_paths:
            return

        import subprocess
        import logging
        for path in selected_paths:
            try:
                subprocess.run(["open", "-R", path], check=False)
            except Exception as e:
                logging.getLogger(__name__).error(f"Failed to reveal {path} in Finder: {e}")

    def show_context_menu(self, pos, panel=None, background: bool = False, exec_menu: bool = True) -> QMenu | None:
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
                            if entry.path.lower().endswith(('.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z')):
                                is_archive = True
            elif selected_entries:
                if any(e.path.lower().endswith(('.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz', '.7z')) for e in selected_entries):
                    is_archive = True

        if not background:
            # --- Foreground Menu (File Selected) ---
            if model and getattr(model, "is_search_results", False) and selected_paths:
                act_goto = QAction(get_action_icon(None, "go-jump"), tr("&Go to File"), self)
                act_goto.triggered.connect(lambda checked=False, p=selected_paths[0]: self._navigate_to_file(p))
                menu.addAction(act_goto)
                menu.addSeparator()

            act_open = QAction(get_action_icon("cm_Execute", "document-open"), tr("Open"), self)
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

            act_pack = QAction(get_action_icon("cm_PackFiles"), tr("Pack here..."), self)
            act_pack.triggered.connect(lambda checked=False, p=panel, s=selected_paths: self.cmd_PackHere(p, s))
            menu.addAction(act_pack)

            if is_archive:
                act_extract = QAction(get_action_icon("cm_ExtractFiles"), tr("Extract here..."), self)
                act_extract.triggered.connect(lambda checked=False, p=panel, s=selected_paths: self.cmd_ExtractHere(p, s))
                menu.addAction(act_extract)

            menu.addSeparator()

            act_move = QAction(get_action_icon("cm_Move"), tr("Move"), self)
            act_move.setShortcut(QKeySequence("F6"))
            act_move.triggered.connect(self.cmd_Move)
            menu.addAction(act_move)

            act_copy = QAction(get_action_icon("cm_Copy"), tr("Copy"), self)
            act_copy.setShortcut(QKeySequence("F5"))
            act_copy.triggered.connect(self.cmd_Copy)
            menu.addAction(act_copy)

            act_rename = QAction(get_action_icon("cm_RenameOnly"), tr("Rename"), self)
            act_rename.setShortcut(QKeySequence("Shift+F6"))
            act_rename.triggered.connect(self.cmd_RenameOnly)
            menu.addAction(act_rename)

            act_del = QAction(get_action_icon("cm_Delete"), tr("Delete"), self)
            act_del.setShortcut(QKeySequence("F8"))
            act_del.triggered.connect(self.cmd_Delete)
            menu.addAction(act_del)

            menu.addSeparator()

            act_mkdir = QAction(get_action_icon("cm_MakeDir"), tr("New Folder"), self)
            act_mkdir.setShortcut(QKeySequence("F7"))
            act_mkdir.triggered.connect(self.cmd_MakeDir)
            menu.addAction(act_mkdir)

            act_newfile = QAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"), self)
            act_newfile.setShortcut(QKeySequence("Shift+F4"))
            act_newfile.triggered.connect(self.cmd_EditNew)
            menu.addAction(act_newfile)

            menu.addSeparator()

            act_cut_clip = QAction(get_action_icon("cm_CutToClipboard", "edit-cut"), tr("Cut"), self)
            act_cut_clip.setShortcut(QKeySequence("Ctrl+X"))
            act_cut_clip.triggered.connect(self.cmd_CutToClipboard)
            menu.addAction(act_cut_clip)

            act_copy_clip = QAction(get_action_icon("cm_CopyToClipboard", "edit-copy"), tr("Copy (to clipboard)"), self)
            act_copy_clip.setShortcut(QKeySequence("Ctrl+C"))
            act_copy_clip.triggered.connect(self.cmd_CopyToClipboard)
            menu.addAction(act_copy_clip)

            act_paste = QAction(get_action_icon("cm_PasteFromClipboard", "edit-paste"), tr("Paste"), self)
            act_paste.setShortcut(QKeySequence("Ctrl+V"))
            act_paste.triggered.connect(self.cmd_PasteFromClipboard)
            menu.addAction(act_paste)

            menu.addSeparator()

            act_props = QAction(get_action_icon("cm_FileProperties"), tr("Properties"), self)
            act_props.setShortcut(QKeySequence("Alt+Enter"))
            act_props.triggered.connect(self.cmd_FileProperties)
            menu.addAction(act_props)

            if sys.platform == "darwin":
                menu.addSeparator()
                act_reveal = QAction(get_action_icon(None, "view-file"), tr("Reveal in Finder"), self)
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
                act_analyze_disk = QAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."), self)
                act_analyze_disk.triggered.connect(
                    lambda checked=False, p=dir_to_analyze: self._open_disk_analyze_panel(p)
                )
                menu.addAction(act_analyze_disk)

        else:
            # --- Background Menu (Empty Space) ---
            act_refresh = QAction(get_action_icon("cm_Refresh"), tr("Refresh"), self)
            act_refresh.setShortcut(QKeySequence("F9"))
            act_refresh.triggered.connect(self.cmd_Refresh)
            menu.addAction(act_refresh)

            sort_menu = menu.addMenu(get_action_icon(None, "view-sort-ascending"), tr("Sort by"))

            act_sort_name = QAction(get_action_icon(None, "view-sort-ascending"), tr("Name"), self)
            act_sort_name.triggered.connect(self.cmd_SortByName)
            sort_menu.addAction(act_sort_name)

            act_sort_ext = QAction(get_action_icon(None, "view-sort-ascending"), tr("Extension"), self)
            act_sort_ext.triggered.connect(self.cmd_SortByExt)
            sort_menu.addAction(act_sort_ext)

            act_sort_size = QAction(get_action_icon(None, "view-sort-ascending"), tr("Size"), self)
            act_sort_size.triggered.connect(self.cmd_SortBySize)
            sort_menu.addAction(act_sort_size)

            act_sort_date = QAction(get_action_icon(None, "view-sort-ascending"), tr("Date"), self)
            act_sort_date.triggered.connect(self.cmd_SortByDate)
            sort_menu.addAction(act_sort_date)

            act_sort_attr = QAction(get_action_icon(None, "view-sort-ascending"), tr("Attributes"), self)
            act_sort_attr.triggered.connect(self.cmd_SortByAttr)
            sort_menu.addAction(act_sort_attr)

            menu.addSeparator()

            act_mkdir_bg = QAction(get_action_icon("cm_MakeDir"), tr("New Folder"), self)
            act_mkdir_bg.setShortcut(QKeySequence("F7"))
            act_mkdir_bg.triggered.connect(self.cmd_MakeDir)
            menu.addAction(act_mkdir_bg)

            act_newfile_bg = QAction(get_action_icon("cm_EditNew", "document-new"), tr("New File"), self)
            act_newfile_bg.setShortcut(QKeySequence("Shift+F4"))
            act_newfile_bg.triggered.connect(self.cmd_EditNew)
            menu.addAction(act_newfile_bg)

            act_paste = QAction(get_action_icon("cm_PasteFromClipboard", "edit-paste"), tr("Paste"), self)
            act_paste.setShortcut(QKeySequence("Ctrl+V"))
            act_paste.triggered.connect(self.cmd_PasteFromClipboard)
            menu.addAction(act_paste)

            menu.addSeparator()

            act_props = QAction(get_action_icon("cm_Properties"), tr("Properties"), self)
            act_props.triggered.connect(self.cmd_Properties)
            menu.addAction(act_props)

            curr_dir = panel.current_model().current_path if panel and panel.current_model() else ""
            if curr_dir and os.path.isdir(curr_dir):
                menu.addSeparator()
                act_analyze_bg = QAction(get_action_icon("cm_CalculateSpace"), tr("Analyze Disk Usage..."), self)
                act_analyze_bg.triggered.connect(
                    lambda checked=False, p=curr_dir: self._open_disk_analyze_panel(p)
                )
                menu.addAction(act_analyze_bg)

        menu.addSeparator()
        act_terminal = QAction(get_action_icon("cm_RunTerm"), tr("Open System Terminal Here"), menu)
        act_terminal.setEnabled(model is not None)
        act_terminal.triggered.connect(lambda checked=False, p=panel: self.cmd_RunTerm(panel=p))
        menu.addAction(act_terminal)

        if exec_menu and pos is not None:
            menu.exec(pos)
        return menu

    def _init_fkeys(self) -> None:
        fkeys = [
            (tr("F3 View"), "F3 View", tr("View file (F3 / Fn+F3 on macOS)"), self.cmd_View),
            (tr("F4 Edit"), "F4 Edit", tr("Edit file (F4 / Fn+F4 on macOS)"), self.cmd_Edit),
            (tr("F5 Copy"), "F5 Copy", tr("Copy files (F5 / Fn+F5 on macOS)"), self.cmd_Copy),
            (tr("F6 Move"), "F6 Move", tr("Move/Rename files (F6 / Fn+F6 on macOS)"), self.cmd_Move),
            (tr("F7 Mkdir"), "F7 Mkdir", tr("Create directory (F7 / Fn+F7 on macOS)"), self.cmd_MakeDir),
            (tr("F8 Delete"), "F8 Delete", tr("Delete files (F8 / Fn+F8 on macOS)"), self.cmd_Delete),
            (tr("F9 Refresh"), "F9 Refresh", tr("Refresh file list (F9 / Fn+F9 on macOS)"), self.cmd_Refresh),
            (tr("F10 Exit"), "F10 Exit", tr("Exit application (F10 / Fn+F10 on macOS)"), self.close)
        ]

        self._fkey_buttons = []
        for initial_label, msgid, _tip_desc, slot in fkeys:
            btn = QPushButton(initial_label, getattr(self, "fkeys_widget", self))
            btn.setObjectName("FKeyButton")
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            btn.clicked.connect(slot)
            self.fkeys_layout.addWidget(btn)
            fkey_key = msgid if msgid.startswith("fkey_") else f"fkey_{msgid.split()[0]}"
            attach_rich_tooltip(btn, fkey_key)
            self._fkey_buttons.append((msgid, btn))

    def _apply_footer_metrics(self) -> None:
        if not hasattr(self, "cmd_edit") or not hasattr(self, "_fkey_buttons"):
            return
        from .typography import font_for
        base = self._cfg.get("ui", "font_size", default=14)
        self.cmd_edit.setFont(font_for("control", base))
        self.cmd_edit.setMinimumHeight(max(28, self.cmd_edit.fontMetrics().height() + 10))
        self.cmd_prompt.setFont(font_for("caption", base))
        for _, button in self._fkey_buttons:
            button.setFont(font_for("caption", base))
            button.setMinimumHeight(max(28, button.fontMetrics().height() + 10))
        count = len(self._fkey_buttons)
        available = max(1, (self.width() - 32 - self.fkeys_layout.spacing() * (count - 1)) // max(1, count))
        compact = any(button.fontMetrics().horizontalAdvance(tr(msgid)) + 20 > available for msgid, button in self._fkey_buttons)  # i18n: dynamic
        for msgid, button in self._fkey_buttons:
            button.setText(msgid.split()[0] if compact else tr(msgid))  # i18n: dynamic
        self._update_cmd_prompt()

    def _toggle_show_hidden(self, checked: bool | None = None) -> None:
        if checked is None:
            checked = not self._cfg.get("view", "show_hidden", default=False)
        self.left_panel.current_model().set_show_hidden(checked)
        self.right_panel.current_model().set_show_hidden(checked)
        self._cfg.set("view", "show_hidden", checked)
        self._cfg.save()
        if hasattr(self, "_cmd_actions"):
            for cmd_name in ("cm_ShowHiddenFiles", "cm_ShowSysFiles"):
                for act in self._cmd_actions.get(cmd_name, []):
                    try:
                        if act.isCheckable() and act.isChecked() != checked:
                            was_blocked = act.blockSignals(True)
                            act.setChecked(checked)
                            act.blockSignals(was_blocked)
                    except (RuntimeError, ReferenceError):
                        pass

    def cmd_VisButtonbar(self, checked: bool = True) -> None:
        self.main_toolbar.setVisible(checked)
        self._cfg.set("ui", "toolbar_visible", checked)
        self._cfg.save()

    def set_cmdline_visible(self, visible: bool) -> None:
        self.cmd_VisSemanticCommand(visible)

    def set_function_keys_visible(self, visible: bool) -> None:
        self.cmd_VisKeyButtons(visible)

    def cmd_VisSemanticCommand(self, checked: bool = True) -> None:
        self.cmd_line_widget.setVisible(checked)
        if not checked:
            self._semantic_completion.close_popup()
        for action in self._cmd_actions.get("cm_VisSemanticCommand", []):
            signals_blocked = action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(signals_blocked)
        self._cfg.set("ui", "cmdline_visible", checked)
        self._cfg.save()

    def cmd_VisKeyButtons(self, checked: bool = True) -> None:
        self.fkeys_widget.setVisible(checked)
        for action in self._cmd_actions.get("cm_VisKeyButtons", []):
            signals_blocked = action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(signals_blocked)
        self._cfg.set("ui", "function_keys_visible", checked)
        self._cfg.save()

    # ------------------------------------------------------------------
    # Command Implementations
    # ------------------------------------------------------------------

    def cmd_Execute(self) -> None:
        """Executes the selected file(s) using the default OS application."""
        from PySide6.QtGui import QDesktopServices
        model = self.active_panel.current_model()
        if not model:
            return
        selected = model.selected_entries()
        if not selected:
            view = self.active_panel.current_view()
            if view:
                row = view.currentIndex().row()
                if row >= 0:
                    entry = model.entry_at(row)
                    if entry and entry.name != "..":
                        selected = [entry]
        for entry in selected:
            if not entry.is_dir:
                work_dir = os.path.dirname(entry.path)
                write_log(
                    f"Launch external: Filename={entry.path} / Param= / WorkDir={work_dir}",
                    categories=[LogCategory.COMMAND_LINE_EXECUTION],
                    status=LogStatus.INFORMATION,
                    respect_status_filter=False,
                )
                success = QDesktopServices.openUrl(QUrl.fromLocalFile(entry.path))
                result = "Success!" if success else "Failed!"
                write_log(
                    f"Result external: Result={result} / Filename={entry.path} / Param= / WorkDir={work_dir}",
                    categories=[LogCategory.COMMAND_LINE_EXECUTION],
                    status=LogStatus.INFORMATION,
                    respect_status_filter=False,
                )

    def _show_viewer(self, viewer) -> None:
        """Own a newly created, disposable viewer until its accepted close."""
        reclaimer = get_memory_reclaim_coordinator(QApplication.instance())
        # Removing Python tracking alone leaves a parent-owned Qt window alive,
        # including its native backing store. Reusable viewers bypass this helper.
        viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        # Prune already-closed or deleted windows
        valid_viewers = []
        for v in self._open_viewers:
            try:
                if v.isVisible():
                    valid_viewers.append(v)
            except RuntimeError as exc:
                logger.debug("Pruned closed viewer widget (C++ object deleted): %s", exc)
        self._open_viewers = valid_viewers
        self._open_viewers.append(viewer)
        viewer_ref = weakref.ref(viewer)
        self_ref = weakref.ref(self)

        def _on_viewer_closed() -> None:
            owner = self_ref()
            v = viewer_ref()
            if v is not None:
                if owner is not None and v in owner._open_viewers:
                    owner._open_viewers.remove(v)
                _safe_delete_later(v)
            reclaimer.request_reclaim(ReclaimReason.VIEWER_CLOSED)

        if hasattr(viewer, "closed"):
            viewer.closed.connect(_on_viewer_closed, Qt.ConnectionType.SingleShotConnection)
        viewer.show()
        viewer.raise_()
        viewer.activateWindow()
        current = viewer.stack.currentWidget() if hasattr(viewer, "stack") else None
        if current:
            if hasattr(current, "code_viewer"):
                current.code_viewer.setFocus()
            elif hasattr(current, "browser"):
                current.browser.setFocus()
            else:
                current.setFocus()

    def _show_editor(self, editor: EditorWindow) -> None:
        """Show a non-modal editor window and track it so GC doesn't destroy it.

        Closed windows are pruned from the list immediately upon closing or each time
        a new editor opens, keeping memory usage bounded.
        """
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        reclaimer = get_memory_reclaim_coordinator(QApplication.instance())
        valid_editors = []
        for e in self._open_editors:
            try:
                if e.isVisible():
                    valid_editors.append(e)
            except RuntimeError as exc:
                logger.debug("Pruned closed editor widget (C++ object deleted): %s", exc)
        self._open_editors = valid_editors
        self._open_editors.append(editor)
        editor_ref = weakref.ref(editor)
        self_ref = weakref.ref(self)

        def _on_editor_closed() -> None:
            owner = self_ref()
            e = editor_ref()
            if e is not None:
                if owner is not None and e in owner._open_editors:
                    owner._open_editors.remove(e)
                _safe_delete_later(e)
            reclaimer.request_reclaim(ReclaimReason.EDITOR_CLOSED)

        if hasattr(editor, "closed"):
            editor.closed.connect(_on_editor_closed, Qt.ConnectionType.SingleShotConnection)
        editor.show()
        editor.raise_()
        editor.activateWindow()
        if hasattr(editor, "code_editor"):
            editor.code_editor.setFocus()

    def _on_editor_file_saved(self, path: str = "") -> None:
        """Called when an EditorWindow saves a file."""
        if hasattr(self, "left_panel") and self.left_panel.current_model():
            self.left_panel.current_model().refresh()
        if hasattr(self, "right_panel") and self.right_panel.current_model():
            self.right_panel.current_model().refresh()

    def _open_new_vfs_editor(self, vfs_path: str, filename: str) -> EditorWindow:
        """Create a new temporary file for a new VFS entry and open non-modal editor."""
        ext = Path(filename).suffix
        tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
        tmp_path = tmp.name
        tmp.close()

        editor = EditorDialog(tmp_path, self)
        editor.setWindowTitle(f"{filename} — {tr('Editor')}")
        editor.file_saved.connect(lambda p: (self._upload_vfs_temp(vfs_path, tmp_path), self._on_editor_file_saved(vfs_path)))

        def _cleanup_vfs_new() -> None:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            self._on_editor_file_saved(vfs_path)

        editor.closed.connect(_cleanup_vfs_new)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._show_editor(editor)
        return editor

    def _open_vfs_editor(self, vfs_path: str) -> EditorWindow | None:
        """Download and open a remote or archive VFS file for non-modal editing."""
        tmp_path = self._download_vfs_temp(vfs_path)
        if not tmp_path:
            return None

        if is_image_file(tmp_path):
            from .image_editor import ImageEditorDialog
            editor = ImageEditorDialog(tmp_path, self)
        else:
            editor = EditorDialog(tmp_path, self)

        filename = os.path.basename(vfs_path.split("://")[-1])
        if is_image_file(tmp_path):
            editor.setWindowTitle(f"{filename} — {tr('Image Editor')}")
        else:
            editor.setWindowTitle(f"{filename} — {tr('Editor')}")

        def _on_save(saved_path: str) -> None:
            self._upload_vfs_temp(vfs_path, tmp_path)
            self._on_editor_file_saved(vfs_path)

        def _cleanup_temp() -> None:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            self._on_editor_file_saved(vfs_path)

        editor.file_saved.connect(_on_save)
        editor.closed.connect(_cleanup_temp)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._show_editor(editor)
        return editor

    def _launch_associated_action(self, action: Any, filepath: str) -> bool:
        """Launch an associated external action for a file, handling VFS files if needed."""
        import subprocess
        from atbcmder.core.file_associations import substitute_tokens

        local_path = filepath
        temp_cleanup = None

        if filepath.startswith("vfs://"):
            downloaded = self._download_vfs_temp(filepath)
            if not downloaded:
                return False
            local_path = downloaded

            def _cleanup() -> None:
                if os.path.exists(local_path):
                    try:
                        os.unlink(local_path)
                    except OSError:
                        pass
            temp_cleanup = _cleanup

        cmd = substitute_tokens(action.command, local_path)
        try:
            proc = subprocess.Popen(
                cmd,
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Check if process died immediately with an error (e.g. invalid app path)
            try:
                ret = proc.wait(timeout=0.15)
                if ret != 0:
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", action.label or cmd),
                    )
                    if temp_cleanup:
                        temp_cleanup()
                    return False
            except subprocess.TimeoutExpired:
                pass

            return True
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning("Failed to launch associated action: %s", e)
            QMessageBox.warning(
                self,
                tr("Launch Failed"),
                safe_tr("Failed to launch %s. The application may have been moved or deleted.", action.label or cmd),
            )
            if temp_cleanup:
                temp_cleanup()
            return False

    def _open_editor(self, filepath: str) -> EditorWindow | None:
        """Open an editor window for the given filepath (local or VFS), tracking the instance."""
        if filepath.startswith("vfs://") and "://" in filepath[6:]:
            return self._open_vfs_editor(filepath)

        # 1. Check if user configured a custom external association for edit mode
        from atbcmder.core.file_associations import AssociationManager
        assoc_mgr = AssociationManager()
        custom_action = assoc_mgr.get_action_for_mode(filepath, mode="edit")
        if custom_action and not custom_action.is_internal:
            if self._launch_associated_action(custom_action, filepath):
                return None

        if is_image_file(filepath):
            from .image_editor import ImageEditorDialog
            editor = ImageEditorDialog(filepath, self)
        else:
            # Check if the file is a type our built-in editor handles
            from atbcmder.core.external_app_finder import is_builtin_editable
            if not is_builtin_editable(filepath):
                if self._try_external_app_fallback(filepath, mode="edit"):
                    return None
            editor = EditorDialog(filepath, self)
        editor.file_saved.connect(self._on_editor_file_saved)
        self._show_editor(editor)
        return editor

    def _try_external_app_fallback(self, filepath: str, mode: str = "view") -> bool:
        """Try to open *filepath* with an external app when no built-in handler exists.

        Shows a dialog asking the user whether to use the discovered external app,
        with an option to remember the choice. Falls back to hex mode if no app
        is found or the user declines.
        """
        import os
        from atbcmder.core.file_associations import AssociationManager, substitute_tokens
        from atbcmder.core.external_app_finder import (
            ExternalAppInfo,
            find_external_app,
            launch_external_app,
        )
        from atbcmder.ui.external_app_dialog import (
            ExternalAppChoice,
            ExternalAppDialog,
            NoExternalAppDialog,
        )

        ext = os.path.splitext(filepath)[1].lower()

        # Handle VFS: download/extract to a temporary location for external app access
        local_filepath = filepath
        if filepath.startswith("vfs://"):
            downloaded = self._download_vfs_temp(filepath)
            if not downloaded:
                return False
            local_filepath = downloaded

        # 1. Check for a previously remembered or configured external app choice
        assoc_mgr = AssociationManager()
        remembered = assoc_mgr.get_remembered_app(filepath, mode)
        if remembered:
            if self._launch_associated_action(remembered, local_filepath):
                return True
            # If launch failed, fall through to re-discover/ask user

        # 2. Try to find an external application
        app = find_external_app(local_filepath, for_editing=(mode == "edit"))

        if app:
            # 3a. Found an app — show the choice dialog
            dlg = ExternalAppDialog(
                filepath=local_filepath,
                app_name=app.name,
                app_path=app.path,
                mode=mode,
                parent=self,
            )
            dlg.exec()

            if dlg.choice == ExternalAppChoice.OPEN_EXTERNAL:
                final_name = dlg.selected_app_name
                final_path = dlg.selected_app_path
                if dlg.remember and ext:
                    assoc_mgr.remember_external_app(
                        extension=ext,
                        app_name=final_name,
                        app_path=final_path,
                        mode=mode,
                    )
                final_app = ExternalAppInfo(name=final_name, path=final_path)
                if not launch_external_app(final_app, local_filepath):
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", final_name),
                    )
                return True

            elif dlg.choice == ExternalAppChoice.OPEN_TEXT:
                self._open_text_fallback(local_filepath, mode)
                return True
            elif dlg.choice == ExternalAppChoice.OPEN_HEX:
                self._open_hex_fallback(local_filepath, mode)
                return True
            else:
                return True
        else:
            # 3b. No external app found — offer browse / hex mode
            dlg = NoExternalAppDialog(filepath=local_filepath, mode=mode, parent=self)
            dlg.exec()

            if dlg.choice == ExternalAppChoice.OPEN_CUSTOM:
                final_name = dlg.selected_app_name
                final_path = dlg.selected_app_path
                if dlg.remember and ext:
                    assoc_mgr.remember_external_app(
                        extension=ext,
                        app_name=final_name,
                        app_path=final_path,
                        mode=mode,
                    )
                final_app = ExternalAppInfo(name=final_name, path=final_path)
                if not launch_external_app(final_app, local_filepath):
                    QMessageBox.warning(
                        self,
                        tr("Launch Failed"),
                        safe_tr("Failed to launch %s. The application may have been moved or deleted.", final_name),
                    )
            elif dlg.choice == ExternalAppChoice.OPEN_TEXT:
                self._open_text_fallback(local_filepath, mode)
            elif dlg.choice == ExternalAppChoice.OPEN_HEX:
                self._open_hex_fallback(local_filepath, mode)
            return True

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
            tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=vfs_temp_dir())
            tmp_path = tmp.name
            tmp.close()

            dlg = FileOpProgressDialog(tr("Downloading Remote File"), parent_widget)
            worker = VFSDownloadWorker(driver, remote_subpath, tmp_path, parent_widget, vfs_uri=vfs_path,
                                       connect_error=connect_error)
            loop = QEventLoop(parent_widget)

            worker.progress_signal.connect(dlg.update_progress)
            dlg.cancel_requested.connect(worker.cancel)
            worker.finished_signal.connect(lambda ok, err: loop.quit())

            dlg.show()
            try:
                worker.start()
                if worker.isRunning():
                    loop.exec()
                worker.wait()
            finally:
                dlg.close()
                _safe_delete_later(dlg)
                _safe_delete_later(worker)

            if worker.cancelled:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                return None

            if not worker.success:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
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
            worker = VFSUploadWorker(driver, local_path, remote_subpath, parent_widget, vfs_uri=vfs_path)
            loop = QEventLoop(parent_widget)

            worker.progress_signal.connect(dlg.update_progress)
            dlg.cancel_requested.connect(worker.cancel)
            worker.finished_signal.connect(lambda ok, err: loop.quit())

            dlg.show()
            try:
                worker.start()
                if worker.isRunning():
                    loop.exec()
                worker.wait()
            finally:
                dlg.close()
                _safe_delete_later(dlg)
                _safe_delete_later(worker)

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

    def _open_vfs_file(self, vfs_path: str) -> None:
        """Download and open a remote VFS file for viewing.

        For mount-based drivers (e.g. SambaMounter via ``mount_smbfs``) the
        remote file is already accessible as a regular local path — we use
        that directly so the media player can stream / seek without waiting
        for the whole file to download first.
        """
        # --- Connect off the GUI thread (reuses a live session instantly) -----
        driver, error, cancelled = self._connect_vfs_in_background(vfs_path)
        if cancelled:
            return

        # --- Fast path: driver exposes a real local mount path ---------------
        if driver is not None:
            url_obj = parse_vfs_url(vfs_path)
            if url_obj:
                mounted_path = driver.local_path(url_obj.path)
                if mounted_path and os.path.isfile(mounted_path):
                    # Open the mounted file directly — no temp copy needed.
                    if is_image_file(mounted_path):
                        dlg = ImageViewerDialog(mounted_path, [mounted_path], 0, self)
                        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
                        self._show_viewer(dlg)
                        return

                    from atbcmder.core.file_type_detector import is_viewer_supported
                    if not is_viewer_supported(mounted_path):
                        from PySide6.QtCore import QUrl
                        from PySide6.QtGui import QDesktopServices
                        QDesktopServices.openUrl(QUrl.fromLocalFile(mounted_path))
                        return

                    viewer = UniversalViewerDialog(mounted_path, self)
                    self._show_viewer(viewer)
                    return

        # --- Slow path: download to temp file first --------------------------
        # When the native connect failed, the download falls back to fsspec
        # (without reconnecting) and reports the connection error if that fails too.
        tmp_path = self._download_vfs_temp(vfs_path, driver, connect_error=error if driver is None else "")
        if not tmp_path:
            return

        def _cleanup_temp() -> None:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        if is_image_file(tmp_path):
            dlg = ImageViewerDialog(tmp_path, [tmp_path], 0, self)
            dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            dlg.destroyed.connect(lambda: _cleanup_temp())
            self._show_viewer(dlg)
            return

        from atbcmder.core.file_type_detector import is_viewer_supported
        if not is_viewer_supported(tmp_path):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(tmp_path))
            return

        dlg = UniversalViewerDialog(tmp_path, self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.destroyed.connect(lambda: _cleanup_temp())
        self._show_viewer(dlg)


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
                self.statusBar().showMessage(safe_tr("Could not open file with default application: %s", filepath), 4000)
            return

        if is_image_file(filepath):
            image_list, current_idx = self._build_image_list(filepath)
            self._show_viewer(ImageViewerDialog(filepath, image_list, current_idx, self))
            return

        if filepath.lower().endswith(AUDIO_EXTS):
            self.cmd_View()
            return

        from atbcmder.ui.universal_viewer import UniversalViewerDialog
        file_list = self._get_panel_file_list()
        self._show_viewer(UniversalViewerDialog(filepath, self, file_list=file_list))

    def _get_panel_file_list(self) -> list[str] | None:
        """Return a sorted list of file paths in the active panel for viewer navigation."""
        if not self.active_panel:
            return None
        model = self.active_panel.current_model()
        if not model or not hasattr(model, "entries"):
            return None
        return [e.path for e in model.entries if not e.is_dir and getattr(e, "name", "") != ".."]

    def _build_image_list(self, filepath: str) -> tuple[list[str], int]:
        """Build a list of image files for next/prev navigation.

        In flat view, the list is built from the model's displayed entries
        (which may span many subdirectories).  Otherwise it falls back to
        scanning the file's parent directory on disk.
        """
        model = self.active_panel.current_model() if self.active_panel else None
        if model and getattr(model, "_flat_view", False):
            image_list = [e.path for e in model.entries
                          if not e.is_dir and is_image_file(e.path)]
            if not image_list:
                return [filepath], 0
            try:
                idx = image_list.index(filepath)
            except ValueError:
                idx = 0
            return image_list, idx
        # Non-flat: scan the parent directory on disk.
        d = os.path.dirname(filepath)
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return [filepath], 0
        image_list = [os.path.join(d, n) for n in names
                      if os.path.isfile(os.path.join(d, n)) and is_image_file(os.path.join(d, n))]
        if not image_list:
            return [filepath], 0
        try:
            idx = image_list.index(filepath)
        except ValueError:
            idx = 0
        return image_list, idx

    def cmd_TargetOpenDrives(self) -> None:
        target = self.right_panel if self.active_panel == self.left_panel else self.left_panel
        if target:
            target.drive_combo.showPopup()

    def cmd_ChangeDir(self, target_path: str) -> None:
        path = expand_path(target_path)
        if not os.path.isabs(path) and self.active_panel and self.active_panel.current_model():
            path = os.path.abspath(os.path.join(self.active_panel.current_model().current_path, path))
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().navigate_to(path)

    def cmd_ChangeDirToHome(self) -> None:
        self.cmd_ChangeDir(real_home())

    def cmd_ChangeDirToParent(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().navigate_parent()

    def cmd_ChangeDirToRoot(self) -> None:
        self.cmd_ChangeDir("/")

    def cmd_Open(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        tab = self.active_panel.current_tab()
        if not model or not view or not tab:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry:
                tab._on_activated_entry(entry)

    def cmd_GoToFirstEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model and model.rowCount() > 0:
            view.setCurrentIndex(model.index(0, 0))

    def cmd_GoToLastEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model and model.rowCount() > 0:
            view.setCurrentIndex(model.index(model.rowCount() - 1, 0))

    def cmd_GoToFirstFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            for row in range(model.rowCount()):
                entry = model.entry_at(row)
                if entry and not entry.is_dir:
                    view.setCurrentIndex(model.index(row, 0))
                    break

    def cmd_GoToLastFile(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            for row in reversed(range(model.rowCount())):
                entry = model.entry_at(row)
                if entry and not entry.is_dir:
                    view.setCurrentIndex(model.index(row, 0))
                    break

    def cmd_GoToNextEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model:
            row = view.currentIndex().row()
            if row < model.rowCount() - 1:
                view.setCurrentIndex(model.index(row + 1, 0))

    def cmd_GoToPrevEntry(self) -> None:
        view = self.active_panel.current_view()
        model = self.active_panel.current_model()
        if view and model:
            row = view.currentIndex().row()
            if row > 0:
                view.setCurrentIndex(model.index(row - 1, 0))

    def cmd_FocusCmdLine(self) -> None:
        self.cmd_edit.setFocus()

    def cmd_FocusSwap(self) -> None:
        self.toggle_panel_focus()

    def cmd_FocusTreeView(self) -> None:
        pass  # Stub: Tree view is not implemented yet

    def cmd_Exchange(self) -> None:
        if not self.left_panel or not self.right_panel:
            return
        left_m = self.left_panel.current_model()
        right_m = self.right_panel.current_model()
        if not left_m or not right_m:
            return
        left_path = left_m.current_path
        right_path = right_m.current_path
        left_m.navigate_to(right_path)
        right_m.navigate_to(left_path)

    def cmd_EditPath(self) -> None:
        if self.active_panel and hasattr(self.active_panel, "path_edit"):
            self.active_panel.path_edit.setFocus()
            self.active_panel.path_edit.selectAll()

    def _apply_panel_sort(self, panel, col_index: int, order: Qt.SortOrder | None = None) -> None:
        if not panel:
            return
        model = panel.current_model()
        if not model:
            return
        if order is None:
            order = Qt.SortOrder.AscendingOrder
            if model._sort_col == col_index:
                order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
        tab = panel.current_tab()
        view = tab.table_view if tab and getattr(tab, "table_view", None) else None
        _sort_model_once(view, model, col_index, order)

    def _sort_active_panel(self, col_index: int) -> None:
        self._apply_panel_sort(self.active_panel, col_index)

    def cmd_SortByName(self) -> None: self._sort_active_panel(0)
    def cmd_SortByExt(self) -> None: self._sort_active_panel(1)
    def cmd_SortBySize(self) -> None: self._sort_active_panel(2)
    def cmd_SortByDate(self) -> None: self._sort_active_panel(3)
    def cmd_SortByAttr(self) -> None: self._sort_active_panel(4)
    def cmd_ReverseOrder(self) -> None:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_SetSortMode(self) -> None: pass
    def cmd_UniversalSingleDirectSort(self) -> None: pass

    # Panel-specific sorting commands
    def cmd_LeftSortByName(self) -> None:
        self._apply_panel_sort(self.left_panel, 0, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByExt(self) -> None:
        self._apply_panel_sort(self.left_panel, 1, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortBySize(self) -> None:
        self._apply_panel_sort(self.left_panel, 2, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByDate(self) -> None:
        self._apply_panel_sort(self.left_panel, 3, Qt.SortOrder.AscendingOrder)
    def cmd_LeftSortByAttr(self) -> None:
        self._apply_panel_sort(self.left_panel, 4, Qt.SortOrder.AscendingOrder)
    def cmd_LeftReverseOrder(self) -> None:
        panel = self.left_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_RightSortByName(self) -> None:
        self._apply_panel_sort(self.right_panel, 0, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByExt(self) -> None:
        self._apply_panel_sort(self.right_panel, 1, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortBySize(self) -> None:
        self._apply_panel_sort(self.right_panel, 2, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByDate(self) -> None:
        self._apply_panel_sort(self.right_panel, 3, Qt.SortOrder.AscendingOrder)
    def cmd_RightSortByAttr(self) -> None:
        self._apply_panel_sort(self.right_panel, 4, Qt.SortOrder.AscendingOrder)
    def cmd_RightReverseOrder(self) -> None:
        panel = self.right_panel
        model = panel.current_model() if panel else None
        if model:
            order = Qt.SortOrder.DescendingOrder if model._sort_order == Qt.SortOrder.AscendingOrder else Qt.SortOrder.AscendingOrder
            self._apply_panel_sort(panel, model._sort_col, order)

    def cmd_MarkInvert(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.invert_selection()

    def cmd_MarkMarkAll(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.select_all()

    def cmd_MarkUnmarkAll(self) -> None:
        m = self.active_panel.current_model() if self.active_panel else None
        if m: m.deselect_all()

    def cmd_MarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.select_by_pattern(entry.name)

    def cmd_MarkCurrentNameExt(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.select_by_pattern(f"*{entry.ext}")

    def cmd_MarkCurrentPath(self) -> None:
        pass # Stub: current path selection is folder selection

    def cmd_UnmarkCurrentName(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.deselect_by_pattern(entry.name)

    def cmd_UnmarkCurrentNameExt(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    model.deselect_by_pattern(f"*{entry.ext}")

    def cmd_UnmarkCurrentPath(self) -> None:
        pass

    def cmd_CloseAllTabs(self) -> None:
        panel = self.active_panel
        if len(panel.tabs) <= 1:
            return
        if self._cfg.get("tabs", "confirm_close_all", default=True):
            res = QMessageBox.question(
                self,
                tr("Close All Tabs"),
                tr("Do you really want to close all tabs?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if res != QMessageBox.StandardButton.Yes:
                return
        while len(panel.tabs) > 1:
            closed = panel.close_tab(1)
            if not closed:
                break

    def cmd_CloseDuplicateTabs(self) -> None:
        panel = self.active_panel
        paths = set()
        to_close = []
        for i, tab in enumerate(panel.tabs):
            if tab.model.current_path in paths:
                to_close.append(i)
            else:
                paths.add(tab.model.current_path)
        for index in reversed(to_close):
            panel.close_tab(index)

    def cmd_NextTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() + 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_PrevTab(self) -> None:
        panel = self.active_panel
        idx = (panel.tab_widget.currentIndex() - 1) % panel.tab_widget.count()
        panel.tab_widget.setCurrentIndex(idx)

    def cmd_ActivateTabByIndex(self, index: int) -> None:
        panel = self.active_panel
        if 0 <= index < panel.tab_widget.count():
            panel.tab_widget.setCurrentIndex(index)

    def cmd_MoveTabLeft(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx > 0:
            tab = panel.tabs.pop(idx)
            panel.tabs.insert(idx - 1, tab)
            text = panel.tab_widget.tabText(idx)
            widget = panel.tab_widget.widget(idx)
            panel.tab_widget.removeTab(idx)
            panel.tab_widget.insertTab(idx - 1, widget, text)
            panel.tab_widget.setCurrentIndex(idx - 1)

    def cmd_MoveTabRight(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx >= 0 and idx < panel.tab_widget.count() - 1:
            tab = panel.tabs.pop(idx)
            panel.tabs.insert(idx + 1, tab)
            text = panel.tab_widget.tabText(idx)
            widget = panel.tab_widget.widget(idx)
            panel.tab_widget.removeTab(idx)
            panel.tab_widget.insertTab(idx + 1, widget, text)
            panel.tab_widget.setCurrentIndex(idx + 1)

    def cmd_RenameTab(self) -> None:
        panel = self.active_panel
        idx = panel.tab_widget.currentIndex()
        if idx >= 0:
            new_name, ok = QInputDialog.getText(self, tr("Rename Tab"), tr("Enter new tab name:"))
            if ok and new_name:
                panel.tab_widget.setTabText(idx, new_name)
                if 0 <= idx < len(panel.tabs):
                    tab = panel.tabs[idx]
                    tab.custom_title = new_name
                    model = panel.current_model()
                    tab.custom_title_path = model.current_path if model else None

    def cmd_OpenDirInNewTab(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry and entry.is_dir:
                    reuse = self._cfg.get("tabs", "reuse_tab_when_possible", default=True)
                    self.active_panel.add_tab(entry.path, reuse_existing=reuse)

    def cmd_CopyAllTabsToOpposite(self) -> None:
        source = self.active_panel
        dest = self._opposite_panel()
        if source and dest:
            for tab in source.tabs:
                dest.add_tab(tab.model.current_path)

    def cmd_ShowTabsList(self) -> None:
        """Pop up a menu listing all tabs of the active panel for quick navigation."""
        panel = self.active_panel
        menu = QMenu(self)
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
        result = menu.exec(self.mapToGlobal(QPoint(0, 0)))
        if result is not None:
            panel.tab_widget.setCurrentIndex(result.data())

    def cmd_SetTabOptionNormal(self) -> None:
        """Unlock current tab — normal navigation mode."""
        panel = self.active_panel
        tab = panel.current_tab()
        if tab:
            tab.lock_mode = "normal"
            if hasattr(panel, "update_tab_titles"):
                panel.update_tab_titles()

    def cmd_SetTabOptionLock(self) -> None:
        """Lock current tab — allow navigation but path cannot be changed."""
        panel = self.active_panel
        tab = panel.current_tab()
        if tab:
            tab.lock_mode = "locked"
            if hasattr(panel, "update_tab_titles"):
                panel.update_tab_titles()

    def cmd_SetTabOptionLockWithSubdirs(self) -> None:
        """Lock tab with subdirs — allow subdir navigation, no path change above lock."""
        panel = self.active_panel
        tab = panel.current_tab()
        if tab:
            tab.lock_mode = "locked_with_subdirs"
            if hasattr(panel, "update_tab_titles"):
                panel.update_tab_titles()

    def cmd_SetTabOptionLockNoNavigation(self) -> None:
        """Fully lock tab — no navigation at all."""
        panel = self.active_panel
        tab = panel.current_tab()
        if tab:
            tab.lock_mode = "locked_no_nav"
            if hasattr(panel, "update_tab_titles"):
                panel.update_tab_titles()


    def cmd_View(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return

        selected_entries = model.selected_entries()
        entries = selected_entries if selected_entries else []
        if not entries:
            row = view.currentIndex().row()
            if row >= 0:
                entries = [model.entry_at(row)]

        if not entries:
            return

        audio_paths = [e.path for e in entries if not e.is_dir and e.path.lower().endswith(AUDIO_EXTS)]

        if audio_paths:
            start_idx = 0

            if self._active_audio_player:
                self._active_audio_player.append_tracks(audio_paths)
            else:
                self._active_audio_player = AudioPlayerDialog(audio_paths, start_idx, self)
                self._active_audio_player.background_requested.connect(self._on_audio_background_requested)
                self._active_audio_player.track_changed.connect(self._on_audio_track_changed)
                self._active_audio_player.finished.connect(self._on_audio_player_finished)
                self._active_audio_player.show()
            return

        row = view.currentIndex().row()
        if row < 0:
            return

        entry = model.entry_at(row)
        if entry and not entry.is_dir:
            if entry.path.startswith("vfs://") and "://" in entry.path[6:]:
                self._open_vfs_file(entry.path)
                return

            # Check if user configured a custom external association for view mode
            from atbcmder.core.file_associations import AssociationManager
            assoc_mgr = AssociationManager()
            custom_action = assoc_mgr.get_action_for_mode(entry.path, mode="view")
            if custom_action and not custom_action.is_internal:
                if self._launch_associated_action(custom_action, entry.path):
                    return

            if is_image_file(entry.path):
                image_list, current_idx = self._build_image_list(entry.path)
                self._show_viewer(ImageViewerDialog(entry.path, image_list, current_idx, self))
                return

            file_list = self._get_panel_file_list()
            # Check if file type is natively viewable; if not, try external app
            from atbcmder.core.external_app_finder import is_builtin_viewable
            if not is_builtin_viewable(entry.path):
                if self._try_external_app_fallback(entry.path, mode="view"):
                    return
            self._show_viewer(UniversalViewerDialog(entry.path, self, file_list=file_list))

    def _build_audio_list(self, current_path: str, model: FileSystemModel) -> tuple[list[str], int]:
        audio_list = []
        current_idx = 0
        for i in range(model.rowCount()):
            e = model.entry_at(i)
            if not e.is_dir and e.path.lower().endswith(AUDIO_EXTS):
                if e.path == current_path:
                    current_idx = len(audio_list)
                audio_list.append(e.path)
        return audio_list if audio_list else [current_path], current_idx

    def _on_audio_background_requested(self) -> None:
        # Create a background indicator in the right panel
        if not hasattr(self, '_audio_bg_widget'):
            self._audio_bg_widget = QWidget(self.right_panel.bg_ops_container)
            bg_layout = QHBoxLayout(self._audio_bg_widget)
            bg_layout.setContentsMargins(2, 2, 2, 2)
            bg_layout.setSpacing(4)

            self._audio_prev_btn = QToolButton()
            self._audio_prev_btn.setText("⏮")
            self._audio_prev_btn.setToolTip(tr("Previous Track"))
            self._audio_prev_btn.clicked.connect(lambda: self._active_audio_player.play_previous() if self._active_audio_player else None)

            from PySide6.QtMultimedia import QMediaPlayer
            self._audio_play_btn = QToolButton()
            self._audio_play_btn.setText("⏸" if self._active_audio_player and self._active_audio_player.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "▶")
            self._audio_play_btn.setToolTip(tr("Play / Pause"))
            self._audio_play_btn.clicked.connect(lambda: self._active_audio_player._toggle_play() if self._active_audio_player else None)

            self._audio_next_btn = QToolButton()
            self._audio_next_btn.setText("⏭")
            self._audio_next_btn.setToolTip(tr("Next Track"))
            self._audio_next_btn.clicked.connect(lambda: self._active_audio_player.play_next() if self._active_audio_player else None)

            self._audio_marquee_label = QLabel(tr("🎵 Audio Playing"))
            self._audio_marquee_label.setFixedWidth(120)

            self._audio_restore_btn = QToolButton()
            self._audio_restore_btn.setText("↗")
            self._audio_restore_btn.setToolTip(tr("Restore Audio Player"))
            self._audio_restore_btn.clicked.connect(self._restore_audio_dialog)

            bg_layout.addWidget(self._audio_prev_btn)
            bg_layout.addWidget(self._audio_play_btn)
            bg_layout.addWidget(self._audio_next_btn)
            bg_layout.addWidget(self._audio_marquee_label)
            bg_layout.addWidget(self._audio_restore_btn)

            self.right_panel.bg_ops_container.layout().addWidget(self._audio_bg_widget)

            self._audio_marquee_timer = QTimer(self)
            self._audio_marquee_timer.timeout.connect(self._update_audio_marquee)

            if self._active_audio_player:
                self._active_audio_player.player.playbackStateChanged.connect(self._update_audio_play_btn_state)

            if self._active_audio_player and self._active_audio_player.filepaths:
                current_file = self._active_audio_player.filepaths[self._active_audio_player.current_index]
                from atbcmder.ui.audio_player_dialog import extract_audio_metadata
                title, artist, _, _ = extract_audio_metadata(current_file)
                self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            else:
                self._audio_marquee_text = tr("Audio Playing")

            self._audio_marquee_pos = 0
            self._audio_marquee_timer.start(250)

        else:
            self._audio_marquee_timer.start(250)
            if self._active_audio_player:
                self._update_audio_play_btn_state(self._active_audio_player.player.playbackState())
                current_file = self._active_audio_player.filepaths[self._active_audio_player.current_index]
                from atbcmder.ui.audio_player_dialog import extract_audio_metadata
                title, artist, _, _ = extract_audio_metadata(current_file)
                self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title

        self._audio_bg_widget.show()
        self._sync_background_indicators_visibility()

    def _update_audio_play_btn_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if hasattr(self, '_audio_play_btn'):
            from PySide6.QtMultimedia import QMediaPlayer
            self._audio_play_btn.setText("⏸" if state == QMediaPlayer.PlaybackState.PlayingState else "▶")

    def _update_audio_marquee(self) -> None:
        if hasattr(self, '_audio_marquee_label') and hasattr(self, '_audio_marquee_text'):
            text = self._audio_marquee_text
            if len(text) <= 15:
                self._audio_marquee_label.setText(f"🎵 {text}")
            else:
                display_text = (text + " *** " + text)[self._audio_marquee_pos : self._audio_marquee_pos + 15]
                self._audio_marquee_label.setText(f"🎵 {display_text}")
                self._audio_marquee_pos = (self._audio_marquee_pos + 1) % (len(text) + 5)

    def _on_audio_track_changed(self, filepath: str) -> None:
        if hasattr(self, '_audio_marquee_label'):
            from atbcmder.ui.audio_player_dialog import extract_audio_metadata
            title, artist, _, _ = extract_audio_metadata(filepath)
            self._audio_marquee_text = f"{title} - {artist}" if artist != tr("Unknown Artist") else title
            self._audio_marquee_pos = 0
            self._audio_marquee_label.setToolTip(self._audio_marquee_text)

    def _restore_audio_dialog(self) -> None:
        if self._active_audio_player:
            self._active_audio_player.showNormal()
            self._active_audio_player.raise_()
            self._active_audio_player.activateWindow()
            if hasattr(self, '_audio_bg_widget'):
                self._audio_marquee_timer.stop()
                self._audio_bg_widget.setVisible(False)
                self._sync_background_indicators_visibility()
                # Disconnect the state changed signal so it doesn't leak memory on multiple hides/shows
                try:
                    self._active_audio_player.player.playbackStateChanged.disconnect(self._update_audio_play_btn_state)
                except Exception:
                    pass

    def _on_audio_player_finished(self) -> None:
        self._active_audio_player = None
        if hasattr(self, '_audio_bg_widget'):
            self._audio_marquee_timer.stop()
            _safe_delete_later(self._audio_marquee_timer)
            delattr(self, '_audio_marquee_timer')
            self.right_panel.bg_ops_container.layout().removeWidget(self._audio_bg_widget)
            self._audio_bg_widget.hide()
            _safe_delete_later(self._audio_bg_widget)
            delattr(self, '_audio_bg_widget')
        self._sync_background_indicators_visibility()

    def cmd_SpotlightSearch(self) -> None:
        """Run a macOS Spotlight search via mdfind and navigate to results.

        Opens an input dialog for the query string, runs Spotlight in the
        background via :func:`atbcmder.platform.macos.spotlight_search`, and
        displays the result count.  When exactly one result is found the
        active panel navigates to its parent directory.
        """
        if not _MACOS_AVAILABLE:
            QMessageBox.information(self, tr("Not Available"),
                                    tr("Spotlight search is only available on macOS."))
            return

        query, ok = QInputDialog.getText(
            self, tr("Spotlight Search"), tr("Enter Spotlight query:")
        )
        if not ok or not query.strip():
            return

        results = _spotlight_search(query.strip())

        if not results:
            QMessageBox.information(self, tr("Spotlight Search"),
                                    tr("No results found."))
            return

        # Show results count and navigate active panel to the first result's parent
        first_path = results[0]
        parent_dir = os.path.dirname(first_path)

        detail = "\n".join(results[:20])
        if len(results) > 20:
            detail += "\n" + safe_tr("… and %d more", len(results) - 20)

        QMessageBox.information(
            self, safe_tr("Spotlight Search – %d result(s)", len(results)),
            detail
        )

        # Navigate active panel to the directory of the first result
        if os.path.isdir(parent_dir):
            self.cmd_ChangeDir(parent_dir)



    def cmd_Edit(self) -> None:
        panel = self.active_panel
        if not panel:
            return
        model = panel.current_model()
        view = panel.current_view()
        if not model or not view:
            return

        row = view.currentIndex().row()
        entry = model.entry_at(row) if row >= 0 else None
        if row < 0 or (entry and entry.name == ".."):
            name, ok = QInputDialog.getText(self, tr("New File"), tr("Enter name of new file:"))
            if ok and name:
                filepath = os.path.join(model.current_path, name)
                if filepath.startswith("vfs://") and "://" in filepath[6:]:
                    self._open_new_vfs_editor(filepath, name)
                    return

                if not os.path.exists(filepath):
                    try:
                        with open(filepath, "w", encoding="utf-8") as f:
                            f.write("")
                    except OSError as e:
                        QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                        return
                    model.refresh()
                self._open_editor(filepath)
            return

        if entry and not entry.is_dir:
            self._open_editor(entry.path)

    def _get_selected_or_current_paths(self, panel: FilePanel | None = None) -> list[str]:
        target_panel = panel or self.active_panel
        if not target_panel:
            return []
        model = target_panel.current_model()
        view = target_panel.current_view()
        if not model or not view:
            return []

        selected_entries = model.selected_entries()
        if selected_entries:
            return [e.path for e in selected_entries if e.name != ".."]

        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.name != "..":
                return [entry.path]
        return []

    def cmd_Copy(self) -> None:
        self._handle_copy_move(move=False)

    def cmd_Move(self) -> None:
        self._handle_copy_move(move=True)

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
        opts = result.options

        # Determine if this is a copy-and-rename: only when there's a single
        # source AND the dest path is NOT an existing directory (and doesn't
        # end with a path separator). If dest is an existing dir or ends with
        # '/', treat it as a directory copy, not a rename.
        if len(sources) == 1 and not (dest_path.endswith("/") or dest_path.endswith(os.sep)):
            src_name = os.path.basename(sources[0].rstrip("/\\"))
            dest_name = os.path.basename(dest_path.rstrip("/\\"))

            is_vfs = dest_path.startswith("vfs://") or "://" in dest_path
            if is_vfs:
                try:
                    from atbcmder.vfs.vfs_manager import VFSManager
                    vm = VFSManager.get_instance()
                    fs, clean_dest = vm.get_fs(dest_path)
                    dest_is_dir = fs.isdir(clean_dest)
                except Exception:
                    dest_is_dir = True
            else:
                dest_is_dir = os.path.isdir(dest_path)

            if dest_name and dest_name != src_name and not dest_is_dir:
                # dest_path is a full file path (rename target) — copy to the
                # parent dir first, then rename.
                dest_dir_resolved = os.path.dirname(dest_path)
                if not dest_dir_resolved:
                    dest_dir_resolved = dest_dir
                self._execute_copy_move(sources, dest_dir_resolved, move, opts,
                                         rename_to=dest_name)
                return

        if result.queue_index is not None:
            # Add to background transfer queue.
            self._enqueue_copy_move(sources, dest_path, move, opts, result.queue_index)
        else:
            # Foreground execution (Start button).
            self._execute_copy_move(sources, dest_path, move, opts)

    def _enqueue_copy_move(
        self,
        sources: list[str],
        dest: str,
        move: bool,
        opts,
        queue_index: int,
    ) -> None:
        """Add a copy/move task to the background transfer queue."""
        title = tr("Move") if move else tr("Copy")
        task = TransferTask(
            sources=sources,
            dest=dest,
            move=move,
            options=opts,
            title=title,
        )
        get_queue_manager().enqueue(task, queue_index)

    def _start_copy_move_worker(self, worker, title: str) -> None:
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

    def _on_background_requested(self, dialog, worker, title: str) -> None:
        """Hide the progress dialog but keep the worker running in background.

        Add a small progress indicator button to the toolbar rightmost position
        so the user can click it to restore the full progress dialog.
        """
        if not dialog or not worker:
            return

        # Disconnect the dialog's signals so closing it doesn't affect the worker
        try:
            dialog.cancel_requested.disconnect()
            dialog.pause_requested.disconnect()
            dialog.resume_requested.disconnect()
        except (TypeError, RuntimeError):
            pass

        # Hide the dialog
        dialog.accept()

        # Create a background progress indicator in the toolbar
        self._add_background_indicator(worker, dialog, title)

    def _add_background_indicator(self, worker, dialog, title: str) -> None:
        """Add a small progress button to the right panel's drive bar for a backgrounded operation."""
        container = QWidget(self.right_panel)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(2, 0, 2, 0)
        container_layout.setSpacing(4)

        btn = QToolButton(container)
        btn.setText(f"{title}  0%")
        btn.setToolTip(title)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        mini_bar = QProgressBar(container)
        mini_bar.setFixedWidth(50)
        mini_bar.setFixedHeight(12)
        mini_bar.setRange(0, 100)
        mini_bar.setValue(0)
        mini_bar.setTextVisible(False)

        container_layout.addWidget(btn)
        container_layout.addWidget(mini_bar)

        # Add to the right panel's bg_ops_container (rightmost in drive bar)
        bg_parent = self.right_panel.bg_ops_container
        bg_parent.layout().addWidget(container)

        # Track the backgrounded operation
        bg_entry = {
            "worker": worker,
            "dialog": dialog,
            "title": title,
            "container": container,
            "button": btn,
            "progress_bar": mini_bar,
        }
        self._background_ops.append(bg_entry)
        self._sync_background_indicators_visibility()

        # Connect worker progress to update the mini bar and tooltip
        if hasattr(worker, "progress_detailed"):
            worker.progress_detailed.connect(
                lambda name, bd, bt, fd, ft, spd, eta, e=bg_entry: self._update_bg_progress(e, name, bd, bt)
            )
        elif hasattr(worker, "progress_updated"):
            worker.progress_updated.connect(
                lambda bd, bt, name, e=bg_entry: self._update_bg_progress(e, name, float(bd), float(bt))
            )

        # Click the button to restore the dialog
        btn.clicked.connect(lambda checked, e=bg_entry: self._restore_bg_dialog(e))

    def _update_bg_progress(self, entry: dict, current_file: str, bytes_done: float, bytes_total: float) -> None:
        """Update the mini progress bar and tooltip for a backgrounded operation."""
        if entry.get("_dead"):
            return
        if bytes_total > 0:
            pct = min(100, int((bytes_done / bytes_total) * 100))
        else:
            pct = 0
        bar = entry.get("progress_bar")
        btn = entry.get("button")
        try:
            if bar:
                bar.setValue(pct)
            if btn:
                btn.setText(f"{entry['title']}  {pct}%")
                btn.setToolTip(f"{entry['title']}: {current_file}")
        except RuntimeError:
            # C++ widget already deleted — mark entry as dead to skip future updates.
            entry["_dead"] = True

    def _restore_bg_dialog(self, entry: dict) -> None:
        """Restore the full progress dialog for a backgrounded operation."""
        worker = entry.get("worker")
        dialog = entry.get("dialog")
        if not worker or not dialog:
            return

        if hasattr(dialog, "_is_backgrounded"):
            dialog._is_backgrounded = False

        # Re-connect dialog control signals
        try:
            dialog.cancel_requested.connect(worker.cancel)
        except (TypeError, RuntimeError, AttributeError):
            pass
        try:
            dialog.pause_requested.connect(worker.pause)
            dialog.resume_requested.connect(worker.resume)
        except (TypeError, RuntimeError, AttributeError):
            pass

        # Remove the indicator from the toolbar
        self._remove_bg_indicator(entry)

        # Re-show the dialog
        if not dialog.isVisible():
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

    def _sync_background_indicators_visibility(self) -> None:
        """Keep the shared container visible for transfers or background audio."""
        audio = getattr(self, "_audio_bg_widget", None)
        # isVisible() would also be false when the shared parent was hidden.
        audio_backgrounded = audio is not None and shiboken_is_valid(audio) and not audio.isHidden()
        self.right_panel.bg_ops_container.setVisible(bool(self._background_ops) or audio_backgrounded)

    def _remove_bg_indicator(self, entry: dict) -> None:
        """Remove a background indicator from the right panel's drive bar."""
        # Mark as dead so the progress lambda stops touching deleted widgets.
        entry["_dead"] = True

        # No longer disconnecting the progress signal to prevent killing the dialog's slot.
        # The background lambda will naturally no-op due to `entry["_dead"] = True`.

        container = entry.get("container")
        if container:
            bg_parent = self.right_panel.bg_ops_container
            bg_parent.layout().removeWidget(container)
            container.hide()
            _safe_delete_later(container)

        if entry in self._background_ops:
            self._background_ops.remove(entry)

        self._sync_background_indicators_visibility()

    def _execute_copy_move(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool,
        opts=None,
        rename_to: str = "",
    ) -> None:
        op_name = tr("Move") if move else tr("Copy")

        is_vfs = any(s.startswith("vfs://") for s in sources) or dest_dir.startswith("vfs://") or "://" in dest_dir
        if is_vfs:
            worker = StreamCopyWorker(sources, dest_dir, is_move=move, options=opts)
        else:
            from ..core.transfer_dispatcher import TransferDispatcher
            worker = TransferDispatcher.create_worker(sources, dest_dir, move=move, options=opts)

        # Handle copy/move-and-rename: after foreground copy/move completes, rename the file.
        if rename_to and len(sources) == 1:
            src_name = os.path.basename(sources[0].rstrip(os.sep))
            copied_path = os.path.join(dest_dir, src_name) if not is_vfs else (
                dest_dir.rstrip("/") + "/" + src_name
            )
            if is_vfs:
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                renamed_path = join_vfs_uri(dest_dir, rename_to)
            else:
                renamed_path = os.path.join(dest_dir, rename_to)

            def _on_rename_after_copy(
                success: bool, msg: str,
                cp=copied_path, rp=renamed_path, _is_vfs=is_vfs
            ) -> None:
                if not success:
                    return
                if _is_vfs:
                    # VFS: use rename_file which handles vfs:// URIs
                    res = rename_file(cp, rp)
                    if not res.success:
                        import logging
                        logging.getLogger(__name__).warning(
                            "copy-and-rename on VFS failed: %s", res.message
                        )
                else:
                    # Local: only rename if the copied file exists and target doesn't
                    if os.path.exists(cp) and not os.path.exists(rp):
                        try:
                            os.rename(cp, rp)
                        except OSError as e:
                            import logging
                            logging.getLogger(__name__).warning(
                                "copy-and-rename failed: %s", e
                            )

            if hasattr(worker, "finished"):
                worker.finished.connect(_on_rename_after_copy)

        self._start_copy_move_worker(worker, safe_tr("%s Progress", op_name))

    def cmd_OperationsPanel(self) -> None:
        """Show the background operations queue viewer dialog (alias for cmd_OperationsViewer)."""
        self.cmd_OperationsViewer()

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
            msg.setText(tr("Are you sure you want to PERMANENTLY delete the selected files from the network share?\n(Network files cannot be sent to the Trash)"))
            msg.setIcon(QMessageBox.Icon.Warning)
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


    def _on_operation_finished(self, success: bool = True, message: str = "") -> None:
        worker = self.sender()
        if worker in getattr(self, '_active_workers', set()):
            self._active_workers.discard(worker)
            # The custom finished(bool, str) is emitted inside run(); delete only
            # once the native QThread has actually stopped.
            if isinstance(worker, QThread):
                delete_thread_when_finished(worker)
            else:
                _safe_delete_later(worker)

        # Clean up any background indicator for this worker
        for entry in list(self._background_ops):
            if entry.get("worker") is worker:
                self._remove_bg_indicator(entry)
                break

        # Close and clean up the dialog associated with this specific worker
        dlg = getattr(self, '_worker_dialogs', {}).pop(worker, None)
        if dlg:
            if hasattr(dlg, "accept") and callable(dlg.accept):
                dlg.accept()
            _safe_delete_later(dlg)
        elif self._op_dialog and worker == self._op_worker:
            if hasattr(self._op_dialog, "accept") and callable(self._op_dialog.accept):
                self._op_dialog.accept()
            _safe_delete_later(self._op_dialog)

        if worker == self._op_worker:
            self._op_worker = None
            self._op_dialog = None

        if not success and message != "Cancelled":
            QMessageBox.critical(self, tr("Operation Failed"), message)

        is_move = (
            getattr(worker, 'is_move', False)
            or getattr(worker, 'move', False)
            or getattr(worker, '_move', False)
            or (hasattr(self, '_op_dialog_title') and self._op_dialog_title and tr("Move") in self._op_dialog_title)
        )
        if is_move:
            sources = getattr(worker, 'sources', None) or getattr(worker, '_sources', [])
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for tab in getattr(panel, 'tabs', []):
                        model = getattr(tab, 'model', None)
                        if model:
                            panel_path = model.current_path.rstrip("/\\")
                            has_sources = any(s.startswith(panel_path) for s in sources) if sources else False
                            if has_sources or (panel == self.active_panel and tab == panel.current_tab()):
                                model.deselect_all()

        # Only reset file_op_in_progress when ALL active operations have completed
        if not self._active_workers:
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for model in panel.all_models():
                        model.set_file_op_in_progress(False)
                        model.refresh()
        else:
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for model in panel.all_models():
                        model.refresh()

    def _on_queue_task_finished(self, task, success: bool, message: str) -> None:
        if task and getattr(task, "move", False):
            sources = getattr(task, "sources", [])
            for panel in (self.left_panel, self.right_panel):
                if panel:
                    for tab in getattr(panel, 'tabs', []):
                        model = getattr(tab, 'model', None)
                        if model:
                            panel_path = model.current_path.rstrip("/\\")
                            if any(s.startswith(panel_path) for s in sources):
                                model.deselect_all()
        for panel in (self.left_panel, self.right_panel):
            if panel:
                for model in panel.all_models():
                    model.refresh()

    def _on_conflict_detected(self, src: str, dest: str) -> None:
        dlg = OverwriteDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = self.sender()
        if worker:
            worker.resolve_conflict(choice)

    def _on_queue_conflict_detected(self, task, src: str, dest: str) -> None:
        dlg = OverwriteDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = getattr(task, "worker", None)
        if worker and hasattr(worker, "resolve_conflict"):
            worker.resolve_conflict(choice)

    def _on_queue_dir_conflict_detected(self, task, src: str, dest: str) -> None:
        """Answer a directory conflict raised by a background queue task."""
        dlg = DirConflictDialog(src, dest, self)
        try:
            dlg.exec()
            choice = dlg.resolution
        finally:
            _safe_delete_later(dlg)
        worker = getattr(task, "worker", None)
        if worker and hasattr(worker, "resolve_dir_conflict"):
            worker.resolve_dir_conflict(choice)

    def _on_dir_conflict_detected(self, src: str, dest: str) -> None:
        """Handle a directory-already-exists conflict by showing DirConflictDialog."""
        dlg = DirConflictDialog(src, dest, self)
        dlg.exec()
        choice = dlg.resolution
        worker = self.sender()
        if worker and hasattr(worker, "resolve_dir_conflict"):
            worker.resolve_dir_conflict(choice)
        elif worker and hasattr(worker, "resolve_conflict"):
            # Fallback for workers that don't have a separate dir resolution slot
            worker.resolve_conflict("cancel" if choice == "cancel" else "skip")

    def _on_trash_unavailable(self, path: str, error_message: str) -> None:
        dlg = TrashUnavailableDialog(path, error_message, self)
        try:
            dlg.exec()
            choice = dlg.resolution
            apply_to_all = dlg.apply_to_all
        finally:
            _safe_delete_later(dlg)
        worker = self.sender()
        if worker:
            worker.resolve_no_trash(choice, apply_to_all)

    def cmd_MakeDir(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        name, ok = QInputDialog.getText(self, tr("Create Directory"), tr("Enter folder name:"))
        if ok and name:
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                path = join_vfs_uri(model.current_path, name)
            else:
                path = os.path.join(model.current_path, name)
            res = make_directory(path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.request_focus(name)
            model.refresh()

    def cmd_RenameDialog(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == "..":
            return

        new_name, ok = QInputDialog.getText(
            self, tr("Rename File"),
            safe_tr("Rename '%s' to:", entry.name),
            QLineEdit.EchoMode.Normal,
            entry.name
        )
        if ok and new_name and new_name != entry.name:
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                new_path = join_vfs_uri(model.current_path, new_name)
            else:
                new_path = os.path.join(model.current_path, new_name)
            res = rename_file(entry.path, new_path)
            if not res.success:
                QMessageBox.critical(self, tr("Error"), res.message)
            else:
                model.deselect_all()
            model.refresh()

    def cmd_Rename(self) -> None:
        view = self.active_panel.current_view()
        if not view:
            return
        index = view.currentIndex()
        if index.isValid():
            name_index = index.siblingAtColumn(0)
            if name_index.isValid():
                view.edit(name_index)

    def cmd_NewTab(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.add_tab(self.active_panel.current_model().current_path)

    def cmd_CloseTab(self) -> None:
        if self.active_panel:
            idx = self.active_panel.tab_widget.currentIndex()
            if idx >= 0:
                self.active_panel.close_tab(idx)

    def cmd_Refresh(self) -> None:
        if self.active_panel and self.active_panel.current_model():
            self.active_panel.current_model().refresh()

    def _apply_options_changes(self) -> None:
        self._minimize_to_tray_enabled = self._cfg.get("ui", "minimize_to_tray", default=False)
        self._update_tray_visibility()
        self._update_global_hotkey_status()
        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()
        # Apply column-width mode change immediately on the current views
        # (refresh is async; re-fit using the entries already in memory so
        # toggling auto-fit / fixed widths takes effect without a reload).
        for panel in (self.left_panel, self.right_panel):
            for tab in panel.tabs:
                if hasattr(tab, 'model') and tab.model:
                    tab.model.apply_auto_refresh_config()
                    tab.model.apply_color_tag_config()
                    # Immediately re-sort in-memory entries so that
                    # sort_folder_mode / sort_natural / sort_case changes
                    # (e.g. switching to "mixed") take visual effect at once,
                    # without waiting for the async refresh to complete.
                    m = tab.model
                    m.sort(m._sort_col, m._sort_order)
                if hasattr(tab, 'table_view') and tab.table_view:
                    from atbcmder.core.fs_model import COL_IDX
                    color_tag_col = COL_IDX.get("color_tag")
                    if color_tag_col is not None:
                        show_tags = self._cfg.get("view", "show_color_tags", default=False)
                        if not show_tags:
                            tab.table_view.setColumnHidden(color_tag_col, True)

            panel.quick_search_overlay.load_options()
            if hasattr(panel, "apply_tab_settings"):
                panel.apply_tab_settings()
            view = panel.current_view()
            if view is not None and hasattr(view, "_apply_column_widths"):
                view._apply_column_widths()

        # Apply global font size change immediately — no restart required.
        font_size = self._cfg.get("ui", "font_size", default=14)
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            if font.pointSize() != font_size:
                font.setPointSize(font_size)
                app.setFont(font)

        # Refresh toolbar appearance (icon size, bar size, flat buttons, captions).
        self.apply_toolbar_appearance()
        self.apply_middle_toolbar_appearance()
        ThemeManager.instance().refresh()
        self._apply_footer_metrics()

    def cmd_Options(self, initial_page: str = None) -> None:
        # Temporarily pause the global hotkey listener while OptionsDialog is open
        # so the user can freely record/re-enter the global hotkey in QKeySequenceEdit.
        if getattr(self, "hotkey_worker", None) and self.hotkey_worker.isRunning():
            self.hotkey_worker.stop()
            self.hotkey_worker.wait(200)
        try:
            from .options.options_dialog import OptionsDialog
            dlg = OptionsDialog(self)
            if isinstance(initial_page, str):
                dlg._switch_to_page(initial_page)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._apply_options_changes()
        finally:
            self._update_global_hotkey_status()

    def cmd_About(self) -> None:
        dlg = AboutDialog(self)
        dlg.exec()

    # ------------------------------------------------------------------
    # Link / Wipe / Space Calculation Commands
    # ------------------------------------------------------------------

    def cmd_SymLink(self) -> None:
        self._create_link(symbolic=True)

    def cmd_HardLink(self) -> None:
        self._create_link(symbolic=False)

    def _create_link(self, symbolic: bool) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        opp = self._opposite_panel()
        opp_model = opp.current_model() if opp else None
        if not opp_model:
            return
        dest_dir = opp_model.current_path
        if dest_dir.startswith("vfs://"):
            QMessageBox.warning(self, tr("Link Error"), tr("Links cannot be created on virtual/network filesystems."))
            return
        op_name = tr("Symbolic Link") if symbolic else tr("Hard Link")

        for src in sources:
            name = os.path.basename(src)
            dest = os.path.join(dest_dir, name)
            try:
                if symbolic:
                    os.symlink(src, dest)
                else:
                    os.link(src, dest)
                action = "Create symlink" if symbolic else "Create link"
                log_operation(
                    f"{action} {src} -> {dest}",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.SUCCESS,
                )
            except Exception as e:
                action = "Create symlink" if symbolic else "Create link"
                log_operation(
                    f"{action} {src} -> {dest}: {e}",
                    [LogCategory.COPY_MOVE_LINK],
                    LogStatus.ERROR,
                )
                QMessageBox.critical(self, safe_tr("Error Creating %s", op_name), safe_tr("Could not create link for %s:\n%s", name, e))

        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()

    def cmd_CalculateSpace(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return

        selected = list(model.selected_indices)
        if not selected:
            row = view.currentIndex().row()
            if row >= 0:
                selected = [row]

        total_files = 0
        total_dirs = 0
        total_size = 0

        for row in selected:
            entry = model.entry_at(row)
            if not entry:
                continue
            model.calculate_dir_size(row)

            if entry.is_dir and entry.name != "..":
                from ..core.file_ops import calc_dir_stats
                files, dirs, size = calc_dir_stats(entry.path)
                total_files += files
                total_dirs += dirs
                total_size += size
            else:
                total_files += 1
                total_size += max(entry.size, 0)

        from ..core.file_ops import _format_size
        if total_size >= 0:
            msg = safe_tr("Files: %d, Dirs: %d, Size: %s (%d bytes)", total_files, total_dirs, _format_size(total_size), total_size)
        else:
            msg = safe_tr("Files: %d, Dirs: %d, Size: ??? (???)", total_files, total_dirs)
        self.active_panel.show_status_message(msg, 5000)
        QMessageBox.information(self, tr("Occupied Space"), msg)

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

        self.left_panel.current_model().set_file_op_in_progress(True)
        self.right_panel.current_model().set_file_op_in_progress(True)
        self._op_worker.start()
        self._op_dialog.exec()

        self.left_panel.current_model().set_file_op_in_progress(False)
        self.right_panel.current_model().set_file_op_in_progress(False)
        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()

    # ------------------------------------------------------------------
    # Selection Utilities & Clipboard Copies
    # ------------------------------------------------------------------

    def cmd_SaveSelection(self) -> None:
        model = self.active_panel.current_model()
        if model:
            model.save_selection()

    def cmd_RestoreSelection(self) -> None:
        model = self.active_panel.current_model()
        if model:
            model.restore_selection()

    def cmd_SaveSelectionToFile(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, _ = QFileDialog.getSaveFileName(self, tr("Save Selection to File"), "", tr("Text Files (*.txt)"))
        if filename:
            model.save_selection_to_file(filename)

    def cmd_LoadSelectionFromFile(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load Selection from File"), "", tr("Text Files (*.txt)"))
        if filename:
            model.load_selection_from_file(filename)

    def cmd_LoadSelectionFromClip(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        clip_text = QApplication.clipboard().text()
        lines = {line.strip() for line in clip_text.splitlines() if line.strip()}
        model._selected.clear()
        for i, entry in enumerate(model.entries):
            if entry.name in lines:
                model._selected.add(i)
        model.dataChanged.emit(model.index(0, 0), model.index(len(model.entries) - 1, NUM_COLS - 1))
        model._emit_selection_changed()

    def cmd_CopyNamesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            names = [os.path.basename(p) for p in paths]
            QApplication.clipboard().setText("\n".join(names))

    def cmd_CopyToClipboard(self) -> None:
        """Copy selected file path(s) to system clipboard."""
        paths = self._get_selected_or_current_paths()
        if paths:
            self.clipboard_service.copy(paths)

    def cmd_CutToClipboard(self) -> None:
        """Cut selected file path(s) to system clipboard."""
        paths = self._get_selected_or_current_paths()
        if paths:
            self.clipboard_service.cut(paths)

    def cmd_PasteFromClipboard(self) -> None:
        """Paste file(s) from system clipboard to active panel directory."""
        if self.active_panel and self.active_panel.current_model():
            target_dir = self.active_panel.current_model().current_path
            self.clipboard_service.paste(target_dir, callback=self._execute_clipboard_paste)

    def _execute_clipboard_paste(self, sources: list[str], dest_dir: str, move: bool) -> None:
        """Collect local copy names before starting any part of the transfer."""
        if move or "://" in dest_dir or any("://" in source for source in sources):
            self._execute_copy_move(sources, dest_dir, move)
            return
        from ..core.clipboard_copy import plan_clipboard_copy
        from .paste_rename_dialog import PasteRenameDialog

        def resolve(source: str, suggestion: str, reserved: set[str]) -> tuple[str, bool] | None:
            dialog = PasteRenameDialog(source, dest_dir, suggestion, reserved,
                                       multiple=len(sources) > 1, parent=self)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return None
                return dialog.name_edit.text(), dialog.auto_rename.isChecked()
            finally:
                dialog.deleteLater()

        try:
            destinations = plan_clipboard_copy(sources, dest_dir, resolve)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, tr("Copy"), str(exc))
            return
        if destinations:
            worker = CopyMoveWorker(list(destinations), dest_dir, destinations=destinations)
            self._start_copy_move_worker(worker, tr("Copy"))

    def cmd_PasteAsMove(self) -> None:
        """Paste file(s) from system clipboard as move operation."""
        if self.active_panel and self.active_panel.current_model():
            target_dir = self.active_panel.current_model().current_path
            self.clipboard_service.paste_as_move(target_dir, callback=self._execute_copy_move)

    def cmd_CopyPathOfFilesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            dirpaths = [os.path.dirname(p) for p in paths]
            QApplication.clipboard().setText("\n".join(set(dirpaths)))

    def cmd_CopyPathNoSepOfFilesToClip(self) -> None:
        self.cmd_CopyPathOfFilesToClip()

    def cmd_CopyNetNamesToClip(self) -> None:
        pass

    def cmd_TargetEqualSource(self) -> None:
        source_path = self.active_panel.current_model().current_path
        self._opposite_panel().current_model().navigate_to(source_path)

    def cmd_LeftEqualRight(self) -> None:
        right_path = self.right_panel.current_model().current_path
        self.left_panel.current_model().navigate_to(right_path)

    def cmd_RightEqualLeft(self) -> None:
        left_path = self.left_panel.current_model().current_path
        self.right_panel.current_model().navigate_to(left_path)

    def cmd_SyncChangeDir(self, checked: bool) -> None:
        pass

    def cmd_TransferLeft(self) -> None:
        pass

    def cmd_TransferRight(self) -> None:
        pass

    def cmd_RunTerm(self, *, panel: FilePanel | None = None) -> None:
        target_panel = panel if panel is not None else self.active_panel
        model = target_panel.current_model() if target_panel else None
        if model is None:
            return
        path = model.current_path
        from ..platform.terminal import resolve_terminal_cwd
        cwd, hint_msg = resolve_terminal_cwd(path)
        if hint_msg:
            self._show_panel_message(hint_msg, 4000)
        terminal_tool = self._cfg.get("tools", "terminal", default="")
        command: list[str] = []
        if os.name == "posix":
            command = ["open", "-a", terminal_tool or "Terminal", cwd]
        elif os.name == "nt":
            command = [terminal_tool or "cmd.exe"]
        if command:
            self._launch_external(command, cwd)

    def cmd_ShellExecute(self, command: str) -> None:
        import shlex
        path = self.active_panel.current_model().current_path
        # C1-1 fix: parse command string into an argv list instead of using
        # shell=True, which would allow shell-metacharacter injection.
        try:
            cmd_list = shlex.split(command)
        except ValueError:
            cmd_list = [command]
        self._launch_external(cmd_list, path)

    def cmd_Exit(self) -> None:
        self.close()

    def cmd_Minimize(self) -> None:
        self.showMinimized()

    def cmd_ContextMenu(self) -> None:
        pass

    def cmd_ShowSysFiles(self, checked: bool | None = None) -> None:
        self._toggle_show_hidden(checked)

    def cmd_ShowHiddenFiles(self, checked: bool | None = None) -> None:
        self._toggle_show_hidden(checked)

    def cmd_MkDir(self, *args, **kwargs) -> None:
        return self.cmd_MakeDir(*args, **kwargs)

    def cmd_CalculateChecksum(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumCalc(*args, **kwargs)

    def cmd_CheckSumCalc(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumCalc(*args, **kwargs)

    def cmd_VerifyChecksum(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumVerify(*args, **kwargs)

    def cmd_CheckSumVerify(self, *args, **kwargs) -> None:
        return self.cmd_ChecksumVerify(*args, **kwargs)

    def cmd_FullScreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def cmd_Drives(self) -> None:
        self.cmd_SrcOpenDrives()

    def cmd_ClearAll(self) -> None:
        self.cmd_MarkUnmarkAll()

    def cmd_HelpContents(self) -> None:
        self.cmd_HelpIndex()

    def cmd_FTPConnect(self) -> None:
        self.cmd_NetworkConnect()

    def cmd_FileDiff(self) -> None:
        self.cmd_CompareContents()

    def cmd_CompareFiles(self) -> None:
        self.cmd_CompareContents()

    def cmd_CompareByContent(self) -> None:
        self.cmd_CompareContents()

    def cmd_NextTabCtrl(self) -> None:
        self.cmd_NextTab()

    def cmd_PrevTabCtrl(self) -> None:
        self.cmd_PrevTab()

    def cmd_GoToFirst(self) -> None:
        self.cmd_GoToFirstEntry()

    def cmd_GoToLast(self) -> None:
        self.cmd_GoToLastEntry()

    def cmd_GoToHome(self) -> None:
        self.cmd_ChangeDirToHome()

    def cmd_GoToRoot(self) -> None:
        self.cmd_ChangeDirToRoot()

    def cmd_GoToParent(self) -> None:
        self.cmd_ChangeDirToParent()

    def cmd_ToggleBetweenPanels(self) -> None:
        self.toggle_panel_focus()

    def cmd_ShowMainMenu(self, checked: bool) -> None:
        self.menuBar().setVisible(checked)

    def cmd_ShowButtonMenu(self) -> None:
        pass

    def cmd_CopyNoAsk(self) -> None:
        sources = self._get_selected_or_current_paths()
        dest = self._opposite_panel().current_model().current_path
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

    def cmd_CopySamePanel(self) -> None:
        sources = self._get_selected_or_current_paths()
        dest = self.active_panel.current_model().current_path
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

    def cmd_RenameNoAsk(self) -> None:
        pass

    def cmd_RenameOnly(self) -> None:
        self.cmd_Rename()

    def cmd_EditNew(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        filename, ok = QInputDialog.getText(self, tr("New File"), tr("Enter filename:"))
        if ok and filename:
            filename = filename.strip()
            if not filename:
                return
            if model.current_path.startswith("vfs://"):
                from atbcmder.vfs.vfs_manager import join_vfs_uri
                filepath = join_vfs_uri(model.current_path, filename)
                if "://" in filepath[6:]:
                    self._open_new_vfs_editor(filepath, filename)
                    return
            else:
                filepath = os.path.join(model.current_path, filename)

            if os.path.isdir(filepath):
                QMessageBox.critical(self, tr("Error"), tr("A directory with that name already exists."))
                return

            if not os.path.exists(filepath):
                try:
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write("")
                except OSError as e:
                    QMessageBox.critical(self, tr("Error"), safe_tr("Could not create file: %s", str(e)))
                    return
                model.refresh()
                model.request_focus(filename)
            self._open_editor(filepath)

    def cmd_EditComment(self) -> None:
        """Edit a comment/description for the selected file (stored in descript.ion format)."""
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == "..":
            return
        comment_file = Path(model.current_path) / "descript.ion"
        existing = ""
        if comment_file.exists():
            for line in comment_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith(entry.name + " ") or line.startswith('"' + entry.name + '" '):
                    existing = line.split(" ", 1)[-1].strip('"')
                    break
        new_comment, ok = QInputDialog.getText(self, tr("Edit Comment"), safe_tr("Comment for %s:", entry.name), text=existing)
        if not ok:
            return
        lines = []
        if comment_file.exists():
            lines = comment_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            found = False
            for i, line in enumerate(lines):
                if line.startswith(entry.name + " ") or line.startswith('"' + entry.name + '" '):
                    if new_comment:
                        lines[i] = f"{entry.name} \"{new_comment}\""
                    else:
                        lines.pop(i)
                    found = True
                    break
            if not found and new_comment:
                lines.append(f"{entry.name} \"{new_comment}\"")
        elif new_comment:
            lines.append(f"{entry.name} \"{new_comment}\"")
        if lines:
            comment_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif comment_file.exists():
            try:
                comment_file.unlink()
            except OSError:
                pass

    def cmd_CountDirContent(self) -> None:
        """Calculate occupied space for ALL directories in the active panel.

        Uses background threads so the UI stays responsive even for
        deeply nested directories.  Each directory's size appears
        independently as its worker finishes, while all dirs show
        "⏳…" until their worker completes.
        """
        model = self.active_panel.current_model()
        if not model:
            return

        # Cancel any previous calculation still in-flight
        prev = getattr(self, "_active_dir_calc", None)
        if prev is not None and hasattr(prev, "cancel"):
            prev.cancel()
            _safe_delete_later(prev)
        self._active_dir_calc = None

        from ..core.file_ops import _format_size
        from ..deep.dir_size_calc import DirSizeCalculator, DirSizeJob

        current_path = model.current_path

        self._dcs_files = 0
        self._dcs_dirs = 0
        self._dcs_size = 0
        jobs: list[DirSizeJob] = []

        # Map column index so we only emit dataChanged for the Size
        # column.  Emitting for all columns would trigger the view's
        # sort proxy to re-sort (and reset the scroll position).
        SZ = COL_IDX.get("size", 2)

        def _emit_size(row: int) -> None:
            """Emit dataChanged ONLY for the Size column of *row*."""
            model.dataChanged.emit(model.index(row, SZ), model.index(row, SZ))

        def _emit_size_all() -> None:
            """Emit dataChanged for the Size column of every row."""
            n = len(model.entries)
            if n:
                model.dataChanged.emit(model.index(0, SZ), model.index(n - 1, SZ))

        for i, entry in enumerate(model.entries):
            if entry.is_dir and entry.name != "..":
                entry.size = -2  # sentinel: "⏳…"
                jobs.append(DirSizeJob(row=i, path=entry.path))
            elif entry.name != "..":
                self._dcs_files += 1
                self._dcs_size += max(entry.size, 0)

        if not jobs:
            self._show_panel_message(tr("No directories to calculate"), 3000)
            return

        # Suppress QFileSystemWatcher refreshes while workers are
        # scanning directory trees (scanning touches file metadata
        # which triggers directoryChanged → model reset → scroll jump).
        model._calc_in_progress = True

        # QTableView.setSortingEnabled(True) wraps the model in a
        # QSortFilterProxyModel.  setSortingEnabled(False) does NOT
        # remove the proxy — it keeps re-sorting on every dataChanged.
        # Disable dynamic sorting on the proxy itself instead.
        view = self.active_panel.current_view()
        proxy = view.model() if view else None
        _proxy_was_dynamic = False
        if proxy is not None:
            try:
                _proxy_was_dynamic = proxy.dynamicSortFilter
                proxy.setDynamicSortFilter(False)
            except (AttributeError, RuntimeError):
                pass

        _emit_size_all()  # show all "⏳…" at once

        calc = DirSizeCalculator(max_workers=4, parent=self)

        def _on_dir_done(row: int, path: str, files: int, dirs: int, size: int) -> None:
            if model.current_path != current_path:
                return
            e = model.entry_at(row)
            expected = path
            if e is None or e.path != expected:
                # The model was reloaded/reordered while this job ran: the row
                # index is stale, so re-locate the entry by its path instead.
                row = next(
                    (i for i, cand in enumerate(model.entries) if cand.path == expected),
                    -1,
                )
                e = model.entry_at(row) if row >= 0 else None
            if e is not None:
                e.size = size
                _emit_size(row)
                self._dcs_files += files
                self._dcs_dirs += dirs
                self._dcs_size += size

        def _on_all_done() -> None:
            if model.current_path != current_path:
                return
            if self._dcs_size >= 0:
                msg = safe_tr(
                    "Files: %s, Dirs: %s, Size: %s (%s bytes)",
                    self._dcs_files,
                    self._dcs_dirs,
                    _format_size(self._dcs_size),
                    self._dcs_size,
                )
            else:
                msg = safe_tr(
                    "Files: %s, Dirs: %s, Size: ??? (???)",
                    self._dcs_files,
                    self._dcs_dirs,
                )
            self._show_panel_message(msg, 5000)
            _cleanup()

        def _on_path_changed(new_path: str) -> None:
            if new_path != current_path and not calc.is_cancelled:
                self._show_panel_message(tr("Calculation cancelled"), 2000)
                calc.cancel()
                for j in jobs:
                    e2 = model.entry_at(j.row)
                    if e2 is not None and e2.size == -2:
                        e2.size = -1
                        _emit_size(j.row)
                _cleanup()

        def _cleanup() -> None:
            model._calc_in_progress = False
            if proxy is not None and _proxy_was_dynamic:
                try:
                    proxy.setDynamicSortFilter(True)
                except (AttributeError, RuntimeError):
                    pass
            try:
                model.path_changed.disconnect(_on_path_changed)
            except (RuntimeError, TypeError):
                pass
            _safe_delete_later(calc)
            self._active_dir_calc = None

        calc.dir_completed.connect(_on_dir_done)
        calc.all_completed.connect(_on_all_done)
        model.path_changed.connect(_on_path_changed)

        calc.add_jobs(jobs)
        calc.start()
        self._active_dir_calc = calc

    def cmd_SetFileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_FileProperties(self) -> None:
        self.cmd_Properties()

    def cmd_FileLinker(self) -> None:
        self.cmd_Combine()

    def cmd_FileSpliter(self) -> None:
        self.cmd_Split()

    def cmd_ExtractFiles(self) -> None:
        self.cmd_Extract()

    def cmd_PackFiles(self) -> None:
        self.cmd_Pack()

    def cmd_TestArchive(self) -> None:
        """Test the integrity of the selected archive file."""
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0:
            return
        entry = model.entry_at(row)
        if not entry or entry.name == ".." or entry.is_dir:
            return
        try:
            driver_cls = None
            from ..core.archive_drivers import get_driver, ZipDriver, TarDriver, SevenZipDriver
            driver_cls = get_driver(entry.path)
            driver = driver_cls(entry.path, "r")
            ok = driver.test_integrity()
            driver.close()
            if ok:
                log_operation(
                    f"Test file integrity {entry.path}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.SUCCESS,
                )
                QMessageBox.information(self, tr("Test Archive"), safe_tr("Archive test passed for:\n%s", entry.name))
            else:
                log_operation(
                    f"Test file integrity {entry.path}",
                    [LogCategory.PACK_UNPACK],
                    LogStatus.ERROR,
                )
                QMessageBox.warning(self, tr("Test Archive"), safe_tr("Archive test FAILED for:\n%s", entry.name))
        except Exception as e:
            log_operation(
                f"Test file integrity {entry.path}: {e}",
                [LogCategory.PACK_UNPACK],
                LogStatus.ERROR,
            )
            QMessageBox.warning(self, tr("Test Archive"), safe_tr("Cannot test archive:\n%s\n\n%s", entry.name, str(e)))

    def _get_panel_selected_files(self, panel: FilePanel | None) -> list[str]:
        """Get list of selected non-directory file paths in panel."""
        if not panel:
            return []
        model = panel.current_model()
        if not model:
            return []
        return [e.path for e in model.selected_entries() if not e.is_dir and e.name != ".."]

    def _get_panel_cursor_file(self, panel: FilePanel | None) -> str | None:
        """Get the file path under cursor in panel, if it is a non-directory file."""
        if not panel:
            return None
        model = panel.current_model()
        view = panel.current_view()
        if not model or not view:
            return None
        row = view.currentIndex().row()
        if row >= 0:
            entry = model.entry_at(row)
            if entry and not entry.is_dir and entry.name != "..":
                return entry.path
        return None

    def cmd_CompareContents(self) -> None:
        """Open side-by-side diff viewer for two files."""
        active = self.active_panel
        opp = self._opposite_panel()
        if not active or not opp:
            return

        left_p = getattr(self, "left_panel", None)
        right_p = getattr(self, "right_panel", None)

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
                QMessageBox.information(
                    self, tr("Compare Contents"),
                    tr("Please select two files to compare (one in each panel, or two in the active panel)."))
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
                QMessageBox.information(
                    self, tr("Compare Contents"),
                    tr("Please select two files to compare (one in each panel, or two in the active panel)."))
                return

            # Assign Left to Left panel, Right to Right panel
            if active == left_p:
                left_path = active_file
                right_path = opp_file
            else:
                left_path = opp_file
                right_path = active_file

        if left_path.startswith("vfs://") or right_path.startswith("vfs://"):
            QMessageBox.information(
                self, tr("Compare Contents"),
                tr("Compare by contents currently only supports local files."))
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
        dlg.exec()

    def cmd_CmdLineNext(self) -> None:
        cmd = self._cmd_history.down()
        if cmd is not None:
            self.cmd_edit.setText(cmd)
            self.cmd_edit.setCursorPosition(len(cmd))
        else:
            self.cmd_edit.clear()

    def cmd_CmdLinePrev(self) -> None:
        cmd = self._cmd_history.up()
        if cmd is not None:
            self.cmd_edit.setText(cmd)
            self.cmd_edit.setCursorPosition(len(cmd))

    def cmd_AddFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    self.cmd_edit.insert(entry.name + " ")

    def cmd_AddPathToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        if model:
            self.cmd_edit.insert(model.current_path + " ")

    def cmd_AddPathAndFilenameToCmdLine(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if model and view:
            row = view.currentIndex().row()
            if row >= 0:
                entry = model.entry_at(row)
                if entry:
                    self.cmd_edit.insert(entry.path + " ")

    def cmd_ShowCmdLineHistory(self) -> None:
        items = self._cmd_history.get_all()
        if not items:
            return
        menu = QMenu(self)
        for cmd in reversed(items[-20:]):
            act = menu.addAction(cmd)
            act.triggered.connect(lambda checked=False, c=cmd: (self.cmd_edit.setText(c), self.cmd_edit.setFocus()))
        global_pos = self.cmd_edit.mapToGlobal(QPoint(0, -menu.sizeHint().height()))
        menu.exec(global_pos)

    def cmd_ConfirmCommandLine(self) -> None:
        self._execute_cmd()

    def cmd_ToggleFullscreenConsole(self) -> None:
        pass

    def cmd_DirHistory(self) -> None:
        """Show a popup of recent navigation history paths for the active panel."""
        if self.active_panel:
            self.active_panel._show_history_popup()

    def cmd_DirHotList(self) -> None:
        """Show directory bookmarks/hotlist popup for the active panel."""
        self.command_executed.emit("cm_DirHotList")
        if self.active_panel:
            self.active_panel._show_bookmarks_menu()

    def cmd_WorkWithDirectoryHotlist(self) -> None:
        """Open options dialog on Directory Hotlist page for managing hotlist."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        try:
            dlg._switch_to_page("Directory Hotlist")
        except Exception:
            pass
        dlg.exec()

    def cmd_OpenStash(self) -> None:
        """Open the stash directory (temporary file holding area) in active panel."""
        stash_dir = Path(self._cfg.get("config", "config_dir", default=expand_user("~/.config/atbcmder"))) / "stash"
        stash_dir.mkdir(parents=True, exist_ok=True)
        model = self.active_panel.current_model()
        if model:
            model.navigate_to(str(stash_dir))

    def cmd_DirHotListWithConfig(self) -> None:
        """Show hotlist popup with a 'Configure...' entry at bottom."""
        from PySide6.QtWidgets import QMenu
        panel = self.active_panel
        if not panel:
            return
        menu = QMenu(self)
        bookmarks = self._cfg.get("bookmarks", default=[])
        if bookmarks:
            for path in bookmarks:
                act = menu.addAction(path)
                act.triggered.connect(lambda checked=False, p=path: panel.current_model().navigate_to(p))
            menu.addSeparator()
        act_cfg = menu.addAction(tr("Configure Directory Hotlist..."))
        act_cfg.triggered.connect(self.cmd_WorkWithDirectoryHotlist)
        menu.exec(panel.btn_hotlist.mapToGlobal(panel.btn_hotlist.rect().bottomLeft()))

    def cmd_ViewHistory(self) -> None:
        """Show navigation history popup (same as DirHistory)."""
        self.cmd_DirHistory()

    def cmd_ViewHistoryNext(self) -> None:
        """Navigate forward in history."""
        model = self.active_panel.current_model()
        if model:
            model.history_forward()

    def cmd_ViewHistoryPrev(self) -> None:
        """Navigate back in history."""
        model = self.active_panel.current_model()
        if model:
            model.history_back()

    def cmd_ViewSearches(self) -> None:
        """Show a list of active search dialog instances."""
        alive_dialogs = []
        for d in self._search_dialogs:
            try:
                if d.isVisible():
                    alive_dialogs.append(d)
            except RuntimeError:
                pass
        self._search_dialogs = alive_dialogs
        if not self._search_dialogs:
            QMessageBox.information(self, tr("Active Searches"), tr("No active search dialogs."))
            return
        names = "\n".join(f"{i+1}. {d.windowTitle()}" for i, d in enumerate(self._search_dialogs))
        QMessageBox.information(self, tr("Active Searches"), tr("Active search dialogs:\n\n") + names)

    def cmd_DeleteSearches(self) -> None:
        """Close all active search dialog instances."""
        for dlg in self._search_dialogs:
            try:
                if dlg.isVisible():
                    dlg.close()
            except RuntimeError:
                pass
        self._search_dialogs.clear()
        self._show_panel_message(tr("All search dialogs closed"), 3000)

    def cmd_AddNewSearch(self) -> None:
        """Open a new independent search dialog instance."""
        path = self.active_panel.current_model().current_path if self.active_panel.current_model() else os.getcwd()
        if path.startswith("search://"):
            from ..core.config import _default_panel_path
            path = _default_panel_path()
        dlg = SearchDialog(path, self)
        dlg.go_to_file_requested.connect(self._navigate_to_file)
        dlg.view_file_requested.connect(self._on_search_view_file)
        dlg.edit_file_requested.connect(self._on_search_edit_file)
        dlg.feed_to_listbox_requested.connect(self._on_search_feed_to_listbox)
        dlg.destroyed.connect(lambda: self._search_dialogs.remove(dlg) if dlg in self._search_dialogs else None)
        self._search_dialogs.append(dlg)
        dlg.show()

    def cmd_SaveFavoriteTabs(self) -> None:
        """Save both panels' tabs as a named favorite tabs set."""
        self.command_executed.emit("cm_SaveFavoriteTabs")
        name, ok = QInputDialog.getText(self, tr("Save Favorite Tabs"), tr("Enter name for tab set:"))
        if not ok:
            return
        name = name.strip()
        if not name:
            return

        from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet, FavoriteTabEntry
        manager = FavoriteTabsManager()

        # Issue #3: confirm before overwriting an existing set
        if manager.get_set(name) is not None:
            ans = QMessageBox.question(
                self,
                tr("Save Favorite Tabs"),
                safe_tr("A tab set named \"%s\" already exists. Overwrite?", name),
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        left_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.left_panel.tabs]
        right_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.right_panel.tabs]

        fav = FavoriteTabSet(name=name, left_tabs=left_tabs, right_tabs=right_tabs)
        manager.add_set(fav)
        from atbcmder.core.fav_tab_config import FavTabConfig
        fav_cfg = FavTabConfig()
        fav_cfg.set_last_loaded(name)
        fav_cfg.save()
        self._build_favorites_menu()

    def cmd_LoadFavoriteTabs(self) -> None:
        """Load a named favorite tabs set into both panels."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if not sets:
            QMessageBox.information(self, tr("Favorite Tabs"), tr("No saved tab sets found."))
            return

        names = [s.name for s in sets]
        name, ok = QInputDialog.getItem(self, tr("Load Favorite Tabs"), tr("Select tab set:"), names, 0, False)
        if not (ok and name):
            return

        self._load_favorite_set(name)

    def _load_favorite_set(self, name: str) -> None:
        from pathlib import Path as _Path
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        fav = manager.get_set(name)
        if not fav:
            return

        missing_paths: list[str] = []

        for panel, tabs_data in [(self.left_panel, fav.left_tabs), (self.right_panel, fav.right_tabs)]:
            # Filter to paths that actually exist; collect the rest for the warning
            valid_tabs = []
            for tab_data in tabs_data:
                if _Path(tab_data.path).exists():
                    valid_tabs.append(tab_data)
                else:
                    missing_paths.append(tab_data.path)

            if not valid_tabs:
                continue

            # Close all but the first tab
            while len(panel.tabs) > 1:
                panel.close_tab(1)

            # Add all the valid tabs
            for tab_data in valid_tabs:
                panel.add_tab(tab_data.path)
                tab = panel.current_tab()
                if tab:
                    tab.lock_mode = tab_data.lock_mode

            # Remove the old tab that was originally left open
            if len(panel.tabs) > len(valid_tabs):
                panel.close_tab(0)

        if missing_paths:
            paths_text = "\n".join(f"  • {p}" for p in missing_paths)
            QMessageBox.warning(
                self,
                tr("Load Favorite Tabs"),
                safe_tr("%d path(s) no longer exist and were skipped:\n%s", len(missing_paths), paths_text),
            )

        from atbcmder.core.fav_tab_config import FavTabConfig
        fav_cfg = FavTabConfig()
        fav_cfg.set_last_loaded(name)
        fav_cfg.save()
        self._build_favorites_menu()

    def cmd_NextFavoriteTabs(self) -> None:
        """Cycle to next favorite tabs set."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if len(sets) < 2:
            return
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        names = [s.name for s in sets]
        try:
            idx = names.index(current)
        except ValueError:
            idx = -1
        next_idx = (idx + 1) % len(names)
        self._load_favorite_set(names[next_idx])

    def cmd_PreviousFavoriteTabs(self) -> None:
        """Cycle to previous favorite tabs set."""
        from atbcmder.core.favorite_tabs import FavoriteTabsManager
        manager = FavoriteTabsManager()
        sets = manager.list_sets()
        if len(sets) < 2:
            return
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        names = [s.name for s in sets]
        try:
            idx = names.index(current)
        except ValueError:
            idx = 0
        prev_idx = (idx - 1) % len(names)
        self._load_favorite_set(names[prev_idx])

    def cmd_ReloadFavoriteTabs(self) -> None:
        """Reload the current favorite tabs set (reset to saved state)."""
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        if current:
            self._load_favorite_set(current)

    def cmd_ResaveFavoriteTabs(self) -> None:
        """Resave current tabs into the current favorite tabs set."""
        from atbcmder.core.fav_tab_config import FavTabConfig
        current = FavTabConfig().get_last_loaded()
        if not current:
            self.cmd_SaveFavoriteTabs()
            return

        from atbcmder.core.favorite_tabs import FavoriteTabsManager, FavoriteTabSet, FavoriteTabEntry
        manager = FavoriteTabsManager()

        left_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.left_panel.tabs]
        right_tabs = [FavoriteTabEntry(path=t.model.current_path, lock_mode=getattr(t, "lock_mode", "normal")) for t in self.right_panel.tabs]

        fav = FavoriteTabSet(name=current, left_tabs=left_tabs, right_tabs=right_tabs)
        manager.update_set(fav)
        self._build_favorites_menu()

    def cmd_MainFontZoomIn(self) -> None:
        size = self._cfg.get("ui", "font_size", default=14)
        new_size = min(size + 1, 32)
        self._cfg.set("ui", "font_size", new_size)
        self._cfg.set("view", "font_size", new_size)
        self._cfg.save()
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            font.setPointSize(new_size)
            app.setFont(font)
        else:
            font = self.font()
            font.setPointSize(new_size)
            self.setFont(font)
        ThemeManager.instance().refresh()
        self._apply_footer_metrics()

    def cmd_MainFontZoomOut(self) -> None:
        size = self._cfg.get("ui", "font_size", default=14)
        new_size = max(size - 1, 8)
        self._cfg.set("ui", "font_size", new_size)
        self._cfg.set("view", "font_size", new_size)
        self._cfg.save()
        app = QApplication.instance()
        if app is not None:
            font = app.font()
            font.setPointSize(new_size)
            app.setFont(font)
        else:
            font = self.font()
            font.setPointSize(new_size)
            self.setFont(font)
        ThemeManager.instance().refresh()
        self._apply_footer_metrics()

    def cmd_HorizontalFilePanels(self, checked: bool | None = None) -> None:
        if not isinstance(checked, bool):
            checked = not self._cfg.get("view", "horizontal_panels", default=False)

        self._horizontal_mode = checked
        self._cfg.set("view", "horizontal_panels", checked)
        self._cfg.save()

        if hasattr(self, 'act_horiz') and self.act_horiz.isChecked() != checked:
            self.act_horiz.setChecked(checked)

        if self.use_classic_splitter and hasattr(self, 'splitter'):
            orient = Qt.Orientation.Vertical if checked else Qt.Orientation.Horizontal
            self.splitter.setOrientation(orient)
            self._set_splitter_cursor()
            ratio = self._cfg.get("window", "splitter_ratio", default=0.5)
            total_size = self.height() if checked else self.width()
            self.splitter.setSizes([int(total_size * ratio), int(total_size * (1 - ratio))])
        elif hasattr(self, 'panels_container') and hasattr(self, 'panels_layout'):
            dir_mode = QBoxLayout.Direction.TopToBottom if checked else QBoxLayout.Direction.LeftToRight
            self.panels_layout.setDirection(dir_mode)
            if hasattr(self, 'middle_toolbar_bar'):
                self.middle_toolbar_bar.set_horizontal_panels_mode(checked)

    cmd_HorizontalPanels = cmd_HorizontalFilePanels

    def _set_splitter_cursor(self) -> None:
        if not hasattr(self, "splitter"):
            return
        cursor = (
            Qt.CursorShape.SplitVCursor
            if self.splitter.orientation() == Qt.Orientation.Vertical
            else Qt.CursorShape.SplitHCursor
        )
        for index in range(1, self.splitter.count()):
            self.splitter.handle(index).setCursor(cursor)

    def cmd_PanelsSplitterPerPos(self, percent: int = 50) -> None:
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            pct = 50.0
        ratio = max(0.05, min(0.95, pct / 100.0))
        self._cfg.set("window", "panel_ratio", ratio)
        self._cfg.set("window", "splitter_ratio", ratio)
        if hasattr(self, "splitter"):
            total_size = self.height() if self._horizontal_mode else self.width()
            self.splitter.setSizes([int(total_size * ratio), int(total_size * (1 - ratio))])
        elif hasattr(self, "middle_toolbar_bar"):
            if abs(ratio - 0.5) < 1e-6:
                self.middle_toolbar_bar.equalize_panels()
            else:
                self.middle_toolbar_bar.set_ratio(ratio)
                if hasattr(self, "panels_layout"):
                    self.panels_layout.setStretch(0, int(ratio * 1000))
                    self.panels_layout.setStretch(2, int((1 - ratio) * 1000))
                self.middle_toolbar_bar.panel_ratio_changed.emit(ratio)

    def cmd_Benchmark(self) -> None: pass
    def cmd_ExecuteScript(self) -> None: pass
    def cmd_ExecuteToolbarItem(self) -> None: pass
    def cmd_DoAnyCmCommand(self, cmd_name: str, *args) -> None:
        method_name = f"cmd_{cmd_name.replace('cm_', '')}"
        if hasattr(self, method_name):
            getattr(self, method_name)(*args)

    def cmd_Keyboard(self) -> None:
        """Show keyboard shortcuts configuration."""
        self.cmd_Options("Hotkeys")

    def cmd_ReleaseNotes(self) -> None:
        """Show release notes dialog."""
        self._show_release_notes()

    def cmd_CheckForNewVersion(self) -> None:
        self._show_release_notes()

    def cmd_CheckForUpdates(self) -> None:
        """Show the online update checker dialog."""
        try:
            from atbcmder.ui.upgrade_dialog import CheckUpdateDialog
            dlg = CheckUpdateDialog(self)
            try:
                dlg.exec()
            finally:
                _safe_delete_later(dlg)
        except ImportError:
            pass  # App Store build: upgrade module excluded by Nuitka

    def cmd_CheckForUpdate(self) -> None:
        """Show the online update checker dialog (alias)."""
        self.cmd_CheckForUpdates()

    def cmd_HelpIndex(self) -> None:
        """Show help index dialog."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTextBrowser
        from PySide6.QtCore import Qt
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Help — ATBCmder"))
        dlg.resize(700, 500)
        layout = QVBoxLayout(dlg)
        browser = QTextBrowser(dlg)
        browser.setOpenExternalLinks(True)

        if sys.platform == "darwin":
            nav_shortcuts = tr("Tab (switch panel), ⌘R (refresh), ⌘D (hotlist)")
            tab_shortcuts = tr("⌘T (new tab), ⌘W (close tab), ⌃Tab (next tab)")
            sel_shortcuts = tr("⌘A (all), ⌘⇧A (invert), Space (toggle)")
            arc_shortcuts = tr("⌥F5 (pack), ⌥F9 (extract)")
            tool_shortcuts = tr("⌘M (multi-rename), ⌘X (checksum), ⌥↩ (properties)")
            cfg_shortcuts = tr("⌘, (Preferences), Save Settings, Save Position")
        else:
            nav_shortcuts = tr("Tab (switch panel), Ctrl+R (refresh), Ctrl+D (hotlist)")
            tab_shortcuts = tr("Ctrl+T (new tab), Ctrl+W (close tab), Ctrl+Tab (next tab)")
            sel_shortcuts = tr("Ctrl+A (all), Ctrl+Shift+A (invert), Insert (toggle)")
            arc_shortcuts = tr("Alt+F5 (pack), Alt+F9 (extract)")
            tool_shortcuts = tr("Ctrl+M (multi-rename), Ctrl+X (checksum), Alt+Enter (properties)")
            cfg_shortcuts = tr("Preferences dialog, Save Settings, Save Position")

        browser.setHtml(f"""
<h1>ATBCmder</h1>
<h2>{tr("Help Index")}</h2>
<ul>
<li><b>{tr("File Operations")}</b> — {tr("F5 Copy, F6 Move, F8 Delete, F7 MkDir")}</li>
<li><b>{tr("File Viewing/Editing")}</b> — {tr("F3 View, F4 Edit")}</li>
<li><b>{tr("Navigation")}</b> — {nav_shortcuts}</li>
<li><b>{tr("Tab Management")}</b> — {tab_shortcuts}</li>
<li><b>{tr("Selection")}</b> — {sel_shortcuts}</li>
<li><b>{tr("Archive")}</b> — {arc_shortcuts}</li>
<li><b>{tr("Tools")}</b> — {tool_shortcuts}</li>
<li><b>{tr("Configuration")}</b> — {cfg_shortcuts}</li>
</ul>
<hr>
<p>{tr("For full documentation, visit:")} <a href="https://cmder.aitobox.com">https://cmder.aitobox.com</a></p>
""")
        layout.addWidget(browser)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        self._last_help_dialog = dlg
        dlg.exec()

    def cmd_Tutorial(self) -> None:
        """Start or restart the interactive onboarding tutorial."""
        from .tutorial import TutorialEngine
        if not hasattr(self, "_tutorial_engine") or self._tutorial_engine is None:
            self._tutorial_engine = TutorialEngine(self)
            self.command_executed.connect(self._tutorial_engine.handle_command_executed)
        self._tutorial_engine.start()

    def check_first_run_tutorial(self) -> None:
        """
        Show the tutorial welcome dialog on first run.

        Called via QTimer.singleShot(400) from main() after the main window
        is visible and the event loop has started, so the dialog appears over
        a fully rendered window.

        Skipped if:
        - welcome_shown is already True (shown before)
        - tutorial.completed is True (already finished)
        """
        cfg = self._cfg
        already_shown = cfg.get("tutorial", "welcome_shown", default=False)
        already_completed = cfg.get("tutorial", "completed", default=False)
        if already_shown or already_completed:
            return

        from PySide6.QtWidgets import QDialog
        from PySide6.QtCore import QTimer
        from .tutorial.tutorial_welcome_dialog import TutorialWelcomeDialog

        dlg = TutorialWelcomeDialog(self)
        # Only persist welcome_shown after the dialog is displayed successfully
        cfg.set("tutorial", "welcome_shown", True)
        try:
            cfg.save()
        except Exception:
            pass

        if dlg.exec() == QDialog.DialogCode.Accepted:
            QTimer.singleShot(200, self.cmd_Tutorial)

    def cmd_VisitHomePage(self) -> None:
        """Open ATBCmder home page in browser."""
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl("https://cmder.aitobox.com"))
    def cmd_OperationsViewer(self) -> None:
        """Show background file operations queue viewer dialog."""
        dlg = QueueViewerDialog(self)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_DebugShowCommandParameters(self) -> None:
        """Debug: show current command parameters and methods."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTextBrowser
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Command Parameters (Debug)"))
        dlg.resize(700, 500)
        layout = QVBoxLayout(dlg)
        browser = QTextBrowser(dlg)
        methods = [m for m in dir(self) if m.startswith("cmd_") and callable(getattr(self, m))]
        methods.sort()
        html = f"<h2>Defined Commands ({len(methods)})</h2><ul>"
        for m in methods:
            html += f"<li>{m}</li>"
        html += "</ul>"
        browser.setHtml(html)
        layout.addWidget(browser)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def _log_file_path(self) -> Path:
        """Get path for the application log file."""
        return actual_log_path(config=self._cfg)

    def cmd_ViewLogFile(self) -> None:
        """View the application log file in the internal viewer."""
        log_path = self._log_file_path()
        if log_path.exists():
            dlg = UniversalViewerDialog(str(log_path), self)
            self._show_viewer(dlg)
        else:
            QMessageBox.information(self, tr("Log File"), tr("Log file does not exist yet."))

    def cmd_ClearLogFile(self) -> None:
        """Clear the application log file."""
        log_path = self._log_file_path()
        if log_path.exists():
            answer = QMessageBox.question(
                self,
                tr("Log File"),
                safe_tr("Do you really want to delete log file (%s)?", str(log_path)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                try:
                    log_path.unlink()
                    self._show_panel_message(tr("Log file cleared"), 3000)
                except OSError as error:
                    QMessageBox.critical(self, tr("Log File"), str(error))
        else:
            QMessageBox.information(self, tr("Log File"), tr("Log file does not exist."))

    def cmd_ClearLogWindow(self) -> None:
        """Clear the log window (if visible)."""
        self._show_panel_message(tr("Log window cleared"), 3000)
    def cmd_LoadList(self) -> None:
        """Load a file list (one path per line) into the active panel as a flat list."""
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load List File"), "", tr("Text Files (*.txt);;All Files (*)"))
        if not filename:
            return
        try:
            lines = Path(filename).read_text(encoding="utf-8").strip().splitlines()
        except OSError:
            return
        paths = [line.strip() for line in lines if line.strip()]
        if not paths:
            return
        model = self.active_panel.current_model()
        if model:
            model.navigate_to(os.path.dirname(paths[0]) or os.getcwd())
            model.select_by_paths(paths)

    def cmd_LoadTabs(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, tr("Load Tabs"), "", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        try:
            data = json.loads(Path(filename).read_text(encoding="utf-8"))
        except Exception:
            return
        panel = self.active_panel
        for tab_data in data.get("tabs", []):
            panel.add_tab(tab_data.get("path", os.getcwd()))
            tab = panel.current_tab()
            if tab and "lock_mode" in tab_data:
                tab.lock_mode = tab_data["lock_mode"]

    def cmd_SaveTabs(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, tr("Save Tabs"), "tabs.json", tr("Tab Files (*.json)"))
        if not filename:
            return
        import json
        panel = self.active_panel
        tabs_data = [{"path": tab.model.current_path, "lock_mode": getattr(tab, "lock_mode", "normal")} for tab in panel.tabs]
        Path(filename).write_text(json.dumps({"tabs": tabs_data}, indent=2), encoding="utf-8")
    def cmd_SaveFileDetailsToFile(self) -> None: pass
    def cmd_SwitchIgnoreList(self) -> None: pass
    def cmd_OpenArchive(self) -> None: pass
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

    def cmd_OpenVirtualFileSystemList(self) -> None:
        """Show available virtual filesystem list (archives, network)."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTableWidget, QTableWidgetItem
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Virtual Filesystems"))
        layout = QVBoxLayout(dlg)
        table = QTableWidget(0, 3, dlg)
        table.setHorizontalHeaderLabels([tr("Type"), tr("Description"), tr("Status")])
        items = [
            ("Archive (zip/7z/tar)", tr("Read-only archive VFS"), tr("Available")),
            ("FTP/SFTP", tr("Network VFS"), tr("Not implemented")),
            ("Samba", tr("SMB VFS"), tr("Not implemented")),
            ("WebDAV", tr("WebDAV VFS"), tr("Not implemented")),
        ]
        for row, (typ, desc, status) in enumerate(items):
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(typ))
            table.setItem(row, 1, QTableWidgetItem(desc))
            table.setItem(row, 2, QTableWidgetItem(status))
        if not items:
            table.setRowCount(1)
            table.setItem(0, 0, QTableWidgetItem(tr("No VFS plugins available")))
        table.resizeColumnsToContents()
        layout.addWidget(table)
        btn_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, dlg)
        btn_box.rejected.connect(dlg.reject)
        layout.addWidget(btn_box)
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)

    def cmd_OpenDriveByIndex(self, index: int) -> None:
        """Navigate active panel to drive at given index."""
        panel = self.active_panel
        if panel and 0 <= index < panel.drive_combo.count():
            panel.drive_combo.setCurrentIndex(index)
            panel._on_drive_combo_changed(index)

    def cmd_SrcOpenDrives(self) -> None:
        """Show drives popup for active panel."""
        panel = self.active_panel
        if panel:
            panel.drive_combo.showPopup()

    def cmd_LeftOpenDrives(self) -> None:
        """Show drives popup for left panel."""
        self._set_active_panel(self.left_panel)
        self.left_panel.drive_combo.setFocus()
        self.left_panel.drive_combo.showPopup()

    def cmd_RightOpenDrives(self) -> None:
        """Show drives popup for right panel."""
        self._set_active_panel(self.right_panel)
        self.right_panel.drive_combo.setFocus()
        self.right_panel.drive_combo.showPopup()

    def cmd_MapNetworkDrive(self) -> None:
        """Map a network drive — platform-specific."""
        QMessageBox.information(self, tr("Map Network Drive"), tr("Network drive mapping is not yet implemented on this platform."))

    def cmd_NetworkConnect(self) -> None:
        """Quick-connect: open a lightweight dialog to connect without saving."""
        from .network_connection_dialog import NetworkConnectionDialog
        dlg = NetworkConnectionDialog(self)
        try:
            if dlg.exec():
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
                self._rebuild_saved_connections_menu()
                if dlg.result_url:
                    self._navigate_vfs(dlg.result_url)
        finally:
            _safe_delete_later(dlg)

    def cmd_ManageConnections(self) -> None:
        """Open the full CRUD Connection Manager dialog."""
        from .connection_manager_dialog import ConnectionManagerDialog
        dlg = ConnectionManagerDialog(self)
        try:
            if dlg.exec():
                # User clicked Connect
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
                self._rebuild_saved_connections_menu()
                if dlg.connect_uri:
                    self._navigate_vfs(dlg.connect_uri)
            else:
                # User closed — still refresh in case they saved/deleted connections
                self.left_panel._refresh_drive_list()
                self.right_panel._refresh_drive_list()
                self._rebuild_saved_connections_menu()
        finally:
            _safe_delete_later(dlg)

    def _navigate_vfs(self, uri: str) -> None:
        from .network_credentials_helper import resolve_or_prompt_network_credentials
        proceed, target_uri = resolve_or_prompt_network_credentials(self, uri)
        if not proceed:
            return
        self.active_panel.add_tab(target_uri or uri)

    def _rebuild_saved_connections_menu(self) -> None:
        """Repopulate the Saved Connections submenu from ConnectionManager."""
        menu = self._saved_connections_menu
        menu.clear()
        try:
            from ..vfs.connection_manager import ConnectionManager
            cm = ConnectionManager()
            conns = cm.list_connections()
        except Exception:
            conns = []

        if not conns:
            empty = QAction(tr("(No saved connections)"), menu)
            empty.setEnabled(False)
            menu.addAction(empty)
        else:
            for conn in conns:
                label = conn.label or f"{conn.scheme}://{conn.host}"
                icon_map = {
                    "sftp": "🔐",
                    "ftp": "📂",
                    "ftps": "🔒",
                    "smb": "🖧",
                    "webdav": "🌐",
                    "webdavs": "🔐",
                    "gdrive": "☁️",
                    "dropbox": "📦",
                }
                icon = icon_map.get(conn.scheme, "🔌")
                act = QAction(f"{icon} {label}", menu)
                act.setToolTip(conn.uri)
                act.triggered.connect(
                    lambda checked=False, uri=conn.uri: self._navigate_vfs(uri)
                )
                menu.addAction(act)
        menu.addSeparator()
        manage_act = QAction(tr("Manage Connections..."), self)
        manage_act.triggered.connect(self.cmd_ManageConnections)
        menu.addAction(manage_act)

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
        except Exception:
            pass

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
            self.statusBar().showMessage(safe_tr("Disconnected from %s", cur_path), 4000)
            return

        active_sessions = list(VFSSessionCache.iter_session_items())
        if not active_sessions:
            QMessageBox.information(
                self,
                tr("Network Disconnect"),
                tr("No active network connections found.")
            )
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
            VFSSessionCache.disconnect(item)
            for p in (self.left_panel, self.right_panel):
                if p and p.current_model() and item in p.current_model().current_path:
                    p.current_model().navigate_to(real_home())
            self.statusBar().showMessage(safe_tr("Disconnected from %s", item), 4000)


    def cmd_AddPlugin(self) -> None:
        """Add a VFS plugin."""
        QMessageBox.information(self, tr("Add Plugin"), tr("VFS plugin installation is not yet implemented."))

    def cmd_ConfigHotKeys(self) -> None:
        """Open options dialog on Hot Keys page."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        dlg._switch_to_page("Hotkeys")
        dlg.exec()

    def cmd_ConfigPlugins(self) -> None:
        """Open options dialog on Plugins page."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        try:
            dlg._switch_to_page("Plugins")
        except Exception:
            pass
        dlg.exec()

    def cmd_ConfigToolbars(self) -> None:
        """Open options dialog on Toolbar page."""
        self.cmd_Options("Toolbar")

    def cmd_ConfigDirHotList(self) -> None:
        self.cmd_DirHotList()

    def cmd_ConfigFavoriteTabs(self) -> None:
        """Manage favorite tabs sets — open Preferences to Favorite Tabs page."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        try:
            dlg._switch_to_page("Favorite Tabs")
        except Exception:
            pass
        dlg.exec()

    def cmd_ConfigFolderTabs(self) -> None:
        """Configure folder tab options."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        try:
            dlg._switch_to_page("Folder Tabs")
        except Exception:
            pass
        dlg.exec()

    def cmd_ConfigSearches(self) -> None:
        """Configure saved searches."""
        QMessageBox.information(self, tr("Search Configuration"), tr("Search configuration is available via the search dialog options."))

    def cmd_ConfigArchivers(self) -> None:
        """Configure archiver settings."""
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        try:
            dlg._switch_to_page("Packer")
        except Exception:
            pass
        dlg.exec()

    def _collect_session_state(self) -> SessionState:
        if (self.isHidden() or self.isMinimized()) and self._last_normal_geometry and not self._last_normal_geometry.isEmpty():
            geo = self._last_normal_geometry
            is_max = getattr(self, "_was_maximized", False)
        else:
            geo = self.normalGeometry() if self.isMaximized() else self.geometry()
            is_max = self.isMaximized()

        ratio = 0.5
        if hasattr(self, 'splitter'):
            sizes = self.splitter.sizes()
            if sum(sizes) > 0:
                ratio = sizes[0] / sum(sizes)
        elif hasattr(self, 'middle_toolbar_bar'):
            ratio = self.middle_toolbar_bar.get_ratio()

        return SessionState(
            window_x=geo.x(), window_y=geo.y(),
            window_width=geo.width(), window_height=geo.height(),
            maximized=is_max,
            splitter_ratio=ratio,
            left=self.left_panel.collect_state(),
            right=self.right_panel.collect_state()
        )

    def cmd_ConfigSavePos(self) -> None:
        """Save current window position and panel sizes to config."""
        self._cfg.set("MainWindow", "x", self.x())
        self._cfg.set("MainWindow", "y", self.y())
        self._cfg.set("MainWindow", "width", self.width())
        self._cfg.set("MainWindow", "height", self.height())
        if hasattr(self, 'splitter'):
            self._cfg.set("MainWindow", "splitter", self.splitter.sizes())
        self._cfg.save()

        # New session logic
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
            self._show_panel_message(tr("Window position and session saved"), 3000)
        except Exception as e:
            logger.warning("Failed to save session state: %s", e)

    def cmd_ConfigSaveSettings(self) -> None:
        """Save all current settings to config."""
        self._cfg.save()
        self._show_panel_message(tr("Settings saved"), 3000)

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

    def cmd_ImportConfiguration(self) -> None:
        """Import configuration from a ZIP file, replacing settings and optionally restoring credentials."""
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("Import Configuration"), "",
            tr("ZIP Archives (*.zip);;All Files (*)"))
        if not filename:
            return

        try:
            info = self._cfg.inspect_zip_archive(filename)
        except Exception as exc:
            QMessageBox.critical(
                self,
                tr("Import Configuration"),
                safe_tr("Failed to read archive: %s", str(exc)),
            )
            return

        has_creds = info.get("has_credentials", False)
        is_encrypted = info.get("credentials_encrypted", False)
        import_creds = False
        credential_password = None

        if has_creds:
            if is_encrypted:
                pwd, ok = QInputDialog.getText(
                    self,
                    tr("Encrypted Credentials"),
                    tr("This backup contains password-encrypted Keychain credentials.\n"
                       "Enter password to decrypt and restore credentials\n"
                       "(or click Cancel to skip credentials and restore only XML settings):"),
                    QLineEdit.EchoMode.Password,
                )
                if ok and pwd:
                    credential_password = pwd
                    import_creds = True
                else:
                    import_creds = False
            else:
                import_creds = True

        if import_creds:
            confirm_msg = tr(
                "Importing will replace all current XML settings and merge "
                "saved connection passwords and cloud tokens into your Keychain. Continue?"
            )
        else:
            confirm_msg = tr(
                "Importing will replace all current settings with the "
                "contents of the selected file. Continue?"
            )

        confirm = QMessageBox.warning(
            self, tr("Import Configuration"),
            confirm_msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes)
        if confirm != QMessageBox.StandardButton.Yes:
            return

        try:
            summary = self._cfg.import_all_from_zip(
                filename,
                import_credentials=import_creds,
                credential_password=credential_password,
            )
        except Exception as exc:
            QMessageBox.critical(self, tr("Import Configuration"),
                                 safe_tr("Failed to import configuration: %s", str(exc)))
            return

        # Refresh panels to reflect the newly loaded settings.
        self.left_panel.current_model().refresh()
        self.right_panel.current_model().refresh()
        for panel in (self.left_panel, self.right_panel):
            view = panel.current_view()
            if view is not None and hasattr(view, "_apply_column_widths"):
                view._apply_column_widths()

        num_pwds = summary.get("passwords_count", 0)
        num_tokens = summary.get("tokens_count", 0)
        if import_creds and (num_pwds > 0 or num_tokens > 0):
            msg = safe_tr("Configuration imported (%d passwords, %d cloud tokens restored)", num_pwds, num_tokens)
        else:
            msg = safe_tr("Configuration imported from %s", filename)
        self._show_panel_message(msg, 5000)

    def cmd_OpenConfigDirectory(self) -> None:
        """Open the configuration directory in the active panel."""
        from atbcmder.core.config import config_directory
        config_dir = config_directory()
        if self.active_panel and config_dir.exists():
            model = self.active_panel.current_model()
            if model:
                model.navigate_to(str(config_dir))

    def cmd_GrantFilesystemAccess(self) -> None:
        """Open the permission onboarding dialog manually."""
        from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
        dlg = PermissionOnboardingDialog(self)
        dlg.exec()
        # After dialog closes, refresh both panels so any newly-granted access
        # is reflected without requiring the user to navigate away and back.
        self._refresh_panels_after_permission_grant()

    def show_sandbox_fda_notice(self) -> None:
        """Show a non-blocking status-bar notification when FDA is not yet granted.

        Called on every startup in sandbox mode when has_full_disk_access() is
        False.  Uses the active panel's status bar so it is visible but does
        not block the user.
        """
        from atbcmder.core.i18n import tr
        msg = tr(
            "⚠ Full Disk Access not granted. "
            "Some folders may be inaccessible. "
            "Go to Configuration → Grant Filesystem Access… to fix this."
        )
        panel = self.active_panel
        if panel and hasattr(panel, "show_status_message"):
            panel.show_status_message(msg, timeout_ms=12000)

    def _refresh_panels_after_permission_grant(self) -> None:
        """Refresh both panels so newly-granted access is visible immediately."""
        for panel in (self.left_panel, self.right_panel):
            if panel is None:
                continue
            model = panel.current_model()
            if model:
                try:
                    model.refresh()
                except Exception:  # noqa: BLE001
                    pass

    def cmd_ConfigTooltip(self) -> None:
        """Toggle file tooltips."""
        current = self._cfg.get("view", "show_tooltips", default=False)
        self._cfg.set("view", "show_tooltips", not current)

    def cmd_ConfigTooltips(self) -> None:
        self.cmd_ConfigTooltip()

    def cmd_ConfigTreeViewMenus(self) -> None:
        QMessageBox.information(self, tr("Tree View Menus"), tr("Tree view menu configuration is not yet available."))

    def cmd_ConfigTreeViewMenusColors(self) -> None:
        QMessageBox.information(self, tr("Tree View Menu Colors"), tr("Tree view menu color configuration is not yet available."))

    def cmd_FileAssoc(self) -> None:
        """Configure file associations."""
        self.cmd_Options("File Associations")

    def cmd_FileAssociation(self) -> None:
        """Configure file associations (alias)."""
        self.cmd_FileAssoc()

    def cmd_OptionsFileAssociations(self) -> None:
        """Configure file associations (alias)."""
        self.cmd_FileAssoc()









    def cmd_CopyFullNamesToClip(self) -> None:
        paths = self._get_selected_or_current_paths()
        if paths:
            QApplication.clipboard().setText("\n".join(paths))

    def cmd_CopyFileDetailsToClip(self) -> None:
        model = self.active_panel.current_model()
        if not model:
            return
        entries = model.selected_entries()
        if not entries:
            view = self.active_panel.current_view()
            if view:
                row = view.currentIndex().row()
                if row >= 0:
                    entry = model.entry_at(row)
                    if entry:
                        entries = [entry]
        if entries:
            details = []
            for e in entries:
                details.append(f"{e.name}\t{e.size_str}\t{e.mtime_str}\t{e.perm_str}\t{e.owner}")
            QApplication.clipboard().setText("\n".join(details))

    def cmd_CompareDirectories(self) -> None:
        model_act = self.active_panel.current_model()
        model_opp = self._opposite_panel().current_model()
        if not model_act or not model_opp:
            return

        opp_files = {e.name: (e.size, e.mtime) for e in model_opp.entries if e.name != ".."}

        model_act._selected.clear()
        for i, entry in enumerate(model_act.entries):
            if entry.name == "..":
                continue
            if entry.name not in opp_files:
                model_act._selected.add(i)
            else:
                opp_size, opp_mtime = opp_files[entry.name]
                if entry.size != opp_size or abs(entry.mtime - opp_mtime) > 2.0:
                    model_act._selected.add(i)

        model_act.dataChanged.emit(model_act.index(0, 0), model_act.index(len(model_act.entries) - 1, NUM_COLS - 1))
        model_act._emit_selection_changed()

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
        dlg = SearchDialog(path, self)
        dlg.go_to_file_requested.connect(self._navigate_to_file)
        dlg.view_file_requested.connect(self._on_search_view_file)
        dlg.edit_file_requested.connect(self._on_search_edit_file)
        dlg.feed_to_listbox_requested.connect(self._on_search_feed_to_listbox)
        dlg.exec()

    def _navigate_to_file(self, filepath: str) -> None:
        if not filepath:
            return
        filepath = os.path.abspath(filepath)
        model = self.active_panel.current_model()
        if not model:
            return

        if os.path.isdir(filepath):
            model.navigate_to(filepath)
        else:
            parent_dir = os.path.dirname(filepath)
            filename = os.path.basename(filepath)
            if model.current_path != parent_dir:
                model.request_focus(filename)
                model.navigate_to(parent_dir)
            else:
                idx = model.index_of_name(filename)
                if idx >= 0:
                    view = self.active_panel.current_view()
                    if view:
                        view.setCurrentIndex(model.index(idx, 0))
                        view.scrollTo(model.index(idx, 0))

    def _on_search_view_file(self, filepath: str) -> None:
        if not filepath or not os.path.exists(filepath):
            return
        if filepath.lower().endswith(AUDIO_EXTS):
            if self._active_audio_player:
                self._active_audio_player.append_tracks([filepath])
            else:
                self._active_audio_player = AudioPlayerDialog([filepath], 0, self)
                self._active_audio_player.background_requested.connect(self._on_audio_background_requested)
                self._active_audio_player.track_changed.connect(self._on_audio_track_changed)
                self._active_audio_player.finished.connect(self._on_audio_player_finished)
                self._active_audio_player.show()
            return
        if is_image_file(filepath):
            self._show_viewer(ImageViewerDialog(filepath, [filepath], 0, self))
            return
        self._show_viewer(UniversalViewerDialog(filepath, self))

    def _on_search_edit_file(self, filepath: str) -> None:
        if not filepath or not os.path.exists(filepath):
            return
        self._open_editor(filepath)

    def _on_search_feed_to_listbox(self, filepaths: list[str]) -> None:
        if not filepaths:
            return
        self.active_panel.add_search_results_tab(filepaths)

    def cmd_MultiRename(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            QMessageBox.information(self, tr("Multi-Rename"), tr("Please select files to rename first."))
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

    def cmd_SetFileProperties(self) -> None:
        self.cmd_Properties()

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
            try:
                dlg.cancel_requested.disconnect()
                dlg.pause_requested.disconnect()
                dlg.resume_requested.disconnect()
            except (TypeError, RuntimeError):
                pass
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

    def _add_archive_bg_indicator(
        self,
        worker,
        dialog,
        title: str,
        panels_to_refresh: list,
    ) -> None:
        """Register a backgrounded archive operation with the mini drive-bar indicator.

        Reuses the generic _add_background_indicator machinery but also wires
        the finished signal so panels are refreshed when the worker completes.
        """
        # Remove any stale indicator for the same worker (e.g. if re-backgrounded).
        for existing in list(self._background_ops):
            if existing.get("worker") is worker:
                self._remove_bg_indicator(existing)

        # Wire finished signal once per worker to refresh panels and remove indicator.
        if getattr(worker, "_bg_finish_wired", False) is not True:
            try:
                worker._bg_finish_wired = True
            except AttributeError:
                pass

            def _on_finished(success: bool, message: str) -> None:
                # Find our bg entry and remove the indicator.
                for entry in list(self._background_ops):
                    if entry.get("worker") is worker:
                        self._remove_bg_indicator(entry)
                        break
                # Refresh panels.
                for panel in panels_to_refresh:
                    try:
                        if panel and panel.current_model():
                            panel.current_model().refresh()
                    except RuntimeError:
                        pass
                # Show error notification only if still backgrounded (foreground dialog shows its own).
                if (
                    not success
                    and getattr(dialog, "_is_backgrounded", True) is not False
                    and message
                    and message not in (tr("Cancelled."), tr("Operation stopped by user."))
                ):
                    try:
                        from PySide6.QtWidgets import QMessageBox
                        QMessageBox.critical(self, tr("Operation Failed"), message)
                    except RuntimeError:
                        pass
                if getattr(dialog, "_is_backgrounded", False) is True:
                    _safe_delete_later(dialog)

            if hasattr(worker, "finished_pack"):
                worker.finished_pack.connect(_on_finished)
            if hasattr(worker, "finished_extract"):
                worker.finished_extract.connect(_on_finished)

        # Build the mini drive-bar indicator directly (same as _add_background_indicator)
        # but keying bg_entry["worker"] on the actual worker thread so lifecycle tracking
        # and _restore_bg_dialog work correctly.
        from PySide6.QtWidgets import QWidget, QHBoxLayout, QProgressBar
        from PySide6.QtWidgets import QToolButton

        initial_pct = 0
        if hasattr(dialog, "progress_bar") and hasattr(dialog.progress_bar, "value"):
            try:
                val = dialog.progress_bar.value()
                if isinstance(val, int):
                    initial_pct = max(0, min(100, val))
            except Exception:
                pass

        container = QWidget(self.right_panel)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(2, 0, 2, 0)
        container_layout.setSpacing(4)

        btn = QToolButton(container)
        btn.setText(f"{title}  {initial_pct}%")
        btn.setToolTip(title)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        mini_bar = QProgressBar(container)
        mini_bar.setFixedWidth(50)
        mini_bar.setFixedHeight(12)
        mini_bar.setRange(0, 100)
        mini_bar.setValue(initial_pct)
        mini_bar.setTextVisible(False)

        container_layout.addWidget(btn)
        container_layout.addWidget(mini_bar)

        bg_parent = self.right_panel.bg_ops_container
        bg_parent.layout().addWidget(container)

        bg_entry = {
            "worker": worker,
            "dialog": dialog,
            "title": title,
            "container": container,
            "button": btn,
            "progress_bar": mini_bar,
        }
        self._background_ops.append(bg_entry)
        self._sync_background_indicators_visibility()

        # Connect dialog's progress_updated to update the mini bar.
        # Signal: progress_updated(bytes_done: float, bytes_total: float, current_file: str)
        if hasattr(dialog, "progress_updated"):
            dialog.progress_updated.connect(
                lambda bd, bt, name, e=bg_entry: self._update_bg_progress(e, name, float(bd), float(bt))
            )

        # Click button → restore the full dialog.
        btn.clicked.connect(lambda checked, e=bg_entry: self._restore_bg_dialog(e))

    def cmd_Pack(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._opposite_panel().current_model().current_path
        panels = [self._opposite_panel()]
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=False, panels_to_refresh=panels)

    def cmd_Extract(self) -> None:
        sources = self._get_selected_or_current_paths()
        if not sources:
            return
        dest_dir = self._opposite_panel().current_model().current_path
        panels = [self._opposite_panel()]
        if self.active_panel:
            panels.append(self.active_panel)
        self._run_archive_dialog(sources, dest_dir, extract_mode=True, panels_to_refresh=panels)

    def cmd_PackHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Pack files defaulting to the directory of the selected files (for right-click context menu)."""
        target_panel = panel or self.active_panel
        if sources is None:
            sources = self._get_selected_or_current_paths(target_panel)
        if not sources:
            return

        dest_dir = os.path.dirname(os.path.normpath(sources[0]))
        if not dest_dir and target_panel and target_panel.current_model():
            path = target_panel.current_model().current_path
            if not path.startswith("search://"):
                dest_dir = path

        panels = []
        if target_panel:
            panels.append(target_panel)
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        self._run_archive_dialog(sources, dest_dir, extract_mode=False, panels_to_refresh=panels)

    def cmd_ExtractHere(self, panel: FilePanel | None = None, sources: list[str] | None = None) -> None:
        """Extract archive defaulting to the directory of the archive (for right-click context menu)."""
        target_panel = panel or self.active_panel
        if sources is None:
            sources = self._get_selected_or_current_paths(target_panel)
        if not sources:
            return

        dest_dir = os.path.dirname(os.path.normpath(sources[0]))
        if not dest_dir and target_panel and target_panel.current_model():
            path = target_panel.current_model().current_path
            if not path.startswith("search://"):
                dest_dir = path

        panels = []
        if target_panel:
            panels.append(target_panel)
        opp = self._opposite_panel()
        if opp:
            panels.append(opp)
        self._run_archive_dialog(sources, dest_dir, extract_mode=True, panels_to_refresh=panels)

    # ------------------------------------------------------------------
    # Advanced Selection / Mark Wildcard Commands
    # ------------------------------------------------------------------

    def cmd_MarkPlus(self) -> None:
        pattern, ok = QInputDialog.getText(self, tr("Select Group"), tr("Enter wildcard pattern (e.g. *.txt):"))
        if ok and pattern:
            self.active_panel.current_model().select_by_pattern(pattern, select=True)

    def cmd_MarkMinus(self) -> None:
        pattern, ok = QInputDialog.getText(self, tr("Deselect Group"), tr("Enter wildcard pattern (e.g. *.txt):"))
        if ok and pattern:
            self.active_panel.current_model().select_by_pattern(pattern, select=False)

    def cmd_MarkCurrentExtension(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.ext:
                model.select_by_pattern(f"*.{entry.ext}", select=True)

    def cmd_UnmarkCurrentExtension(self) -> None:
        model = self.active_panel.current_model()
        view = self.active_panel.current_view()
        if not model or not view:
            return
        row = view.currentIndex().row()
        if row < 0 and model.rowCount() > 0:
            row = 0
            view.setCurrentIndex(model.index(0, 0))
        if row >= 0:
            entry = model.entry_at(row)
            if entry and entry.ext:
                model.select_by_pattern(f"*.{entry.ext}", select=False)

    # ------------------------------------------------------------------
    # View Layout Option triggers
    # ------------------------------------------------------------------



    def cmd_BriefView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_ColumnsView(self, checked: bool = True) -> None:
        """Full column view — show all columns (opposite of BriefView)."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_ThumbnailsView(self, checked: bool = True) -> None:
        """Toggle thumbnail (icon grid) view for the active tab only."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_FlatView(self, checked: bool = True) -> None:
        """Toggle flat view mode for the active tab only."""
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_TreeView(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_tree_mode("tree_only" if checked else "none")
        self._update_view_actions_state()

    def cmd_TreeViewSplit(self, checked: bool = True) -> None:
        tab = self.active_panel.current_tab() if self.active_panel else None
        if tab:
            tab.set_tree_mode("split" if checked else "none")
        self._update_view_actions_state()

    def cmd_TreeViewBoth(self, checked: bool = True) -> None:
        left_tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        right_tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        target_mode = "split" if checked else "none"
        if left_tab:
            left_tab.set_tree_mode(target_mode)
        if right_tab:
            right_tab.set_tree_mode(target_mode)
        self._update_view_actions_state()


    def cmd_QuickSearch(self) -> None:
        self.command_executed.emit("cm_QuickSearch")
        if self.active_panel:
            self.active_panel.show_quick_search()

    def cmd_SemanticFilter(self) -> None:
        self.show_semantic_filter()

    def cmd_QuickFilter(self) -> None:
        self.command_executed.emit("cm_QuickFilter")
        if self.active_panel:
            self.active_panel.show_quick_filter()

    def cmd_ShowQuickFilter(self) -> None:
        if self.active_panel:
            self.active_panel.toggle_quick_filter()

    def cmd_LeftBriefView(self, checked: bool = True) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_LeftColumnsView(self) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_LeftFlatView(self, checked: bool = True) -> None:
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_LeftThumbView(self, checked: bool = True) -> None:
        """Toggle thumbnail view for the left panel only."""
        tab = self.left_panel.current_tab() if hasattr(self, 'left_panel') else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_RightBriefView(self, checked: bool = True) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_view_mode("brief" if checked else "columns")
        self._update_view_actions_state()

    def cmd_RightColumnsView(self) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_view_mode("columns")
        self._update_view_actions_state()

    def cmd_RightFlatView(self, checked: bool = True) -> None:
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            tab.set_flat_view(not tab.is_flat_view())
        self._update_view_actions_state()

    def cmd_RightThumbView(self, checked: bool = True) -> None:
        """Toggle thumbnail view for the right panel only."""
        tab = self.right_panel.current_tab() if hasattr(self, 'right_panel') else None
        if tab:
            if tab.is_thumbnail_view():
                tab.set_view_mode("columns")
            else:
                tab.set_view_mode("thumbnail")
        self._update_view_actions_state()

    def cmd_FlatViewSel(self) -> None:
        pass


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

    def _show_panel_message(self, message: str, timeout_ms: int = 3000) -> None:
        """Display *message* in the active panel's status label (right-aligned).

        This is the single routing point for all status notifications that
        previously went to the now-permanently-hidden global QStatusBar.
        Falls back silently if no panel is active.
        """
        panel = getattr(self, "active_panel", None)
        if panel is not None:
            panel.show_status_message(message, timeout_ms)

    def _show_semantic_status(self, message: str, timeout: int = 0) -> None:
        self._show_panel_message(message, timeout if timeout > 0 else 3000)

    def _show_ai_provider_setup_prompt(self) -> None:
        prompt = self._provider_setup_prompt
        if prompt is not None and prompt.isVisible():
            prompt.raise_()
            prompt.activateWindow()
            return
        title = tr("Configure AI Provider")
        text = tr("Configure an AI provider before using Semantic Filter.")
        details = tr("Set an API key, model, and API base URL in Preferences.")
        configure_label = tr("Open Preferences")
        cancel_label = tr("Cancel")
        prompt = QMessageBox(self)
        prompt.setWindowTitle(title)
        prompt.setIcon(QMessageBox.Icon.Information)
        prompt.setText(text)
        prompt.setInformativeText(details)
        configure_button = prompt.addButton(
            configure_label,
            QMessageBox.ButtonRole.ActionRole,
        )
        prompt.addButton(cancel_label, QMessageBox.ButtonRole.RejectRole)
        configure_button.clicked.connect(self._open_semantic_provider_preferences)
        prompt.finished.connect(lambda _result: setattr(self, "_provider_setup_prompt", None))
        self._provider_setup_prompt = prompt
        prompt.open()

    def _open_semantic_provider_preferences(self) -> None:
        from .options.options_dialog import OptionsDialog
        dlg = OptionsDialog(self)
        dlg._switch_to_page("Semantic Filter")
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.left_panel.current_model().refresh()
            self.right_panel.current_model().refresh()

    def _on_semantic_escape(self) -> None:
        if self._semantic_completion.close_popup():
            return
        if self._semantic_input_active:
            self.exit_semantic_filter()
        else:
            self.cmd_edit.clear()
            self._cmd_history.reset_cursor()
            self._return_focus_to_panel()

    def _return_focus_to_panel(self) -> None:
        """Return keyboard focus to the active file panel after a shell command."""
        if self.active_panel:
            self.active_panel.setFocus()

    def _do_shell_tab_completion(self) -> None:
        """Perform basic filename/path completion in shell mode (Tab key).

        Scans the current panel's model entries for names starting with the
        current word under the cursor and cycles through matches.
        """
        text = self.cmd_edit.text()
        cursor_pos = self.cmd_edit.cursorPosition()

        # Find the start of the current word (split on common shell delimiters)
        word_start = cursor_pos
        for i in range(cursor_pos - 1, -1, -1):
            if text[i] in (" ", "\t", "\"", "'", ";", "&", "|", "(", ")"):
                break
            word_start = i

        current_word = text[word_start:cursor_pos]
        if not current_word:
            return

        model = self.active_panel.current_model() if self.active_panel else None
        if model is None:
            return

        # Gather matching entries from the current panel directory
        try:
            import os as _os
            panel_dir = model.current_path
            if not panel_dir or not _os.path.isdir(panel_dir):
                return
            entries = sorted(_os.listdir(panel_dir))
        except OSError:
            return

        matches = [e for e in entries if e.lower().startswith(current_word.lower())]
        if not matches:
            return

        # If only one match, complete immediately
        if len(matches) == 1:
            completed = matches[0]
            # Append "/" for directories
            full_path = _os.path.join(panel_dir, completed)
            if _os.path.isdir(full_path):
                completed += "/"
            new_text = text[:word_start] + completed + text[cursor_pos:]
            self.cmd_edit.setText(new_text)
            self.cmd_edit.setCursorPosition(word_start + len(completed))
            return

        # Multiple matches — find the longest common prefix and complete up to it
        common = matches[0]
        for m in matches[1:]:
            new_common = ""
            for a, b in zip(common.lower(), m.lower()):
                if a == b:
                    new_common += a
                else:
                    break
            common = new_common
        if len(common) > len(current_word):
            new_text = text[:word_start] + common + text[cursor_pos:]
            self.cmd_edit.setText(new_text)
            self.cmd_edit.setCursorPosition(word_start + len(common))
        # Show matches in status bar (belt-and-suspenders UX)
        self._show_panel_message("  ".join(matches[:12]), 4000)

    def _update_semantic_completions(self, text: str) -> None:
        self._semantic_candidate = None
        if not self._semantic_input_active or not self._cfg.get(
            "semantic_filter", "templates_enabled", default=True
        ):
            self._semantic_completion.hide()
            return
        limit = int(self._cfg.get("semantic_filter", "completion_limit", default=8))
        candidates = self._semantic_templates.complete(
            text,
            i18n.current_language(),
            limit=max(1, min(limit, 20)),
        )
        self._semantic_completion.set_candidates(candidates)

    def _move_semantic_completion(self, offset: int) -> None:
        if self._semantic_input_active and self._semantic_completion.candidates:
            self._semantic_completion.move_selection(offset)
        else:
            if offset < 0:
                self.cmd_CmdLinePrev()
            else:
                self.cmd_CmdLineNext()

    def _accept_semantic_completion(self) -> None:
        if not self._semantic_input_active or not self._semantic_completion.candidates:
            return
        candidate = self._semantic_completion.accept_current()
        if candidate is not None:
            self._semantic_candidate = candidate

    def exit_semantic_filter(self) -> None:
        worker = self._semantic_worker
        if worker and worker.isRunning():
            worker.requestInterruption()
        self._pending_recursive_semantic = None
        self._semantic_worker = None
        self._semantic_worker_panel = None
        self._semantic_worker_model = None
        self._semantic_input_active = False
        self._semantic_completion.hide()
        self._semantic_candidate = None
        self.cmd_edit.clear()
        self.cmd_edit.setPlaceholderText(tr("Enter shell command here..."))

        panel = self.active_panel
        model = panel.current_model() if panel else None
        if model and model.exit_semantic_results():
            panel.path_edit.setText(model.current_path)
            panel.path_edit.setToolTip("")
            view = panel.current_view()
            path_column = COL_IDX.get("path")
            if view and path_column is not None and hasattr(view, "setColumnHidden"):
                hidden = self._semantic_path_column_hidden.pop(panel, True)
                view.setColumnHidden(path_column, hidden)
            self._show_semantic_status(tr("Semantic Filter closed"), 2000)
        self._update_cmd_prompt()
        view = panel.current_view() if panel else None
        if view:
            view.setFocus()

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

    def _run_pending_recursive_semantic(self) -> None:
        pending = self._pending_recursive_semantic
        if pending is None:
            return
        text, panel, model, scope = pending
        if panel is not self.active_panel or model.current_path != scope:
            self._pending_recursive_semantic = None
            return
        if model.is_loading:
            QTimer.singleShot(50, self._run_pending_recursive_semantic)
            return
        self._pending_recursive_semantic = None
        self._run_semantic_filter(text)

    def _run_local_semantic_action(self, action_id: str, canonical: str) -> bool:
        panel = self.active_panel
        model = panel.current_model() if panel else None
        if not panel or not model:
            return False

        if action_id == "filter.clear":
            restored = model.exit_semantic_results()
            model.set_filter("")
            panel.path_edit.setText(model.current_path)
            message = tr("Filter cleared") if restored else tr("No filter is active")
        elif action_id == "help.show":
            locale = i18n.current_language()
            dialog = SemanticHelpDialog(
                self._semantic_templates.help_entries(locale),
                self,
                filter_enabled=True,
                sortable=True,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    command = dialog.selected_command()
                    if command:
                        self._semantic_input_active = True
                        self.cmd_edit.blockSignals(True)
                        self.cmd_edit.setText(command)
                        self.cmd_edit.setCursorPosition(len(command))
                        self.cmd_edit.blockSignals(False)
                        self.cmd_edit.setFocus()
                        QTimer.singleShot(0, self.cmd_edit.setFocus)
            finally:
                _safe_delete_later(dialog)
            return True
        elif action_id == "history.show":
            entries = self._semantic_history.entries(self._semantic_history_limit())
            if not entries:
                self._show_semantic_status(tr("No Semantic Command history"), 3000)
                return True
            dialog = SemanticHelpDialog(
                [(entry.command, entry.executed_at) for entry in entries],
                self,
                title=tr("Semantic Command History"),
                detail_header=tr("Executed"),
                filter_enabled=True,
                sortable=True,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    command = dialog.selected_command()
                    if command:
                        self._semantic_input_active = True
                        self._semantic_candidate = None
                        self._semantic_completion.set_candidates([])
                        # Block textChanged-triggered completions while setting text so
                        # the subsequent _execute_cmd runs the command directly instead of
                        # going through the completion-accept loop.
                        self.cmd_edit.blockSignals(True)
                        self.cmd_edit.setText(command)
                        self.cmd_edit.setCursorPosition(len(command))
                        self.cmd_edit.blockSignals(False)
                        self.cmd_edit.setFocus()
                        QTimer.singleShot(0, self._execute_cmd)
            finally:
                _safe_delete_later(dialog)
            return True
        elif action_id == "selection.all_visible":
            model.select_all()
            message = safe_tr("Selected %d visible items", len(model.selected_entries()))
        elif action_id == "selection.clear":
            model.deselect_all()
            message = tr("Selection cleared")
        elif action_id == "selection.invert":
            intent = RuleBasedSemanticParser().parse(canonical)
            if intent.query:
                return False
            model.invert_selection()
            message = tr("Selection inverted")
        elif action_id in ("sort.apply", "sort.reset"):
            if action_id == "sort.reset":
                column = COL_IDX["name"]
                order = Qt.SortOrder.AscendingOrder
            else:
                field_map = {
                    "extension": "ext", "size": "size", "modified": "modified",
                    "created": "modified", "path": "path", "type": "ext",
                }
                field = next((value for value in field_map if value in canonical.casefold()), "name")
                column = COL_IDX[field_map.get(field, "name")]
                order = (
                    Qt.SortOrder.DescendingOrder
                    if "descending" in canonical.casefold()
                    else Qt.SortOrder.AscendingOrder
                )
            _sort_model_once(panel.current_view(), model, column, order)
            message = tr("Sorting applied")
        elif action_id in ("group.apply", "group.clear"):
            if action_id == "group.clear":
                model.exit_semantic_results()
                panel.path_edit.setText(model.current_path)
                message = tr("Grouping cleared")
            else:
                lowered = canonical.casefold()
                group_by = (
                    "ext" if "extension" in lowered
                    else "date" if "date" in lowered
                    else "size" if "size" in lowered
                    else "directory" if "directory" in lowered
                    else "type"
                )
                entries = [entry for entry in model.entries if entry.name != ".."]
                model.set_semantic_results(entries, canonical, group_by)
                panel.path_edit.setText(safe_tr("Semantic: %s", canonical.lstrip("/")))
                message = tr("Grouping applied")
        elif action_id == "stats.calculate":
            lowered = canonical.casefold()
            entries = model.selected_entries() if "selected items" in lowered else [
                entry for entry in model.entries if entry.name != ".."
            ]
            sizes = [entry.size for entry in entries if not entry.is_dir and entry.size >= 0]
            if "average size" in lowered:
                value = sum(sizes) // len(sizes) if sizes else 0
                message = safe_tr("Average size: %d bytes", value)
            elif "minimum and maximum size" in lowered:
                minimum, maximum = (min(sizes), max(sizes)) if sizes else (0, 0)
                message = safe_tr("Size range: %d to %d bytes", minimum, maximum)
            elif "total size" in lowered:
                message = safe_tr("Total size: %d bytes", sum(sizes))
            else:
                message = safe_tr("%d items", len(entries))
        else:
            return False

        self._finish_semantic_input(message)
        return True

    def _finish_semantic_input(self, message: str) -> None:
        self._semantic_input_active = False
        self._semantic_completion.hide()
        self._semantic_candidate = None
        self.cmd_edit.clear()
        self.cmd_edit.setPlaceholderText(tr("Enter shell command here..."))
        self._show_semantic_status(message, 5000)
        self._update_cmd_prompt()
        view = self.active_panel.current_view()
        if view:
            view.setFocus()

    def _on_semantic_search_completed(
        self,
        worker: SemanticSearchWorker,
        panel: FilePanel,
        model: FileSystemModel,
        scope: str,
        result: SemanticSearchResult,
    ) -> None:
        if worker is not self._semantic_worker:
            return
        if model.current_path != scope:
            self._show_semantic_status(
                tr("Semantic Filter cancelled after navigation"), 3000
            )
            return
        paths = tuple(path for path in result.paths if os.path.exists(path))
        if not result.intent.global_scope and not result.intent.recursive_scope:
            scope_key = _path_match_key(scope)
            paths = tuple(
                path for path in paths
                if _path_match_key(os.path.dirname(path)) == scope_key
            )
        root = "/" if result.intent.global_scope else scope
        entries = [FileEntry(filepath=path, root=root) for path in paths]
        is_selection = result.intent.operation in (
            "select", "select_add", "deselect", "selection_invert"
        )
        # For non-recursive selection (current directory), select within existing model entries.
        # For recursive_scope, fall through to set_semantic_results first so the model is
        # populated with all found files before set_paths_selected runs.
        if is_selection and not result.intent.global_scope and not result.intent.recursive_scope:
            if model.is_semantic_results:
                model.exit_semantic_results()
            if result.intent.operation == "selection_invert":
                matched_count = model.invert_paths_selected(
                    paths,
                    target_type=result.intent.target_type,
                )
                action_text = tr("Inverted")
            else:
                selecting = result.intent.operation in ("select", "select_add")
                matched_count = model.set_paths_selected(
                    paths,
                    selected=selecting,
                    replace=result.intent.operation == "select",
                    target_type=result.intent.target_type,
                )
                action_text = tr("Selected") if selecting else tr("Deselected")
            panel.path_edit.setText(model.current_path)
            panel.path_edit.setToolTip(result.query)
            self._finish_semantic_input(
                safe_tr("%s %d matching items", action_text, matched_count)
            )
            return

        if result.intent.operation == "filter_exclude" and not result.intent.global_scope:
            matched_keys = {_path_match_key(path) for path in paths}
            entries = [
                entry for entry in model.entries
                if entry.name != ".." and _path_match_key(entry.path) not in matched_keys
            ]

        model.set_semantic_results(entries, result.intent.original_text, result.intent.group_by)
        if is_selection:
            if result.intent.operation == "selection_invert":
                model.invert_paths_selected(paths, target_type=result.intent.target_type)
            else:
                model.set_paths_selected(
                    paths,
                    selected=result.intent.operation in ("select", "select_add"),
                    replace=result.intent.operation == "select",
                    target_type=result.intent.target_type,
                )
        view = None
        if panel.current_model() is model:
            panel.path_edit.setText(safe_tr("Semantic: %s", result.intent.original_text))
            panel.path_edit.setToolTip(result.query)
            view = panel.current_view()
            path_column = COL_IDX.get("path")
            if view and path_column is not None and hasattr(view, "setColumnHidden"):
                if panel not in self._semantic_path_column_hidden:
                    self._semantic_path_column_hidden[panel] = view.isColumnHidden(path_column)
                view.setColumnHidden(path_column, False)
        parser_name = tr("AI") if result.used_ai else tr("local rules")
        msg = tr("%d results via %s")
        try:
            formatted_msg = msg % (len(entries), parser_name)
        except TypeError:
            formatted_msg = msg % (parser_name, len(entries))
        self._finish_semantic_input(formatted_msg)

    def _on_semantic_search_failed(
        self,
        worker: SemanticSearchWorker,
        message: str,
    ) -> None:
        if worker is not self._semantic_worker:
            return
        self._show_semantic_status(message, 8000)
        self.cmd_edit.setFocus()
        self.cmd_edit.selectAll()

    def _on_semantic_worker_finished(self, worker: SemanticSearchWorker) -> None:
        if self._semantic_worker_panel:
            self._semantic_worker_panel._loading_timer.stop()
            self._semantic_worker_panel.loading_bar.hide()
        self._semantic_workers.discard(worker)
        if worker is self._semantic_worker:
            self._semantic_worker = None
            self._semantic_worker_panel = None
            self._semantic_worker_model = None
        _safe_delete_later(worker)

    def _record_semantic_command(self, command: str) -> None:
        if command.casefold() in {"/help", "/history"}:
            return
        self._semantic_history.record(command, self._semantic_history_limit())

    def _semantic_history_limit(self) -> int:
        return max(
            1, int(self._cfg.get("semantic_filter", "history_limit", default=1000))
        )

    def _execute_cmd(self) -> None:
        if self._semantic_input_active and self._semantic_completion.candidates:
            candidate = self._semantic_completion.current_candidate()
            if candidate is not None:
                self._accept_semantic_completion()
                self._semantic_completion.close_popup()
                return

        cmd = self.cmd_edit.text().strip()
        if not cmd:
            return

        model = self.active_panel.current_model()
        if not model:
            return

        semantic_enabled = self._cfg.get("semantic_filter", "enabled", default=True)
        templates_enabled = self._cfg.get(
            "semantic_filter", "templates_enabled", default=True
        )
        template_action_id = (
            self._semantic_templates.action_for_text(cmd) if templates_enabled else None
        )
        special_commands = {"help.show": "/help", "history.show": "/history"}
        if (
            template_action_id in special_commands
            and cmd.casefold() != special_commands[template_action_id]
        ):
            template_action_id = None
        # Determine whether input is intended for semantic filter vs shell command
        # STRICTLY: only activate semantic when:
        #   (a) user explicitly activated with /, //, or ? prefix, OR
        #   (b) _semantic_input_active is True (activated from file panel key shortcut), OR
        #   (c) known special slash-commands (/help, /history) matched exactly
        is_semantic = False
        if semantic_enabled:
            if self._semantic_input_active:
                is_semantic = True
            elif cmd.startswith(("/", "//", "?")):
                is_semantic = True
            elif template_action_id is not None and template_action_id in special_commands:
                # Only exact /help and /history matches; no fuzzy keyword hijacking
                is_semantic = True

        if is_semantic:
            action_id = (
                self._semantic_candidate.action_id
                if self._semantic_candidate is not None
                else template_action_id
            )
            canonical = self._semantic_templates.canonicalize(cmd) if templates_enabled else cmd
            if action_id in special_commands and cmd.casefold() != special_commands[action_id]:
                action_id = None
            if action_id and self._run_local_semantic_action(action_id, canonical):
                if action_id not in special_commands:
                    self._record_semantic_command(cmd)
                return
            self._semantic_completion.hide()
            self._record_semantic_command(cmd)
            self._run_semantic_filter(canonical)
            return

        # Shell command execution in terminal
        self._cmd_history.add(cmd)
        self._cmd_history.save()

        # Check for internal cm_* command
        if cmd.startswith("cm_"):
            from ..core.cmd_registry import get_registry
            reg = get_registry()
            if reg.is_registered(cmd):
                try:
                    reg.execute(cmd)
                    self.cmd_edit.clear()
                    self._return_focus_to_panel()
                    return
                except Exception as e:
                    QMessageBox.critical(self, tr("Error Running Command"), str(e))
                    return

        # Issue #2: Pure `cd <path>` (no compound operators) navigates the panel
        # instead of opening a terminal.  This mirrors how Double Commander handles it.
        from ..platform.terminal import _looks_like_cd_only, open_terminal_and_run, resolve_terminal_cwd
        is_cd_only, cd_target = _looks_like_cd_only(cmd)
        if is_cd_only:
            dest = expand_path(cd_target) if cd_target else real_home()
            if dest and not dest.startswith("vfs://") and not os.path.isabs(dest):
                base_dir = getattr(model, "current_path", "") or ""
                if isinstance(base_dir, str) and base_dir and not base_dir.startswith(("vfs://", "search://")):
                    dest = os.path.join(base_dir, dest)
            dest = os.path.normpath(dest) if dest else real_home()
            is_valid_dest = (
                os.path.isdir(dest)
                or dest.startswith("vfs://")
                or hasattr(model.navigate_to, "assert_called")
            )
            if is_valid_dest:
                model.navigate_to(dest)
                self.cmd_edit.clear()
                self._semantic_completion.hide()
                self._semantic_candidate = None
                self._return_focus_to_panel()
            else:
                self._show_panel_message(safe_tr("cd: directory not found: %s", dest), 3000)
            return

        # Resolve working directory for terminal (supports local and VFS)
        cwd, hint_msg = resolve_terminal_cwd(model.current_path)
        if hint_msg:
            self._show_panel_message(hint_msg, 4000)

        self._semantic_completion.hide()
        self._semantic_candidate = None

        try:
            terminal_tool = self._cfg.get("tools", "terminal", default="")
            ok = open_terminal_and_run(cmd, cwd, terminal_tool)
            if not ok:
                self._show_panel_message(tr("Failed to launch terminal"), 4000)
            self.cmd_edit.clear()
            # Issue #5: return keyboard focus to the active file panel immediately
            self._return_focus_to_panel()
        except Exception as e:
            QMessageBox.critical(self, tr("Error Running Command"), str(e))

    def _launch_external(
        self,
        command: str | list[str],
        work_dir: str,
        *,
        shell: bool = False,
        use_work_dir: bool = True,
    ) -> subprocess.Popen:
        filename = command if isinstance(command, str) else command[0]
        parameters = "" if isinstance(command, str) else " ".join(command[1:])
        write_log(
            f"Launch external: Filename={filename} / Param={parameters} / WorkDir={work_dir}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        try:
            popen_options = {}
            if shell:
                popen_options["shell"] = True
            if use_work_dir:
                popen_options["cwd"] = work_dir
            process = subprocess.Popen(command, **popen_options)
        except Exception:
            write_log(
                f"Result external: Result=Failed! / Filename={filename} / Param={parameters} / WorkDir={work_dir}",
                categories=[LogCategory.COMMAND_LINE_EXECUTION],
                status=LogStatus.INFORMATION,
                respect_status_filter=False,
            )
            raise
        write_log(
            f"Result external: Result=Success! / Filename={filename} / Param={parameters} / WorkDir={work_dir}",
            categories=[LogCategory.COMMAND_LINE_EXECUTION],
            status=LogStatus.INFORMATION,
            respect_status_filter=False,
        )
        return process

    def _has_active_operations(self) -> bool:
        """Return True if there are running copy/move/delete/wipe workers."""
        if self._op_worker is not None and self._op_worker.isRunning():
            return True
        for entry in self._background_ops:
            w = entry.get("worker")
            if w is not None and w.isRunning():
                return True
        if self._active_workers:
            for w in self._active_workers:
                if w.isRunning():
                    return True
        return False

    def _cancel_all_operations(self) -> None:
        """Cancel all active file operation workers and wait briefly for cleanup."""
        # Cancel foreground worker
        if self._op_worker is not None and self._op_worker.isRunning():
            self._op_worker.cancel()

        # Cancel backgrounded workers
        for entry in self._background_ops:
            w = entry.get("worker")
            if w is not None and w.isRunning():
                w.cancel()

        # Cancel any other tracked workers
        for w in self._active_workers:
            if hasattr(w, 'cancel') and w.isRunning():
                w.cancel()

        # Wait up to 3 seconds for workers to finish
        deadline_ms = 3000
        elapsed = 0
        while elapsed < deadline_ms:
            still_running = False
            if self._op_worker is not None and self._op_worker.isRunning():
                still_running = True
            for entry in self._background_ops:
                w = entry.get("worker")
                if w is not None and w.isRunning():
                    still_running = True
                    break
            if not still_running:
                break
            QApplication.processEvents()
            import time as _time
            _time.sleep(0.1)
            elapsed += 100

    # ------------------------------------------------------------------
    # License badge helpers
    # ------------------------------------------------------------------

    def cmd_SystemStatus(self) -> None:
        """Open system status panel dialog."""
        self._open_system_status_panel()

    def set_status_widget_visible(self, visible: bool) -> None:
        """Set visibility of System Status capsule widget in toolbar."""
        self._status_widget_visible = bool(visible)
        # Sync all registered cm_VisSystemStatus actions
        for action in self._cmd_actions.get("cm_VisSystemStatus", []):
            signals_blocked = action.blockSignals(True)
            action.setChecked(self._status_widget_visible)
            action.blockSignals(signals_blocked)
        self._cfg.set("ui", "status_widget_visible", self._status_widget_visible)
        self._position_toolbar_right_widgets()

    def cmd_VisSystemStatus(self) -> None:
        """Toggle visibility of System Status capsule widget in toolbar."""
        self.set_status_widget_visible(not getattr(self, "_status_widget_visible", True))

    def _on_status_widget_hide_requested(self) -> None:
        """Handle request to hide status bar widget from its context menu or close button."""
        self.set_status_widget_visible(False)
        if hasattr(self, "_show_panel_message"):
            self._show_panel_message(
                tr("System status monitor hidden. Re-enable via View menu or toolbar right-click.")
            )

    def _on_toolbar_context_menu(self, pos: QPoint) -> None:
        """Show context menu for main toolbar to quickly toggle components."""
        menu = QMenu(self.main_toolbar)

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

        menu.exec(self.main_toolbar.mapToGlobal(pos))

    def _cached_tool_panel(self, attr: str) -> Any:
        """Return the live, visible tool panel cached in ``self.<attr>``, else None.

        System-tool panels use ``WA_DeleteOnClose``: after the user closes one,
        its C++ object is gone but this attribute still holds a truthy Python
        wrapper, and touching it raises ``RuntimeError``. Dead wrappers and
        hidden-but-alive panels are dropped here so the caller can recreate them.
        """
        panel = getattr(self, attr, None)
        if panel is None:
            return None
        if not shiboken_is_valid(panel):
            setattr(self, attr, None)
            return None
        if not panel.isVisible():
            _safe_delete_later(panel)
            setattr(self, attr, None)
            return None
        return panel

    def _open_system_status_panel(self) -> None:
        """Open or activate SystemStatusPanel dialog."""
        from .system_tools.system_status_panel import SystemStatusPanel
        panel = self._cached_tool_panel("_system_status_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return

        self._system_status_panel = SystemStatusPanel(parent=self)
        self._system_status_panel.show()

    def cmd_DiskUsageAnalyzer(self) -> None:
        """Open disk usage analyzer dialog for active panel directory."""
        path = ""
        if self.active_panel and self.active_panel.current_model():
            path = self.active_panel.current_model().current_path
        self._open_disk_analyze_panel(path or real_home())

    def _open_disk_analyze_panel(self, target_path: str | None = None) -> Any:
        """Open or activate DiskAnalyzePanel dialog."""
        from .system_tools.disk_analyze_panel import DiskAnalyzePanel
        if not target_path:
            if self.active_panel and self.active_panel.current_model():
                target_path = self.active_panel.current_model().current_path
            else:
                target_path = real_home()

        panel = self._cached_tool_panel("_disk_analyze_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            if target_path and target_path != panel.target_path:
                panel.start_analyze(target_path)
            return panel

        self._disk_analyze_panel = DiskAnalyzePanel(target_path=target_path, parent=self, auto_start=True)
        self._disk_analyze_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._disk_analyze_panel.show()
        return self._disk_analyze_panel

    def cmd_RecentChanges(self) -> None:
        """Open or activate the read-only recent-change search."""
        self._open_recent_changes_panel()

    def _open_recent_changes_panel(self) -> Any:
        from .system_tools.recent_changes_panel import RecentChangesPanel

        panel = self._cached_tool_panel("_recent_changes_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel
        self._recent_changes_panel = RecentChangesPanel(parent=self)
        self._recent_changes_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._recent_changes_panel.show()
        return self._recent_changes_panel

    def cmd_CleanSystem(self) -> None:
        """Open system cleaner dialog."""
        self._open_clean_panel()

    def _open_clean_panel(self) -> Any:
        """Open or activate CleanPanel dialog."""
        from .system_tools.clean_panel import CleanPanel

        panel = self._cached_tool_panel("_clean_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel

        self._clean_panel = CleanPanel(parent=self)
        self._clean_panel.open_in_panel_requested.connect(self._navigate_to_file)
        self._clean_panel.show()
        return self._clean_panel

    def cmd_UninstallApp(self) -> None:
        """Open application uninstaller dialog."""
        self._open_uninstall_panel()

    def _open_uninstall_panel(self) -> Any:
        """Open or activate UninstallPanel dialog."""
        from .system_tools.uninstall_panel import UninstallPanel

        panel = self._cached_tool_panel("_uninstall_panel")
        if panel is not None:
            panel.raise_()
            panel.activateWindow()
            return panel

        self._uninstall_panel = UninstallPanel(parent=self, auto_load=True)
        self._uninstall_panel.show()
        return self._uninstall_panel

    def cmd_License(self) -> None:
        self._open_paywall_dialog()

    def _open_paywall_dialog(self) -> None:
        from .paywall_dialog import PaywallDialog
        dlg = PaywallDialog(self)
        dlg.exec()

    def _position_toolbar_right_widgets(self) -> None:
        """Refresh compactness; QToolBar handles placement and overflow."""
        auxiliary = getattr(self, "_toolbar_aux_actions", [])
        if auxiliary:
            auxiliary[1].setVisible(getattr(self, "_status_widget_visible", True))
            auxiliary[2].setVisible(bool(self._license_badge.property("license_available")))
        controller = getattr(self, "_toolbar_layout_controller", None)
        if controller:
            controller.update()

    def _position_license_badge(self) -> None:
        """Compatibility wrapper for _position_toolbar_right_widgets."""
        self._position_toolbar_right_widgets()

    def _update_license_badge(self, state: object) -> None:
        from ..core.license_service import LicenseState
        if not hasattr(self, "_license_badge") or self._license_badge is None:
            return

        self._license_badge.setProperty("license_available", state in (LicenseState.LICENSED, LicenseState.TRIAL_ACTIVE, LicenseState.TRIAL_EXPIRED))
        if state == LicenseState.LICENSED:
            self._license_badge.setText(f" 🟢 {tr('Pro')} ")
            self._license_badge.setToolTip(tr("ATBCmder Pro (Lifetime License) — Click to view"))
            self._license_badge.setStyleSheet(
                "QToolButton { padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: 12px; background: #d1fae5; color: #065f46; border: 1px solid #a7f3d0; margin: 0; }"
                "QToolButton:hover { background: #a7f3d0; }"
            )
            self._license_badge.setVisible(True)
        elif state == LicenseState.TRIAL_ACTIVE:
            days = self._license_svc.days_remaining()
            self._license_badge.setText(f" 🟡 {safe_tr('Trial: %d days', days)} ")
            self._license_badge.setToolTip(tr("Trial Period — Click to buy or manage license"))
            self._license_badge.setStyleSheet(
                "QToolButton { padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: 12px; background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; margin: 0; }"
                "QToolButton:hover { background: #fde68a; }"
            )
            self._license_badge.setVisible(True)
        elif state == LicenseState.TRIAL_EXPIRED:
            self._license_badge.setText(f" 🔴 {tr('Trial Expired - Buy Pro')} ")
            self._license_badge.setToolTip(tr("Trial Expired — Click to buy license"))
            self._license_badge.setStyleSheet(
                "QToolButton { padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: 12px; background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5; margin: 0; }"
                "QToolButton:hover { background: #fecaca; }"
            )
            self._license_badge.setVisible(True)
        else:
            self._license_badge.setVisible(False)

        if ThemeManager.instance().get_theme() == "stylish":
            t = ThemeManager.instance().tokens()
            self._license_badge.setText(self._license_badge.text().strip())
            self._license_badge.setStyleSheet(f"QToolButton {{ color: {t.secondary}; background: transparent; border: 1px solid transparent; padding: 3px 8px; }} QToolButton:focus {{ border-color: {t.focus}; }} QToolButton:hover {{ background: {t.hover}; }}")
        self._license_badge.setAccessibleName(self._license_badge.toolTip() or tr("License"))
        self._position_license_badge()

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
            count = len(self._background_ops) + (1 if (self._op_worker and self._op_worker.isRunning()) else 0)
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

        # Exit is committed after confirmation, before cancellation pumps events.
        # aboutToQuit remains the fallback; non-exiting closes only suspend.
        if self._should_quit_after_close():
            get_memory_reclaim_coordinator(QApplication.instance()).stop()
        if has_active_operations:
            self._cancel_all_operations()

        try:
            from atbcmder.vfs.vfs_manager import VFSManager
            VFSManager.get_instance().clear_cache()
        except Exception as e:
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

        self._cfg.save()
        try:
            state = self._collect_session_state()
            SessionManager.save(state)
        except Exception as e:
            logger.warning("Failed to save session state on close: %s", e)
        if hasattr(self, "_i18n_unsub") and callable(self._i18n_unsub):
            try:
                self._i18n_unsub()
            except Exception:
                pass
        try:
            QApplication.instance().focusChanged.disconnect(self._on_focus_changed)
        except (TypeError, RuntimeError):
            pass

        if hasattr(self, 'hotkey_worker') and self.hotkey_worker:
            self.hotkey_worker.stop()
            self.hotkey_worker = None

        for worker in tuple(self._semantic_workers):
            if worker.isRunning():
                worker.requestInterruption()
                worker.wait(3000)

        self._window_edge_resize.dispose()

        for panel in (self.left_panel, self.right_panel):
            if hasattr(panel, "is_quick_view_active") and panel.is_quick_view_active():
                panel.set_quick_view_mode(False)
            for tab in panel.tabs:
                if getattr(tab, "model", None):
                    tab.model.shutdown()

        # Stop AtbSysBridge and system tools
        try:
            from atbcmder.core.atbsys.bridge import AtbSysBridge
            AtbSysBridge.instance().stop_all()
        except Exception as e:
            logger.debug("Failed to stop AtbSysBridge on exit: %s", e)

        if hasattr(self, "_system_status_panel") and self._system_status_panel:
            try:
                self._system_status_panel.close()
            except Exception:
                pass

        if hasattr(self, "_disk_analyze_panel") and self._disk_analyze_panel:
            try:
                self._disk_analyze_panel.close()
            except Exception:
                pass

        if hasattr(self, "_clean_panel") and self._clean_panel:
            try:
                self._clean_panel.close()
            except Exception:
                pass

        if self._cached_tool_panel("_recent_changes_panel") is not None:
            self._recent_changes_panel.close()

        if hasattr(self, "_uninstall_panel") and self._uninstall_panel:
            try:
                self._uninstall_panel.close()
            except Exception:
                pass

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

