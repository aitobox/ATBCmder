"""
Stand-alone helper that performs one file operation with elevated privileges.

It is launched by :mod:`atbcmder.core.elevation` through sudo / pkexec /
osascript / UAC.  It must depend on the standard library only, because in a
source checkout it is run by path with ``python -I`` (no PYTHONPATH, no user
site, no script directory on ``sys.path``), and in a frozen build it is
reached via the application executable's ``--atb-elevated-helper`` flag.

Usage::

    elevated_helper.py copy   [--overwrite] SRC DST
    elevated_helper.py move   [--overwrite] SRC DST
    elevated_helper.py delete PATH
    elevated_helper.py mkdir  PATH [MODE]

Exit codes: 0 success, 1 operation error, 2 usage error,
3 destination already exists (retry with ``--overwrite``).
"""
from __future__ import annotations

import errno
import os
import shutil
import sys

FROZEN_FLAG = "--atb-elevated-helper"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_CONFLICT = 3


class _Conflict(Exception):
    pass


def _remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def _resolve_target(src: str, dst: str) -> str:
    """Mirror ``cp``/``mv`` semantics: copying into an existing dir lands inside it."""
    if os.path.isdir(dst) and not os.path.islink(dst):
        return os.path.join(dst, os.path.basename(src.rstrip(os.sep)))
    return dst


def _is_real_dir(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _prepare_target(src: str, target: str, overwrite: bool) -> bool:
    """Handle an existing *target*.

    Raises :class:`_Conflict` unless *overwrite*.  When overwriting, a directory
    onto a directory is merged (returns True) and a file onto a regular file is
    replaced in place; only a type mismatch or a symlink target is removed first,
    so a failed transfer never destroys a same-type destination up front.
    """
    if not os.path.lexists(target):
        return False
    if not overwrite:
        raise _Conflict(target)
    if _is_real_dir(src) and _is_real_dir(target):
        return True
    if not _is_real_dir(src) and not _is_real_dir(target) and not os.path.islink(target):
        return False
    _remove(target)
    return False


def _copy(src: str, dst: str, overwrite: bool) -> None:
    target = _resolve_target(src, dst)
    merge = _prepare_target(src, target, overwrite)
    if _is_real_dir(src):
        shutil.copytree(src, target, symlinks=True, dirs_exist_ok=merge)
    else:
        shutil.copy2(src, target, follow_symlinks=False)


def _move(src: str, dst: str, overwrite: bool) -> None:
    target = _resolve_target(src, dst)
    if os.path.abspath(target) == os.path.abspath(src):
        return
    merge = _prepare_target(src, target, overwrite)
    if merge:
        shutil.copytree(src, target, symlinks=True, dirs_exist_ok=True)
        shutil.rmtree(src)
    elif os.path.lexists(target):
        try:
            os.replace(src, target)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            shutil.copy2(src, target, follow_symlinks=False)
            os.remove(src)
    else:
        shutil.move(src, target)


def main(argv: list[str]) -> int:
    """Run one operation described by *argv*; return the process exit code."""
    if not argv:
        print("usage: elevated_helper OP ARGS...", file=sys.stderr)
        return EXIT_USAGE
    op, args = argv[0], list(argv[1:])
    overwrite = "--overwrite" in args
    args = [a for a in args if a != "--overwrite"]
    try:
        if op in ("copy", "move") and len(args) == 2:
            (_copy if op == "copy" else _move)(args[0], args[1], overwrite)
        elif op == "delete" and len(args) == 1:
            _remove(args[0])
        elif op == "mkdir" and len(args) in (1, 2):
            mode = int(args[1]) if len(args) == 2 else 0o755
            os.makedirs(args[0], mode=mode, exist_ok=True)
        else:
            print(f"usage error: {op} {' '.join(args)}", file=sys.stderr)
            return EXIT_USAGE
    except _Conflict as exc:
        print(f"Destination already exists: {exc}", file=sys.stderr)
        return EXIT_CONFLICT
    except ValueError as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
