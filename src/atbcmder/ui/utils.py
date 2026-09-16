"""
UI utility functions, including icon loaders and formatters.
"""
from __future__ import annotations

from pathlib import Path
from PySide6.QtGui import QIcon


_THEME_FALLBACKS = {
    "cm_makedir": "folder-new",
    "folder-new": "folder-new",
    "cm_rename": "edit-rename",
    "edit-rename": "edit-rename",
    "cm_view": "document-preview",
    "document-preview": "document-preview",
    "cm_syncdirs": "folder-sync",
    "folder-sync": "folder-sync",
    "cm_copy": "edit-copy",
    "cm_packfiles": "archive-insert",
    "cm_unpackfiles": "archive-extract",
    "cm_delete": "edit-delete",
    "cm_search": "system-search",
    "cm_refresh": "view-refresh",
}

_FALLBACKS = {
    "folder-new": "cm_makedir.png",
    "edit-rename": "cm_rename.png",
    "document-preview": "cm_view.png",
    "folder-sync": "cm_syncdirs.png",
}

def get_action_icon(command_id: str | None, icon_name: str | None = None) -> QIcon:
    """
    Load an icon from atbcmder/resources/icons/.
    Fallback order:
    0. Native QIcon theme for common macOS operations (monochromatic)
    1. icon_name + '.png' if icon_name is specified.
    2. command_id.lower() + '.png' if command_id is specified.
    3. Manual fallback mapping for known mismatches in default definitions.
    4. Return empty QIcon() if not found.
    """
    theme_name = None
    if command_id and command_id.lower() in _THEME_FALLBACKS:
        theme_name = _THEME_FALLBACKS[command_id.lower()]
    elif icon_name and icon_name in _THEME_FALLBACKS:
        theme_name = _THEME_FALLBACKS[icon_name]
        
    if theme_name and QIcon.hasThemeIcon(theme_name):
        return QIcon.fromTheme(theme_name)

    icons_dir = Path(__file__).parent.parent / "resources" / "icons"

    # 1. Try icon_name
    if icon_name:
        p = icons_dir / f"{icon_name}.png"
        if p.exists():
            return QIcon(str(p))
        mapped_name = _FALLBACKS.get(icon_name)
        if mapped_name:
            p = icons_dir / mapped_name
            if p.exists():
                return QIcon(str(p))

    # 2. Try command_id.lower()
    if command_id:
        p = icons_dir / f"{command_id.lower()}.png"
        if p.exists():
            return QIcon(str(p))

    return QIcon()


def get_app_icon() -> QIcon:
    """Return the main application icon using AppIcon.icns.

    Returns an empty QIcon immediately if no QGuiApplication exists (e.g.,
    during unit tests that mock QApplication) to prevent a Qt abort.
    """
    import sys
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None:
        return QIcon()

    candidates = [
        # Packaged path
        Path(sys.executable).parent / "resource" / "AppIcon.icns",
        # Source path
        Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns"
    ]

    for c in candidates:
        if c.exists():
            return QIcon(str(c))

    # Fallbacks
    fallback_pngs = [
        Path(sys.executable).parent / "resource" / "images" / "IconComposer-iOS-Default-1024x1024@1x.png",
        Path(__file__).parent.parent.parent.parent / "resource" / "images" / "IconComposer-iOS-Default-1024x1024@1x.png",
        Path(__file__).parent.parent / "resources" / "icons" / "logo2.png",
        Path(sys.executable).parent / "resource" / "images" / "logo2.png",
        Path(__file__).parent.parent.parent.parent / "resource" / "images" / "logo2.png"
    ]

    for p in fallback_pngs:
        if p.exists():
            return QIcon(str(p))

    return get_action_icon(None, "cm_restorefromtray")


def get_tray_icon() -> QIcon:
    """Return the dedicated monochrome tray icon.

    On macOS, sets isMask=True so the system automatically adapts to light and
    dark menu bars. On other platforms, adapts based on palette brightness.
    Returns an empty QIcon immediately if no QGuiApplication exists to prevent
    a Qt abort during tests.
    """
    import sys
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() is None:
        return QIcon()

    # Determine if we should prefer a light/white icon (for dark taskbars on non-macOS)
    is_dark_theme = False
    if sys.platform != "darwin":
        try:
            palette = QGuiApplication.palette()
            if palette.windowText().color().lightness() > 128:
                is_dark_theme = True
        except Exception:
            pass

    # Order candidates: prefer dedicated monochrome tray_icon SVG/PNG
    candidate_names = []
    if is_dark_theme:
        candidate_names.extend(["tray_icon_white.svg", "tray_icon_white.png"])
    candidate_names.extend(["tray_icon.svg", "tray_icon.png"])

    search_dirs = [
        Path(__file__).parent.parent / "resources" / "icons",
        Path(__file__).parent.parent.parent.parent / "resource" / "images",
        Path(sys.executable).parent / "resource" / "images",
    ]

    for name in candidate_names:
        for d in search_dirs:
            p = d / name
            if p.exists():
                icon = QIcon(str(p))
                if not icon.isNull():
                    if sys.platform == "darwin":
                        icon.setIsMask(True)
                    return icon

    # Fallback to legacy AppIcon or app_icon
    root_p = Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns"
    if root_p.exists():
        icon = QIcon(str(root_p))
    else:
        icon = get_app_icon()

    if sys.platform == "darwin":
        icon.setIsMask(True)

    return icon

