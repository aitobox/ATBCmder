"""Path expansion utilities for ATBCmder.

Provides a single ``expand_path()`` function that resolves all supported
variable notations in a path string:

* ``~`` / ``~/…``         – current user's home directory (POSIX)
* ``$VAR`` / ``${VAR}``   – Unix-style environment variables
* ``%VAR%``               – Windows/Double-Commander style env variables
* ``%COMMANDER_PATH%``    – directory containing the atbcmder package
* ``%PROGRAM_PATH%``      – alias for %COMMANDER_PATH%
* ``%HOME%``              – current user's home directory
* ``%TEMP%`` / ``%TMP%``  – system temporary directory
* ``%CURRENTUSER%``       – login name of the running user
* ``%ATBCMDER_CONFIG_PATH%`` / ``%ATMCMDER_CONFIG_PATH%``
                          – user config directory for ATBCmder

All other ``%…%`` tokens are looked up in ``os.environ``; unrecognised
tokens are left unchanged so that broken config values don't silently
explode into empty strings.

Notes
-----
On macOS, when running inside the App Sandbox, ``os.path.expanduser("~")``
and ``Path.home()`` resolve to the container Data directory
(``~/Library/Containers/<bundle-id>/Data``) rather than the real user home
directory.  Use :func:`real_home` instead of those calls whenever you need
the actual user home directory (e.g. for panel navigation, sidebar bookmarks,
or path expansion).
"""
from __future__ import annotations

import getpass
import os
import re
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

_PERCENT_VAR_RE = re.compile(r"%([^%]+)%")


def real_home() -> str:
    """Return the real user home directory, bypassing macOS sandbox remapping.

    Inside the macOS App Sandbox ``os.path.expanduser("~")`` and
    ``Path.home()`` return the container Data directory instead of the
    actual home directory (e.g. ``/Users/alice/Library/Containers/…/Data``).
    This function queries the ``passwd`` database directly, which always
    contains the real home directory regardless of sandbox state.

    On non-sandboxed systems or when outside Darwin, this returns
    ``os.path.expanduser("~")``.

    Returns:
        Absolute path to the real user home directory as a string.
    """
    if sys.platform == "darwin":
        if "APP_SANDBOX_CONTAINER_ID" in os.environ or "/Library/Containers/" in os.environ.get("HOME", ""):
            try:
                import pwd  # noqa: PLC0415 – available on all POSIX systems
                pw_entry = pwd.getpwuid(os.getuid())
                real = pw_entry.pw_dir
                if real and os.path.isdir(real):
                    return real
            except Exception:  # noqa: BLE001 – fall through gracefully
                pass
    return os.path.expanduser("~")


def expand_user(path: str) -> str:
    """Expand ``~`` and ``~/…`` constructions using :func:`real_home`.

    Ensures that ``~`` and ``~/…`` resolve to the actual user home directory
    instead of the macOS App Sandbox container Data directory.

    Args:
        path: Path string possibly starting with ``~``.

    Returns:
        Expanded path string.
    """
    if not path:
        return path
    if path == "~" or path == "~/" or path == "~\\":
        return real_home()
    if path.startswith("~/") or path.startswith("~\\"):
        return os.path.join(real_home(), path[2:])
    return os.path.expanduser(path)


@lru_cache(maxsize=1)
def _commander_path() -> str:
    """Absolute path to the repository / installed package root.

    Resolves to the directory that *contains* the ``src/atbcmder`` tree,
    i.e. the project root, matching Double Commander's ``%COMMANDER_PATH%``
    semantics.
    """
    return str(Path(__file__).resolve().parents[3])


def _config_dir() -> str:
    """Return the user-facing ATBCmder config directory as a string."""
    # Import lazily to avoid circular imports at module load time.
    from atbcmder.core import config as _cfg_mod  # noqa: PLC0415

    return str(_cfg_mod.config_directory())


def _build_builtins() -> dict[str, str]:
    """Build the table of built-in ``%VAR%`` replacements."""
    home = real_home()
    tmp = tempfile.gettempdir()
    cfg = _config_dir()
    commander = _commander_path()
    return {
        # App path (matches original Double Commander)
        "COMMANDER_PATH": commander,
        "PROGRAM_PATH": commander,
        # Config directory
        "ATBCMDER_CONFIG_PATH": cfg,
        "ATMCMDER_CONFIG_PATH": cfg,  # keep legacy typo for compat
        # User / home
        "HOME": home,
        "USERPROFILE": home,       # Windows convention
        "HOMEPATH": home,          # Windows convention
        # Temp
        "TEMP": tmp,
        "TMP": tmp,
        "TMPDIR": tmp,
        # Runtime identity
        "CURRENTUSER": getpass.getuser(),
        "USERNAME": getpass.getuser(),  # Windows convention
    }


def expand_path(path: str) -> str:
    """Expand all supported path variables in *path* and return the result.

    The expansion order is:
    1. ``%VAR%`` built-in ATBCmder variables (highest priority)
    2. ``%VAR%`` from ``os.environ`` (fallback for unknown tokens)
    3. ``~`` / ``~/…`` via :func:`expand_user`
    4. ``$VAR`` / ``${VAR}`` via :func:`os.path.expandvars`

    Unrecognised ``%VAR%`` tokens are left unchanged.

    Args:
        path: Raw path string, possibly containing variable tokens.

    Returns:
        Fully expanded path string (not normalised — call
        :func:`os.path.normpath` afterwards if needed).
    """
    if not path:
        return path

    # 1 & 2 — %VAR% expansion (built-ins override env for name conflicts)
    builtins = _build_builtins()

    def _replace_percent(match: re.Match[str]) -> str:
        name = match.group(1)
        upper = name.upper()
        # Built-in takes priority; fall back to os.environ; keep original if unknown
        if upper in builtins:
            return builtins[upper]
        env_val = os.environ.get(name) or os.environ.get(upper)
        return env_val if env_val is not None else match.group(0)

    path = _PERCENT_VAR_RE.sub(_replace_percent, path)

    # 3 — ~ expansion
    path = expand_user(path)

    # 4 — $VAR / ${VAR} expansion
    # In macOS App Sandbox, $HOME in os.environ points to the container Data directory.
    # Replace $HOME / ${HOME} with real_home() if it was remapped.
    home = real_home()
    if home != os.environ.get("HOME"):
        path = re.sub(r"\$(?:HOME\b|\{HOME\})", home, path)

    path = os.path.expandvars(path)

    return path


def normalize_entered_path(raw: str, base_dir: str = "") -> str:
    """Clean a user-entered or pasted path for panel navigation.

    Strips outer whitespace and at most one matching outer pair of quotes
    (``"..."`` or ``'...'``), preserves ``vfs://`` / ``search://`` URIs,
    expands variables and ``~`` via :func:`expand_path`, and resolves relative
    local paths against *base_dir* before normalizing separators.
    """
    if not raw:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""

    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
        if not cleaned:
            return ""

    if cleaned.startswith(("vfs://", "search://")):
        return cleaned

    expanded = expand_path(cleaned)
    if expanded.startswith(('"', "'")):
        return expanded

    has_drive_prefix = len(expanded) >= 2 and expanded[1] == ":" and expanded[0].isalpha()
    is_local_abs = expanded.startswith(("/", "\\")) or has_drive_prefix or os.path.isabs(expanded)
    if base_dir and not base_dir.startswith(("vfs://", "search://")) and not is_local_abs:
        expanded = os.path.join(base_dir, expanded)

    return os.path.normpath(expanded)
