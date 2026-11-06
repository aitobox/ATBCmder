"""Validation of server-controlled remote entry names (issue #118).

Remote listings (FTP MLSD, WebDAV, cloud drives) are attacker-controllable.
A name such as ``../../.zshrc`` or ``a/../../x`` must never be joined onto a
destination path, otherwise a download escapes the target folder.
"""

from __future__ import annotations

import os

_SEPARATORS = tuple(sep for sep in {"/", os.sep, os.altsep} if sep)


def is_safe_remote_name(name: str) -> bool:
    """Return True if ``name`` is a single, non-traversing path component."""
    if not name or name in (".", ".."):
        return False
    if "\x00" in name or any(sep in name for sep in _SEPARATORS):
        return False
    if os.path.splitdrive(name)[0]:
        return False
    return True


def safe_local_child(dest_dir: str, name: str) -> str | None:
    """Join ``name`` onto ``dest_dir`` only if the result stays inside ``dest_dir``."""
    if not is_safe_remote_name(name):
        return None
    child = os.path.join(dest_dir, name)
    root = os.path.normpath(os.path.abspath(dest_dir))
    try:
        if os.path.commonpath((root, os.path.normpath(os.path.abspath(child)))) != root:
            return None
    except ValueError:
        return None
    return child


def sanitize_display_name(name: str) -> str:
    """Map a name that may legally contain separators (e.g. Google Drive) to a safe component."""
    cleaned = name.replace("\x00", "").replace("/", "_").replace("\\", "_")
    if cleaned in ("", ".", ".."):
        cleaned = "_" + cleaned
    if os.path.splitdrive(cleaned)[0]:
        cleaned = cleaned.replace(":", "_")
    return cleaned
