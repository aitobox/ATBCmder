import atexit
import gc
import logging
import os
import shutil
import tempfile
import warnings
import weakref
from pathlib import Path

import pytest

from tests._paths import TESTS_ROOT

# Domain packages whose every test carries the marker of the same name.
_DOMAIN_MARKERS = ("packaging", "i18n")
_QT_FIXTURES = frozenset({"qtbot", "qapp"})


def pytest_collection_modifyitems(config, items):
    """Apply the markers that can be derived mechanically (see pyproject.toml)."""
    for item in items:
        if _QT_FIXTURES.intersection(getattr(item, "fixturenames", ())):
            item.add_marker(pytest.mark.ui)
        try:
            domain = Path(str(item.path)).resolve().relative_to(TESTS_ROOT).parts[0]
        except ValueError:
            continue
        if domain in _DOMAIN_MARKERS:
            item.add_marker(getattr(pytest.mark, domain))


@pytest.fixture
def fallback_appearance():
    """A deterministic appearance, independent of the desktop settings."""
    from atbcmder.core.theme_tokens import AppearanceState
    return AppearanceState()


@pytest.fixture
def fake_appearance_provider(qapp):
    from atbcmder.platform.appearance import AppearanceProvider
    from atbcmder.core.theme_tokens import AppearanceState

    class FakeProvider(AppearanceProvider):
        def __init__(self):
            super().__init__()
            self.current = AppearanceState()

        def read(self):
            return self.current

        def start(self):
            pass

        def stop(self):
            pass

        def set_state(self, state):
            self.current = state
            self.changed.emit(state)

    return FakeProvider()

from atbcmder.core.config import Config
import atbcmder.core.config as cfg_mod
import atbcmder.vfs.vfs_config as vfs_cfg_mod
from atbcmder.vfs.vfs_config import VFSConfig
from atbcmder.utils.qt_utils import (
    install_qthread_lifecycle_safety,
    safe_qthread_cleanup,
    reap_orphaned_qthreads,
)

install_qthread_lifecycle_safety()

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Qt/UI Object Lifecycle Tracking via WeakSet (O(1) instead of gc.get_objects())
# ---------------------------------------------------------------------------
_TRACKED_MAIN_WINDOWS: weakref.WeakSet = weakref.WeakSet()
_TRACKED_TABLE_VIEWS: weakref.WeakSet = weakref.WeakSet()
_TRACKED_FS_MODELS: weakref.WeakSet = weakref.WeakSet()
_TRACKED_AUDIO_PLAYERS: weakref.WeakSet = weakref.WeakSet()


def _install_lifecycle_trackers() -> None:
    """Instrument UI and model classes to track instances via WeakSet."""
    try:
        from atbcmder.ui.main_window import MainWindow
        orig_mw_init = MainWindow.__init__
        def mw_init(self, *args, **kwargs):
            _TRACKED_MAIN_WINDOWS.add(self)
            return orig_mw_init(self, *args, **kwargs)
        MainWindow.__init__ = mw_init
    except Exception:
        pass

    try:
        from atbcmder.ui.file_panel import FileTableView
        orig_tv_init = FileTableView.__init__
        def tv_init(self, *args, **kwargs):
            _TRACKED_TABLE_VIEWS.add(self)
            return orig_tv_init(self, *args, **kwargs)
        FileTableView.__init__ = tv_init
    except Exception:
        pass

    try:
        from atbcmder.core.fs_model import FileSystemModel
        orig_fsm_init = FileSystemModel.__init__
        def fsm_init(self, *args, **kwargs):
            _TRACKED_FS_MODELS.add(self)
            return orig_fsm_init(self, *args, **kwargs)
        FileSystemModel.__init__ = fsm_init
    except Exception:
        pass

    try:
        from atbcmder.ui.audio_player_dialog import AudioPlayerDialog
        orig_apd_init = AudioPlayerDialog.__init__
        def apd_init(self, *args, **kwargs):
            _TRACKED_AUDIO_PLAYERS.add(self)
            return orig_apd_init(self, *args, **kwargs)
        AudioPlayerDialog.__init__ = apd_init
    except Exception:
        pass


