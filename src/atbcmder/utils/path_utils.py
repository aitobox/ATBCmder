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
"""
from __future__ import annotations

import getpass
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

_PERCENT_VAR_RE = re.compile(r"%([^%]+)%")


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
    home = str(Path.home())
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
    3. ``~`` / ``~/…`` via :func:`os.path.expanduser`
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
    path = os.path.expanduser(path)

    # 4 — $VAR / ${VAR} expansion
    path = os.path.expandvars(path)

    return path
