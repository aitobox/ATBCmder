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

``DST`` is the exact destination path (as passed by ``FileCopyUAC`` /
``RenameFileUAC`` in the original), never a directory to copy *into*.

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


def _is_real_dir(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _is_same_entry(src: str, target: str) -> bool:
    """True if *target* names the very entry *src* (symlinks not followed).

    Catches aliases ``abspath`` misses: case variants on case-insensitive
    volumes, symlinked parent directories and hard links.
    """
    try:
        return os.path.samestat(os.lstat(src), os.lstat(target))
    except OSError:
        return False


def _has_ancestor(path: str, directory: str) -> bool:
    """True if an existing proper ancestor of *path* is the directory *directory*."""
    try:
        dir_stat = os.stat(directory)
    except OSError:
        return False
    current = os.path.dirname(os.path.abspath(path))
    while True:
        try:
            if os.path.samestat(os.stat(current), dir_stat):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _check_overlap(src: str, target: str) -> None:
    """Refuse targets inside *src* or ancestors of *src*.

    Either would make the root-owned ``copytree``/``rmtree`` (or the removal of
    a mismatched target) destroy the source tree.
    """
    if _is_real_dir(src) and _has_ancestor(target, src):
        raise OSError(errno.EINVAL, "Cannot copy or move a directory into itself", target)
    if _is_real_dir(target) and _has_ancestor(src, target):
        raise OSError(errno.EINVAL, "Destination contains the source", target)


def _prepare_target(src: str, target: str, overwrite: bool) -> bool:
    """Handle an existing *target*.

    Raises :class:`_Conflict` unless *overwrite*.  When overwriting, a directory
    onto a directory is merged (returns True) and a regular file onto a regular
    file is replaced in place; a symlink source, a symlink target or a directory
    onto a non-directory removes the target first, so a failed transfer never
    destroys a same-type destination up front.  A non-directory onto a real
    directory is refused (``EISDIR``): the directory is never removed to make
    room for a file.  Callers must have ruled out ``src``/``target`` identity
    and overlap.
    """
    if not os.path.lexists(target):
        return False
    if not overwrite:
        raise _Conflict(target)
    if _is_real_dir(src) and _is_real_dir(target):
        return True
    if _is_real_dir(target):
        raise OSError(errno.EISDIR, "Cannot overwrite a directory with a non-directory", target)
    if (not os.path.islink(src) and not _is_real_dir(src)
            and not os.path.islink(target) and not _is_real_dir(target)):
        return False
    _remove(target)
    return False


def _copy(src: str, target: str, overwrite: bool) -> None:
    if not os.path.lexists(src):
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), src)
    if _is_same_entry(src, target):
        raise OSError(errno.EINVAL, "Source and destination are the same", target)
    _check_overlap(src, target)
    merge = _prepare_target(src, target, overwrite)
    if _is_real_dir(src):
        shutil.copytree(src, target, symlinks=True, dirs_exist_ok=merge)
    else:
        shutil.copy2(src, target, follow_symlinks=False)


def _move(src: str, target: str, overwrite: bool) -> None:
    if not os.path.lexists(src):
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), src)
    if _is_same_entry(src, target):
        # Same entry under another spelling: only a case-only rename can
        # change anything, and a plain rename never deletes data.
        if os.path.basename(os.path.abspath(src)) != os.path.basename(os.path.abspath(target)):
            os.rename(src, target)
        return
    _check_overlap(src, target)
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
