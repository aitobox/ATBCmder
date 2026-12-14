"""Show files in the desktop's file manager ("Reveal in Finder" on macOS).

macOS uses ``open -R``. Linux asks the running file manager through the freedesktop
``org.freedesktop.FileManager1.ShowItems`` D-Bus call, which selects the item in its
folder (Nautilus, Dolphin, Nemo, Caja, Thunar...), and falls back to opening the parent
folder with ``xdg-open`` when no file manager answers.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)

_DBUS_TIMEOUT_S = 3


def reveal_in_file_manager_label(platform_name: str | None = None) -> str:
    """Return the translated menu/button text for revealing a file."""
    name = sys.platform if platform_name is None else platform_name
    if name == "darwin":
        return tr("Reveal in Finder")
    return tr("Show in File Manager")


def reveal_in_file_manager_msgid(platform_name: str | None = None) -> str:
    """Return the untranslated msgid behind :func:`reveal_in_file_manager_label`."""
    name = sys.platform if platform_name is None else platform_name
    return "Reveal in Finder" if name == "darwin" else "Show in File Manager"


def _local_paths(paths: Iterable[str]) -> list[str]:
    return [p for p in paths if p and "://" not in p and os.path.lexists(p)]


def _start(argv: list[str]) -> bool:
    try:
        subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError as exc:
        logger.warning("Could not start %s: %s", argv[0], exc)
        return False


def _dbus_show_items(paths: list[str], which: Callable[[str], str | None]) -> bool:
    dbus_send = which("dbus-send")
    if not dbus_send:
        return False
    uris = ",".join(Path(p).absolute().as_uri() for p in paths)
    argv = [
        dbus_send, "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
        "--type=method_call", "/org/freedesktop/FileManager1",
        "org.freedesktop.FileManager1.ShowItems", f"array:string:{uris}", "string:",
    ]
    try:
        result = subprocess.run(argv, capture_output=True, timeout=_DBUS_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.info("FileManager1.ShowItems failed: %s", exc)
        return False
    return result.returncode == 0


def reveal_paths_in_file_manager(
    paths: Iterable[str],
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> bool:
    """Show *paths* selected in the file manager. Return ``False`` when nothing opened.

    Remote (``vfs://``, ``sftp://`` ...) and missing paths are skipped.
    """
    existing = _local_paths(paths)
    if not existing:
        return False
    name = sys.platform if platform_name is None else platform_name
    if name == "darwin":
        return _start(["open", "-R", *existing])
    if name == "win32":
        return _start(["explorer", f"/select,{os.path.normpath(existing[0])}"])
    if _dbus_show_items(existing, which):
        return True
    first = existing[0]
    folder = os.path.dirname(os.path.abspath(first)) or "/"
    xdg_open = which("xdg-open")
    if not xdg_open:
        logger.warning("No file manager found to show %s", first)
        return False
    return _start([xdg_open, folder or "/"])


def reveal_path_in_file_manager(path: str, **kwargs: object) -> bool:
    """Show one *path* in the file manager; see :func:`reveal_paths_in_file_manager`."""
    return reveal_paths_in_file_manager([path], **kwargs)  # type: ignore[arg-type]
