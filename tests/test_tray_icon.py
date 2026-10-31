import sys
from pathlib import Path
from PySide6.QtGui import QIcon, QGuiApplication
from PySide6.QtWidgets import QApplication

from atbcmder.ui.utils import get_tray_icon


def test_get_tray_icon_without_app(monkeypatch):
    """When no QGuiApplication instance exists, should return empty QIcon without crashing."""
    monkeypatch.setattr(QGuiApplication, "instance", lambda: None)
    icon = get_tray_icon()
    assert isinstance(icon, QIcon)
    assert icon.isNull()


def test_get_tray_icon_with_app(qapp):
    """When QGuiApplication exists, should return valid non-null tray icon."""
    icon = get_tray_icon()
    assert isinstance(icon, QIcon)
    assert not icon.isNull()

    # Pixmap should render properly
    pixmap = icon.pixmap(22, 22)
    assert not pixmap.isNull()
    assert pixmap.width() > 0
    assert pixmap.height() > 0

    # On macOS, it must be marked as mask (template image)
    if sys.platform == "darwin":
        assert icon.isMask() is True


def test_get_tray_icon_fallback_when_file_missing(qapp, monkeypatch, tmp_path):
    """If tray icon files are missing, it should fall back to app icon without crashing."""
    import atbcmder.ui.utils as utils_mod
    original_exists = Path.exists

    # Mock Path.exists to return False for tray_icon paths
    def mock_exists(self):
        if "tray_icon" in str(self):
            return False
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", mock_exists)
    icon = get_tray_icon()
    assert isinstance(icon, QIcon)


def test_get_app_icon_path(qapp):
    """Test get_app_icon_path returns existing icon path."""
    from atbcmder.ui.utils import get_app_icon_path
    path = get_app_icon_path()
    assert path is not None
    assert path.exists()


def test_get_app_icon_high_res_first_on_darwin(qapp):
    """Ensure get_app_icon() exposes high-res size first so Qt 6.9 never picks 16x16."""
    from atbcmder.ui.utils import get_app_icon
    from atbcmder.smoke_test import check_app_icon_integrity

    icon = get_app_icon()
    assert not icon.isNull()
    sizes = icon.availableSizes()
    assert sizes, "Expected non-empty availableSizes() from get_app_icon()"
    if sys.platform == "darwin":
        assert sizes[0].width() >= 512
        assert sizes[0].height() >= 512
    check_app_icon_integrity()
