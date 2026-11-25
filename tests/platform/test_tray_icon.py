import sys
from pathlib import Path
from PySide6.QtGui import QIcon, QGuiApplication
from PySide6.QtWidgets import QApplication

from atbcmder.ui.utils import get_tray_icon
from tests._paths import REPO_ROOT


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


_PACKAGING_SCRIPTS = [
    "scripts/build_app_dmg.sh",
    "scripts/build_app_nuitka.sh",
    "scripts/build_app_nuitka_for_store.sh",
    "scripts/ci/build_target.sh",
    "scripts/ci/package_store_pkg.sh",
]
_REPO_ROOT = REPO_ROOT


def test_build_scripts_do_not_regenerate_app_icon():
    """Builds must ship the committed AppIcon.icns, never one resampled from PNG art (#184)."""
    for rel in _PACKAGING_SCRIPTS:
        text = (_REPO_ROOT / rel).read_text(encoding="utf-8")
        assert '-nt "$ICON_PATH"' not in text, rel
        assert "build_icons.sh" not in text, rel


def test_build_scripts_verify_bundled_icon():
    """Each packaging script verifies the bundled icns is byte-identical to the source (#184)."""
    for rel in _PACKAGING_SCRIPTS:
        text = (_REPO_ROOT / rel).read_text(encoding="utf-8")
        assert 'cmp -s' in text and 'Contents/Resources/AppIcon.icns' in text, rel


def test_get_app_icon_path_in_bundle_skips_png_fallback(qapp, monkeypatch, tmp_path):
    """Inside a .app bundle without icns, defer to CFBundleIconFile instead of PNG logos (#184)."""
    import atbcmder.ui.utils as utils

    contents = tmp_path / "ATBCmder.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Info.plist").write_text("<plist/>")
    (contents / "MacOS" / "resource" / "images").mkdir(parents=True)
    (contents / "MacOS" / "resource" / "images" / "logo.png").write_bytes(b"png")
    monkeypatch.setattr(sys, "executable", str(contents / "MacOS" / "ATBCmder"))

    original_exists = Path.exists

    def mock_exists(self):
        # Hide the source-tree candidates so only the fake bundle is visible.
        if not str(self).startswith(str(tmp_path)):
            return False
        return original_exists(self)

    monkeypatch.setattr(Path, "exists", mock_exists)
    assert utils.get_app_icon_path() is None


def test_get_app_icon_path_in_bundle_prefers_resources_icns(qapp, monkeypatch, tmp_path):
    """A packaged bundle resolves Contents/Resources/AppIcon.icns (#184)."""
    import atbcmder.ui.utils as utils

    contents = tmp_path / "ATBCmder.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    (contents / "Info.plist").write_text("<plist/>")
    icns = contents / "Resources" / "AppIcon.icns"
    icns.write_bytes(b"icns")
    monkeypatch.setattr(sys, "executable", str(contents / "MacOS" / "ATBCmder"))
    assert utils.get_app_icon_path() == icns
