"""Plan local clipboard copies without changing files before confirmation."""
from __future__ import annotations

import os
import sys
import unicodedata
from collections.abc import Callable


def _path_key(path: str) -> str:
    """Reserve equivalent names conservatively on macOS's usual volumes."""
    path = os.path.abspath(path)
    if sys.platform == "darwin":
        return unicodedata.normalize("NFD", path).casefold()
    return os.path.normcase(path)


def validate_copy_name(name: str, dest_dir: str, reserved: set[str]) -> str:
    """Return a safe, unused child path or raise ValueError for a bad choice."""
    if (not name.strip() or name in (".", "..")
            or any(char in name for char in ("/", "\\", "\0"))):
        raise ValueError("invalid_name")
    if os.name == "nt":
        from pathlib import PureWindowsPath
        if PureWindowsPath(name).is_reserved() or any(c in name for c in '<>:"|?*') or name.endswith((".", " ")):
            raise ValueError("invalid_name")
    target = os.path.join(dest_dir, name)
    if os.path.lexists(target) or _path_key(target) in {_path_key(p) for p in reserved}:
        raise ValueError("name_exists")
    return target


def plan_clipboard_copy(
    sources: list[str],
    dest_dir: str,
    resolve: Callable[[str, str, set[str]], tuple[str, bool] | None],
) -> dict[str, str] | None:
    """Resolve all root names before IO; None means cancel the entire batch."""
    sources = list(dict.fromkeys(sources))
    original_targets = {os.path.join(dest_dir, os.path.basename(s.rstrip(os.sep))) for s in sources}
    reserved = set(original_targets)
    assigned: set[str] = set()
    plan: dict[str, str] = {}
    automatic = False
    for source in sources:
        name = os.path.basename(source.rstrip(os.sep))
        target = os.path.join(dest_dir, name)
        if os.path.lexists(target) or _path_key(target) in assigned:
            stem, ext = (name, "") if os.path.isdir(source) and not os.path.islink(source) else os.path.splitext(name)
            index = 1
            while True:
                suggestion = f"{stem} ({index}){ext}"
                try:
                    candidate = validate_copy_name(suggestion, dest_dir, reserved)
                    break
                except ValueError as exc:
                    if str(exc) != "name_exists":
                        raise
                    index += 1
            if not automatic:
                answer = resolve(source, suggestion, set(reserved))
                if answer is None:
                    return None
                chosen, automatic = answer
                if not automatic:
                    candidate = validate_copy_name(chosen, dest_dir, reserved)
            target = candidate
        plan[source] = target
        assigned.add(_path_key(target))
        reserved.add(target)
    return plan