_install_lifecycle_trackers()


def _patch_pytestqt_safe_close() -> None:
    """Ensure pytest-qt's _close_widgets ignores already deleted Shiboken objects."""
    try:
        import pytestqt.qtbot
        import pytestqt.plugin
        import shiboken6

        orig_close_widgets = pytestqt.qtbot._close_widgets

        def safe_close_widgets(item):
            widgets = getattr(item, "qt_widgets", None)
            if widgets:
                safe_widgets = []
                for w_ref, before_close_func in widgets:
                    w = w_ref()
                    if w is not None and shiboken6.isValid(w):
                        safe_widgets.append((w_ref, before_close_func))
                item.qt_widgets = safe_widgets
            return orig_close_widgets(item)

        pytestqt.qtbot._close_widgets = safe_close_widgets
        pytestqt.plugin._close_widgets = safe_close_widgets
    except Exception:
        pass


_patch_pytestqt_safe_close()


# ---------------------------------------------------------------------------
# Global user config backup and restoration
# ---------------------------------------------------------------------------
_CONFIG_BACKUP_DATA: dict[Path, bytes] = {}
_CONFIG_INITIAL_FILES: dict[Path, set[Path]] = {}
_CONFIG_DIRS_EXISTED: dict[Path, bool] = {}
_DISK_BACKUP_DIR: Path | None = None
_ORIG_CFG_DIR: Path = cfg_mod._CONFIG_DIR
_ORIG_CFG_FILE: Path = cfg_mod._CONFIG_FILE
_ORIG_VFS_CFG_DIR: Path = vfs_cfg_mod._CONFIG_DIR
_ORIG_VFS_CFG_FILE: Path = vfs_cfg_mod._VFS_CONFIG_FILE


def _get_user_config_dirs() -> list[Path]:
    """Find all potential user config directories that could be modified."""
    candidates = []
    for env_k in ("ATBCMDER_CONFIG_PATH", "ATMCMDER_CONFIG_PATH", "DOUBLECMD_CONFIG_PATH"):
        val = os.environ.get(env_k)
        if val:
            candidates.append(Path(val).expanduser())
    candidates.append(_ORIG_CFG_DIR)
    candidates.append(Path.home() / "Library" / "Preferences" / "atbcmder")
    candidates.append(Path.home() / ".config" / "atbcmder")

    seen = set()
    result = []
    for p in candidates:
        try:
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                result.append(resolved)
        except Exception:
            pass
    return result


def _is_xdist_worker() -> bool:
    """Return True when running inside a pytest-xdist worker process."""
    return bool(os.environ.get("PYTEST_XDIST_WORKER"))


def _backup_user_configs() -> None:
    """Back up all existing configuration files before any tests run."""
    global _DISK_BACKUP_DIR
    if _CONFIG_BACKUP_DATA:
        return

    if _DISK_BACKUP_DIR is None:
        try:
            _DISK_BACKUP_DIR = Path(tempfile.mkdtemp(prefix="atbcmder_test_backup_"))
        except Exception:
            _DISK_BACKUP_DIR = None

    for d in _get_user_config_dirs():
        existed = d.exists()
        _CONFIG_DIRS_EXISTED[d] = existed
        if not existed:
            _CONFIG_INITIAL_FILES[d] = set()
            continue

        initial_files = set()
        for f in d.rglob("*"):
            if f.is_file():
                initial_files.add(f.resolve())
                try:
                    data = f.read_bytes()
                    _CONFIG_BACKUP_DATA[f.resolve()] = data
                    if _DISK_BACKUP_DIR:
                        rel = f.resolve().relative_to(d.resolve())
                        disk_dest = _DISK_BACKUP_DIR / d.name / rel
                        disk_dest.parent.mkdir(parents=True, exist_ok=True)
                        disk_dest.write_bytes(data)
                except Exception as exc:
                    logger.warning("Failed to back up user config file %s: %s", f, exc)
        _CONFIG_INITIAL_FILES[d] = initial_files


