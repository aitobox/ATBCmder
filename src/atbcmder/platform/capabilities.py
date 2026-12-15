"""Platform capability layer: which features exist on the running OS.

Every UI surface (menus, toolbars, context menus, options pages, viewer panels, VFS
dialogs, tutorial steps) asks :func:`feature_available` before offering a feature that
only macOS provides, so the Linux edition hides it instead of showing a dead entry.
Command handlers that a hotkey or the command line can still reach call
:func:`notify_feature_unavailable` and return, rather than opening a macOS-only panel.

macOS keeps every feature: each check returns ``True`` on ``darwin``.
"""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Final, Literal

from atbcmder.core.i18n import safe_tr, tr

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

IS_MACOS: Final[bool] = sys.platform == "darwin"
IS_LINUX: Final[bool] = sys.platform.startswith("linux")

# Where the free Linux edition points people who want ATBCmder for macOS.
MACOS_PROMO_URL: Final[str] = "https://cmder.aitobox.com"

FeatureName = Literal[
    "system_clean",
    "app_uninstall",
    "finder_color_tags",
    "quicklook",
    "iwork_quicklook",
    "share_sheet",
    "airdrop",
    "app_sandbox",
    "storekit_licensing",
    "smb_mount",
    "volume_eject",
    "spotlight_search",
    "recent_changes",
]

SYSTEM_CLEAN: Final = "system_clean"
APP_UNINSTALL: Final = "app_uninstall"
FINDER_COLOR_TAGS: Final = "finder_color_tags"
QUICKLOOK: Final = "quicklook"
IWORK_QUICKLOOK: Final = "iwork_quicklook"
SHARE_SHEET: Final = "share_sheet"
AIRDROP: Final = "airdrop"
APP_SANDBOX: Final = "app_sandbox"
STOREKIT_LICENSING: Final = "storekit_licensing"
SMB_MOUNT: Final = "smb_mount"
VOLUME_EJECT: Final = "volume_eject"
SPOTLIGHT_SEARCH: Final = "spotlight_search"
RECENT_CHANGES: Final = "recent_changes"

ALL_FEATURES: Final[frozenset[str]] = frozenset(
    {
        SYSTEM_CLEAN,
        APP_UNINSTALL,
        FINDER_COLOR_TAGS,
        QUICKLOOK,
        IWORK_QUICKLOOK,
        SHARE_SHEET,
        AIRDROP,
        APP_SANDBOX,
        STOREKIT_LICENSING,
        SMB_MOUNT,
        VOLUME_EJECT,
        SPOTLIGHT_SEARCH,
        RECENT_CHANGES,
    }
)

# Features that rely on macOS frameworks or tools and have no Linux counterpart in v1.
_MACOS_ONLY: Final[frozenset[str]] = frozenset(
    {
        SYSTEM_CLEAN,
        APP_UNINSTALL,
        FINDER_COLOR_TAGS,
        QUICKLOOK,
        IWORK_QUICKLOOK,
        SHARE_SHEET,
        AIRDROP,
        APP_SANDBOX,
        STOREKIT_LICENSING,
        SMB_MOUNT,
        SPOTLIGHT_SEARCH,
    }
)


def feature_available(
    feature: str,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> bool:
    """Return whether *feature* works on *platform_name* (default: the running OS).

    Raises ``ValueError`` for a name that is not a known feature, so a typo fails fast
    instead of silently hiding a menu entry.
    """
    if feature not in ALL_FEATURES:
        raise ValueError(f"Unknown platform feature: {feature!r}")
    name = sys.platform if platform_name is None else platform_name
    if name == "darwin":
        return True
    if feature in _MACOS_ONLY:
        return False
    if feature == VOLUME_EJECT:
        if name.startswith("linux"):
            return which("udisksctl") is not None
        return False
    # recent_changes runs on the atbsys bridge, which has a Linux build.
    return True


def is_packaged_build(
    exe_dir: Path | None = None,
    *,
    is_compiled: bool | None = None,
) -> bool:
    """Return True when running from a frozen app or Nuitka standalone bundle.

    Nuitka leaves ``sys.frozen`` unset but defines ``__compiled__`` in compiled
    modules, and Linux packages place an ``install_source`` marker next to the
    executable, so any of those indicates a packaged build.
    """
    if getattr(sys, "frozen", False):
        return True
    compiled = ("__compiled__" in globals()) if is_compiled is None else is_compiled
    if compiled:
        return True
    target_dir = Path(sys.executable).resolve().parent if exe_dir is None else exe_dir
    return (target_dir / "install_source").is_file()


def notify_feature_unavailable(parent: QWidget | None, feature_title: str) -> None:
    """Tell the user that *feature_title* is not offered on this platform.

    Shows an information box when a ``QApplication`` exists, otherwise only logs, so a
    command reached from the command line or a test never crashes.
    """
    title = tr("Feature Unavailable")
    message = safe_tr("%s is not available on Linux.", feature_title)
    logger.info("Feature unavailable on %s: %s", sys.platform, feature_title)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        return
    if QApplication.instance() is None:
        return
    QMessageBox.information(parent, title, message)
