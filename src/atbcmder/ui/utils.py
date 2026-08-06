"""
UI utility functions, including icon loaders and formatters.
"""
from __future__ import annotations

from pathlib import Path
from PySide6.QtGui import QIcon


def get_action_icon(command_id: str | None, icon_name: str | None = None) -> QIcon:
    """
    Load an icon from atbcmder/resources/icons/.
    Fallback order:
    1. icon_name + '.png' if icon_name is specified.
    2. command_id.lower() + '.png' if command_id is specified.
    3. Manual fallback mapping for known mismatches in default definitions.
    4. Return empty QIcon() if not found.
    """
    icons_dir = Path(__file__).parent.parent / "resources" / "icons"

    # Custom fallback mapping for common mismatch names in default toolbar definitions
    fallbacks = {
        "folder-new": "cm_makedir.png",
        "edit-rename": "cm_rename.png",
        "document-preview": "cm_view.png",
        "folder-sync": "cm_syncdirs.png",
    }

    # 1. Try icon_name
    if icon_name:
        p = icons_dir / f"{icon_name}.png"
        if p.exists():
            return QIcon(str(p))
        mapped_name = fallbacks.get(icon_name)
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
    """Return the main application icon using AppIcon.icns."""
    root_p = Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns"
    if root_p.exists():
        return QIcon(str(root_p))
        
    # Fallbacks
    icons_dir = Path(__file__).parent.parent / "resources" / "icons"
    p = icons_dir / "logo2.png"
    if p.exists():
        return QIcon(str(p))
    root_p = Path(__file__).parent.parent.parent.parent / "resource" / "images" / "logo2.png"
    if root_p.exists():
        return QIcon(str(root_p))
    return get_action_icon(None, "cm_restorefromtray")


def get_tray_icon() -> QIcon:
    """Return the tray icon using AppIcon.icns."""
    import sys
    root_p = Path(__file__).parent.parent.parent.parent / "resource" / "AppIcon.icns"
    if root_p.exists():
        icon = QIcon(str(root_p))
    else:
        icon = get_app_icon()
        
    # Commented out setIsMask so the custom tray icon design shows with its original colors
    # if sys.platform == "darwin":
    #     icon.setIsMask(True)
        
    return icon