def _restore_user_configs() -> None:
    """Restore all original configuration files and remove test artifacts."""
    # 1. Restore all original files whose content changed or that were deleted
    for file_path, original_bytes in _CONFIG_BACKUP_DATA.items():
        try:
            if not file_path.exists() or file_path.read_bytes() != original_bytes:
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_bytes(original_bytes)
        except Exception as exc:
            logger.warning("Failed to restore user config file %s: %s", file_path, exc)

    # 2. Delete any new files created inside tracked config dirs during tests
    for d, initial_files in _CONFIG_INITIAL_FILES.items():
        if not d.exists():
            continue
        try:
            for current_file in list(d.rglob("*")):
                if current_file.is_file() and current_file.resolve() not in initial_files:
                    try:
                        current_file.unlink()
                    except Exception:
                        pass
        except Exception:
            pass

    # 3. If a directory did not exist before tests, remove it if empty
    for d, existed in _CONFIG_DIRS_EXISTED.items():
        if not existed and d.exists():
            try:
                shutil.rmtree(d, ignore_errors=True)
            except Exception:
                pass


# Snapshot immediately on module load (controller / serial runs only; xdist workers stay isolated via tmp_path)
if not _is_xdist_worker():
    _backup_user_configs()
    atexit.register(_restore_user_configs)


def pytest_sessionstart(session):
    """Ensure user configs are backed up at session start."""
    if not _is_xdist_worker():
        _backup_user_configs()


def pytest_sessionfinish(session, exitstatus):
    """Restore all user configs to their pre-test state when session finishes."""
    if not _is_xdist_worker():
        _restore_user_configs()
    # Restore original module-level config paths and reset singletons
    cfg_mod._CONFIG_DIR = _ORIG_CFG_DIR
    cfg_mod._CONFIG_FILE = _ORIG_CFG_FILE
    vfs_cfg_mod._CONFIG_DIR = _ORIG_VFS_CFG_DIR
    vfs_cfg_mod._VFS_CONFIG_FILE = _ORIG_VFS_CFG_FILE
    Config._instance = None
    VFSConfig._instance = None


