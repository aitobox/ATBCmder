import pytest
from atbcmder.core.config import Config
import atbcmder.core.config as cfg_mod
import atbcmder.vfs.vfs_config as vfs_cfg_mod
from atbcmder.vfs.vfs_config import VFSConfig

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

    # Reset HotkeyManager singleton so it reloads defaults from CommandRegistry
    try:
        from atbcmder.core.hotkeys import HotkeyManager
        HotkeyManager._reset_instance()
    except Exception:
        pass

    yield
    Config._instance = None
    VFSConfig._instance = None
    # Reset HotkeyManager again on teardown to avoid cross-test pollution
    try:
        from atbcmder.core.hotkeys import HotkeyManager
        HotkeyManager._reset_instance()
    except Exception:
        pass

@pytest.fixture(autouse=True)
def _mock_qmessagebox(monkeypatch):
    """Prevent QMessageBox from blocking tests."""
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)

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


@pytest.fixture(autouse=True)
def _cleanup_i18n():
    """Reset i18n subscribers and restore default English language after each test."""
    yield
    try:
        from atbcmder.core import i18n
        i18n._subscribers.clear()
        i18n.change_language("en")
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _cleanup_main_windows():
    """Ensure all MainWindow instances and FileSystemModels are shut down cleanly after each test."""
    yield
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.fs_model import FileSystemModel
    import gc

    for obj in list(gc.get_objects()):
        try:
            if isinstance(obj, MainWindow):
                for p in [getattr(obj, "left_panel", None), getattr(obj, "right_panel", None)]:
                    if p and hasattr(p, "tabs"):
                        for tab in p.tabs:
                            if hasattr(tab, "model") and tab.model:
                                tab.model.shutdown()
                try:
                    obj.close()
                except Exception:
                    pass
            elif isinstance(obj, FileSystemModel):
                obj.shutdown()
        except (ReferenceError, RuntimeError, Exception):
            pass

