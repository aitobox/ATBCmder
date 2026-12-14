"""First-run defaults for Linux.

The bundled ``default_*.xml`` resources describe a macOS install (``/Volumes``,
``Menlo``, ``/Applications``, iCloud Drive). They stay untouched for macOS; on a
fresh Linux install these helpers rewrite the copied configuration with paths and
fonts that exist on a Linux desktop.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

LINUX_FAVTAB_SET_NAME = "Linux Common Directories"

# (name, path) pairs for the Directory Hotlist on a fresh Linux install.
LINUX_HOTLIST_ITEMS: tuple[tuple[str, str], ...] = (
    ("Home", "~/"),
    ("Desktop", "~/Desktop"),
    ("Downloads", "~/Downloads"),
    ("Documents", "~/Documents"),
    ("Pictures", "~/Pictures"),
    ("Videos", "~/Videos"),
    ("Music", "~/Music"),
    ("Home Folders", "/home"),
    ("Removable Media", "/media"),
    ("Mounts", "/mnt"),
    ("Temp", "/tmp"),
)

_LINUX_LEFT_TABS = ("~/Desktop", "~/Downloads", "~/Documents", "~/Pictures", "~/Videos")
_LINUX_RIGHT_TABS = ("~", "~/Music", "/media", "/mnt", "/tmp")

# Preferred fixed-width families on Linux, best first.
LINUX_MONOSPACE_FAMILIES: tuple[str, ...] = (
    "JetBrains Mono",
    "DejaVu Sans Mono",
    "Noto Sans Mono",
    "Liberation Mono",
    "Ubuntu Mono",
    "Monospace",
)


def is_linux_platform(platform_name: str | None = None) -> bool:
    """Return whether *platform_name* (default: the running OS) is Linux."""
    name = sys.platform if platform_name is None else platform_name
    return name.startswith("linux")


def monospace_family(platform_name: str | None = None) -> str:
    """Return the fixed-width font family to use for the viewer, editor and terminal."""
    if not is_linux_platform(platform_name):
        return "Menlo"
    try:
        from PySide6.QtGui import QFontDatabase, QGuiApplication

        if QGuiApplication.instance() is not None:
            installed = set(QFontDatabase.families())
            for family in LINUX_MONOSPACE_FAMILIES:
                if family in installed:
                    return family
            system = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
            if system:
                return system
    except Exception as exc:  # pragma: no cover - Qt font database unavailable
        logger.debug("Could not query the font database: %s", exc)
    # fontconfig resolves the generic "Monospace" alias on every desktop.
    return "Monospace"


def apply_linux_config_defaults(cfg: Any, *, home: Path | None = None) -> None:
    """Rewrite a freshly copied ``atbcmder.xml`` with Linux paths and fonts."""
    home_path = str(home if home is not None else Path.home())
    cfg.set("panels", "left_path", home_path)
    cfg.set("panels", "right_path", home_path)
    family = monospace_family("linux")
    for section in ("viewer", "editor"):
        if cfg.get(section, "font_name", default="") in ("", "Menlo"):
            cfg.set(section, "font_name", family)
    data = getattr(cfg, "_data", None)
    if isinstance(data, dict):
        # The legacy in-config hotlist only holds a macOS path; atbhotlist.xml owns it now.
        data.pop("hotlist", None)


def linux_hotlist_data() -> dict[str, Any]:
    """Return the Directory Hotlist settings for a fresh Linux install."""
    from atbcmder.core.hotlist_config import DEFAULT_HOTLIST

    data = {key: value for key, value in DEFAULT_HOTLIST.items() if key != "items"}
    data["items"] = [{"name": name, "path": path} for name, path in LINUX_HOTLIST_ITEMS]
    return data


def linux_favtab_data() -> dict[str, Any]:
    """Return the Favorite Tabs settings for a fresh Linux install."""

    def _tabs(paths: tuple[str, ...]) -> list[dict[str, str]]:
        return [{"path": path, "lock_mode": "normal"} for path in paths]

    return {
        "last_loaded": LINUX_FAVTAB_SET_NAME,
        "sets": [
            {
                "name": LINUX_FAVTAB_SET_NAME,
                "left_tabs": _tabs(_LINUX_LEFT_TABS),
                "right_tabs": _tabs(_LINUX_RIGHT_TABS),
            }
        ],
    }


def write_linux_hotlist(path: Path) -> None:
    """Write the Linux Directory Hotlist to *path* (``atbhotlist.xml``)."""
    _write(path, linux_hotlist_data())


def write_linux_favtab(path: Path) -> None:
    """Write the Linux Favorite Tabs set to *path* (``atbfavtab.xml``)."""
    _write(path, linux_favtab_data())


def _write(path: Path, data: dict[str, Any]) -> None:
    from atbcmder.core.config import Config
    from atbcmder.core.version_manager import get_current_version

    path.parent.mkdir(parents=True, exist_ok=True)
    Config.write_xml(path, data, with_meta=False, app_version=get_current_version())