@pytest.fixture(autouse=True)
def _isolate_config_global(tmp_path, monkeypatch):
    """Isolate config, VFSConfig, and hotkeys to temp files so tests don't pollute real config."""
    monkeypatch.setenv("ATBCMDER_CONFIG_PATH", str(tmp_path))
    monkeypatch.setenv("DOUBLECMD_CONFIG_PATH", str(tmp_path))
    monkeypatch.setattr(cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(cfg_mod, "_CONFIG_FILE", tmp_path / "test_config.xml")
    Config._instance = None

    monkeypatch.setattr(vfs_cfg_mod, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(vfs_cfg_mod, "_VFS_CONFIG_FILE", tmp_path / "test_atbvfs.xml")
    VFSConfig._instance = None

    # Reset HotkeyManager and HotlistConfig singletons
    try:
        from atbcmder.core.hotkeys import HotkeyManager
        HotkeyManager._reset_instance()
    except Exception:
        pass
    try:
        from atbcmder.core.hotlist_config import HotlistConfig
        HotlistConfig._reset_instance()
    except Exception:
        pass

    yield

    # Clean up any pending timers / views before un-monkeypatching
    try:
        for obj in list(_TRACKED_TABLE_VIEWS):
            if hasattr(obj, "_persist_timer") and obj._persist_timer.isActive():
                obj._persist_timer.stop()
    except Exception:
        pass

    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app:
            app.processEvents()
    except Exception:
        pass

    Config._instance = None
    VFSConfig._instance = None
    # Reset HotkeyManager and HotlistConfig again on teardown to avoid cross-test pollution
    try:
        from atbcmder.core.hotkeys import HotkeyManager
        HotkeyManager._reset_instance()
    except Exception:
        pass
    try:
        from atbcmder.core.hotlist_config import HotlistConfig
        HotlistConfig._reset_instance()
    except Exception:
        pass

    # Safety check: restore user config files immediately if any test managed to alter them
    if not _is_xdist_worker():
        _restore_user_configs()


class _InMemoryKeyring:
    """Minimal keyring stand-in so tests never touch the real OS keychain."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, user: str):
        return self._store.get((service, user))

    def set_password(self, service: str, user: str, value: str) -> None:
        self._store[(service, user)] = value

    def delete_password(self, service: str, user: str) -> None:
        self._store.pop((service, user), None)


@pytest.fixture(autouse=True)
def _isolate_llm_keyring(monkeypatch):
    """Keep all OS keyring calls (LLM keys, VFS passwords, cloud tokens) in a per-test in-memory store."""
    import keyring
    from atbcmder.core import llm_config
    from atbcmder.vfs.cloud_auth import CloudAuthManager

    fake = _InMemoryKeyring()
    monkeypatch.setattr(keyring, "get_password", fake.get_password)
    monkeypatch.setattr(keyring, "set_password", fake.set_password)
    monkeypatch.setattr(keyring, "delete_password", fake.delete_password)
    monkeypatch.setattr(llm_config, "_keyring", lambda: fake)
    llm_config.LlmConfig._reset_instance()
    CloudAuthManager.reset_cache()
    yield fake
    llm_config.LlmConfig._reset_instance()
    CloudAuthManager.reset_cache()


@pytest.fixture(autouse=True)
def _mock_qmessagebox(monkeypatch):
    """Prevent QMessageBox from blocking tests."""
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Discard)


@pytest.fixture(autouse=True)
def _cleanup_io_worker_pool():
    """Shut down the IoWorkerPool's ThreadPoolExecutor after each test."""
    yield
    from atbcmder.core.io_worker_pool import IoWorkerPool
    pool = IoWorkerPool()
    if pool._executor is not None:
        try:
            pool._executor.shutdown(wait=True, cancel_futures=True)
        except Exception:
            pass
        pool._executor = None


@pytest.fixture(autouse=True)
def _cleanup_qthreadpool():
    """Wait for any stray QThreadPool tasks to finish before moving to next test."""
    yield
    from PySide6.QtCore import QThreadPool
    QThreadPool.globalInstance().waitForDone(1000)
    reap_orphaned_qthreads()


@pytest.fixture(autouse=True)
def _cleanup_i18n():
    """Reset i18n subscribers and restore default English language before and after each test."""
    try:
        from atbcmder.core import i18n
        i18n._subscribers.clear()
        i18n.change_language("en")
    except Exception:
        pass
    yield
    try:
        from atbcmder.core import i18n
        i18n._subscribers.clear()
        i18n.change_language("en")
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _cleanup_main_windows(_mock_qmessagebox):
    """Ensure all MainWindow instances, widgets, and singletons are shut down cleanly after each test."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance()
    # Zoom commands call QApplication.setFont(); restore the font so later tests see the default.
    app_font_before = _app.font() if _app is not None else None
    yield

    for obj in list(_TRACKED_MAIN_WINDOWS):
        try:
            for p in [getattr(obj, "left_panel", None), getattr(obj, "right_panel", None)]:
                if p and hasattr(p, "is_quick_view_active") and p.is_quick_view_active():
                    p.set_quick_view_mode(False)
                if p and hasattr(p, "tabs"):
                    for tab in p.tabs:
                        if hasattr(tab, "model") and tab.model:
                            tab.model.shutdown()
                        view = getattr(tab, "view", None)
                        if view and hasattr(view, "_persist_timer") and view._persist_timer.isActive():
                            view._persist_timer.stop()
            if hasattr(obj, "_tutorial_engine") and obj._tutorial_engine:
                try:
                    obj._tutorial_engine.stop()
                except Exception:
                    pass
            if hasattr(obj, "hotkey_worker") and obj.hotkey_worker:
                try:
                    obj.hotkey_worker.stop()
                    obj.hotkey_worker.wait(200)
                except Exception:
                    pass
            if hasattr(obj, "status_bar_widget") and hasattr(obj.status_bar_widget, "_popup"):
                try:
                    obj.status_bar_widget._popup.close()
                    obj.status_bar_widget._popup.deleteLater()
                except Exception:
                    pass
            if hasattr(obj, "_semantic_popup") and obj._semantic_popup:
                try:
                    obj._semantic_popup.close()
                    obj._semantic_popup.deleteLater()
                except Exception:
                    pass
            if hasattr(obj, "_cancel_all_operations"):
                try:
                    obj._cancel_all_operations()
                except Exception:
                    pass
            try:
                obj.close()
                obj.deleteLater()
            except Exception:
                pass
        except (ReferenceError, RuntimeError, Exception):
            pass

    for obj in list(_TRACKED_TABLE_VIEWS):
        try:
            if hasattr(obj, "_persist_timer") and obj._persist_timer.isActive():
                obj._persist_timer.stop()
            try:
                obj.close()
                obj.deleteLater()
            except Exception:
                pass
        except (ReferenceError, RuntimeError, Exception):
            pass

    for obj in list(_TRACKED_FS_MODELS):
        try:
            obj.shutdown()
        except (ReferenceError, RuntimeError, Exception):
            pass

    for obj in list(_TRACKED_AUDIO_PLAYERS):
        try:
            if hasattr(obj, "cleanup"):
                obj.cleanup()
            obj.close()
            obj.deleteLater()
        except (ReferenceError, RuntimeError, Exception):
            pass

    # Hide any active native tooltips between tests
    try:
        from PySide6.QtWidgets import QToolTip
        QToolTip.hideText()
    except Exception:
        pass

    # Disconnect ThemeManager singleton signal and reset between tests
    try:
        from atbcmder.core.theme_manager import ThemeManager
        tm = ThemeManager._instance
        if tm is not None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    tm.theme_changed.disconnect()
                except Exception:
                    pass
                try:
                    if getattr(tm, "_tooltip_filter_installed", False):
                        from PySide6.QtWidgets import QApplication
                        app = QApplication.instance()
                        if app is not None:
                            app.removeEventFilter(tm)
                except Exception:
                    pass
                try:
                    tm._appearance_provider.stop()
                except Exception:
                    pass
            ThemeManager._instance = None
    except Exception:
        pass

    # Stop and reset AtbSysBridge singleton controller
    try:
        from atbcmder.core.atbsys.bridge import AtbSysBridge
        bridge = AtbSysBridge._instance
        if bridge is not None:
            bridge.stop_all()
            for sig in [
                bridge.status_updated,
                bridge.status_error,
                bridge.status_unavailable,
                bridge.analyze_ready,
                bridge.analyze_error,
                bridge.analyze_unavailable,
                bridge.recent_items,
                bridge.recent_removed,
                bridge.recent_progress,
                bridge.recent_finished,
                bridge.recent_error,
                bridge.clean_scan_ready,
                bridge.clean_scan_completed,
                bridge.clean_progress,
                bridge.clean_result_ready,
                bridge.clean_completed,
                bridge.clean_error,
                bridge.clean_unavailable,
                bridge.uninstall_apps_loaded,
                bridge.uninstall_preview_ready,
                bridge.uninstall_progress,
                bridge.uninstall_result_ready,
                bridge.uninstall_completed,
                bridge.uninstall_error,
                bridge.uninstall_unavailable,
                bridge.error_occurred,
                bridge.bridge_unavailable,
                bridge.bridge_built,
            ]:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    try:
                        sig.disconnect()
                    except Exception:
                        pass
            AtbSysBridge._instance = None
    except Exception:
        pass

    # Clean up all top-level widgets that may have been created during the test
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QEvent, QThread
        app = QApplication.instance()
        if app:
            for w in list(app.topLevelWidgets()):
                try:
                    if hasattr(w, "status_bar_widget") and hasattr(w.status_bar_widget, "_popup"):
                        w.status_bar_widget._popup.close()
                        w.status_bar_widget._popup.deleteLater()
                    if hasattr(w, "_semantic_popup") and w._semantic_popup:
                        w._semantic_popup.close()
                        w._semantic_popup.deleteLater()
                    if hasattr(w, "hotkey_worker") and w.hotkey_worker:
                        w.hotkey_worker.stop()
                        w.hotkey_worker.wait(200)
                    if hasattr(w, "_editor_left") and hasattr(w, "_editor_right"):
                        w._editor_left.set_modified(False)
                        w._editor_right.set_modified(False)
                    if hasattr(w, "_is_dirty"):
                        w._is_dirty = False
                    if hasattr(w, "cleanup") and callable(w.cleanup):
                        w.cleanup()
                    for th in w.findChildren(QThread):
                        safe_qthread_cleanup(th, wait_ms=200)
                    w.close()
                    w.deleteLater()
                except Exception:
                    pass
            reap_orphaned_qthreads()
            try:
                from PySide6.QtCore import Qt
                from PySide6.QtTest import QTest
                from PySide6.QtWidgets import QWidget

                if app.keyboardModifiers() != Qt.KeyboardModifier.NoModifier:
                    _mod_sink = QWidget()
                    QTest.keyRelease(_mod_sink, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier)
                    _mod_sink.deleteLater()
                    del _mod_sink
            except Exception:
                pass
            try:
                _release_stuck_mouse_buttons(app)
            except Exception:
                pass
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
            gc.collect()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
            app.setStyleSheet("")
            try:
                app.setPalette(app.style().standardPalette())
            except Exception:
                pass
            if app_font_before is not None and app.font() != app_font_before:
                app.setFont(app_font_before)
            while app.overrideCursor() is not None:
                app.restoreOverrideCursor()
            try:
                app.clipboard().clear()
            except Exception:
                pass
    except Exception:
        pass



def _release_stuck_mouse_buttons(app) -> None:
    """Release any mouse button a test pressed but never let go.

    A press whose release never reached a window (seen after
    tests/tutorial/test_tutorial_overlay.py::test_tutorial_overlay_mouse_double_click_and_move
    on macOS) leaves ``QApplication.mouseButtons()`` reporting a
    held button for the rest of the worker process, and code that waits for a drag
    to end (memory reclamation) then never runs in later tests.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget

    if app.mouseButtons() == Qt.MouseButton.NoButton:
        return
    sink = QWidget()
    sink.resize(10, 10)
    sink.show()  # a real window, so the release updates the application's button state
    try:
        for button in (
            Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton,
            Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton,
        ):
            if app.mouseButtons() & button:
                QTest.mouseRelease(sink, button, Qt.KeyboardModifier.NoModifier, QPoint(5, 5))
    finally:
        sink.close()
        sink.deleteLater()


@pytest.fixture(autouse=True)
def _mock_qfileiconprovider(monkeypatch):
    """Prevent QFileIconProvider from hanging on headless macOS runners."""
    from PySide6.QtWidgets import QFileIconProvider
    def dummy_icon(*args, **kwargs):
        from PySide6.QtWidgets import QApplication, QStyle
        app = QApplication.instance()
        if app:
            return app.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        from PySide6.QtGui import QIcon
        return QIcon()
    monkeypatch.setattr(QFileIconProvider, "icon", dummy_icon)


