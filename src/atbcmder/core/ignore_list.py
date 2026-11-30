"""
Ignore list: file and folder masks hidden from the panels (DC's ``gIgnoreListFile``).

The masks live in a plain text file, one per line (``ignorelist.txt`` in the config folder
by default). As in DC's ``MatchesMaskListEx``:

* a mask that starts with ``/`` (or ``~``) is matched against the full path, any other
  mask against the name only;
* a mask that ends with ``/`` matches folders only;
* a line may hold several masks separated by ``;``; matching ignores case.

``cm_SwitchIgnoreList`` turns the list on and off; Preferences > Ignore List edits it.
"""

from __future__ import annotations

import fnmatch
import logging
import os
from pathlib import Path

from atbcmder.core.config import Config, config_directory

logger = logging.getLogger(__name__)

SECTION = "ignore_list"
DEFAULT_FILE_NAME = "ignorelist.txt"

_cache: dict[str, tuple[float, int, tuple[tuple[str, bool, bool], ...]]] = {}


def is_enabled(cfg: Config | None = None) -> bool:
    return bool((cfg or Config()).get(SECTION, "enabled", default=False))


def list_file(cfg: Config | None = None) -> Path:
    """Return the ignore list file, with ``~`` and environment variables expanded."""
    raw = str((cfg or Config()).get(SECTION, "file", default="") or "").strip()
    if not raw:
        return config_directory() / DEFAULT_FILE_NAME
    return Path(os.path.expandvars(os.path.expanduser(raw)))


def read_masks(path: Path) -> list[str]:
    """Return the non-empty lines of *path*; a missing or unreadable file yields ``[]``."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    except OSError as exc:
        logger.warning("Cannot read the ignore list %s: %s", path, exc)
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def write_masks(path: Path, masks: list[str]) -> None:
    """Write *masks* to *path*, one per line, creating the folder if needed. Raises OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{mask}\n" for mask in masks), encoding="utf-8")
    _cache.pop(str(path), None)


def _compile(masks: list[str]) -> tuple[tuple[str, bool, bool], ...]:
    compiled: list[tuple[str, bool, bool]] = []
    for line in masks:
        for mask in line.split(";"):
            mask = mask.strip()
            if not mask:
                continue
            dirs_only = len(mask) > 1 and mask.endswith("/")
            if dirs_only:
                mask = mask.rstrip("/")
            mask = os.path.expanduser(mask)
            compiled.append((mask.casefold(), mask.startswith("/"), dirs_only))
    return tuple(compiled)


def active_masks(cfg: Config | None = None) -> tuple[tuple[str, bool, bool], ...]:
    """Return the compiled masks when the ignore list is on, else ``()``.

    The file is re-read only when its modification time or size changes.
    """
    cfg = cfg or Config()
    if not is_enabled(cfg):
        return ()
    path = list_file(cfg)
    try:
        st = path.stat()
    except OSError:
        return ()
    key = str(path)
    cached = _cache.get(key)
    if cached is not None and cached[0] == st.st_mtime and cached[1] == st.st_size:
        return cached[2]
    compiled = _compile(read_masks(path))
    _cache[key] = (st.st_mtime, st.st_size, compiled)
    return compiled


def is_ignored(name: str, path: str, is_dir: bool, masks: tuple[tuple[str, bool, bool], ...]) -> bool:
    """Whether the entry *name* at *path* matches one of the compiled *masks*."""
    if name == "..":
        return False
    for mask, absolute, dirs_only in masks:
        if dirs_only and not is_dir:
            continue
        subject = os.path.normpath(path) if absolute else name
        if fnmatch.fnmatchcase(subject.casefold(), mask):
            return True
    return False
