"""
The stash: a folder of references to files kept for later (DC ``cm_AddToStash`` and friends).

DC lists stashed files in a virtual panel; ATBCmder's stash is a real folder
(``cm_OpenStash``) that holds a symbolic link per stashed file, so any panel command works
on it. Removing from the stash or emptying it deletes only those links, never the files they
point to; other files someone put in the folder are left alone.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class StashResult:
    done: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _linked_targets(stash_dir: str) -> set[str]:
    targets: set[str] = set()
    try:
        names = os.listdir(stash_dir)
    except OSError:
        return targets
    for name in names:
        link = os.path.join(stash_dir, name)
        if os.path.islink(link):
            targets.add(os.path.normpath(os.path.join(stash_dir, os.readlink(link))))
    return targets


def _free_name(stash_dir: str, name: str) -> str:
    """``report.txt`` -> ``report (2).txt`` while the name is taken."""
    stem, ext = os.path.splitext(name)
    candidate, n = name, 2
    while os.path.lexists(os.path.join(stash_dir, candidate)):
        candidate, n = f"{stem} ({n}){ext}", n + 1
    return candidate


def add(stash_dir: str, paths: list[str]) -> StashResult:
    """Link each local path into *stash_dir*; already stashed, missing or virtual paths are skipped."""
    result = StashResult()
    os.makedirs(stash_dir, exist_ok=True)
    stash_norm = os.path.normpath(stash_dir)
    existing = _linked_targets(stash_dir)
    for path in paths:
        if not path or "://" in path or not os.path.lexists(path):
            result.skipped.append(path)
            continue
        target = os.path.normpath(os.path.abspath(path))
        if target in existing or os.path.dirname(target) == stash_norm:
            result.skipped.append(path)
            continue
        link = os.path.join(stash_dir, _free_name(stash_dir, os.path.basename(target)))
        try:
            os.symlink(target, link)
        except OSError as exc:
            result.errors.append(f"{os.path.basename(target)}: {exc.strerror or exc}")
            continue
        existing.add(target)
        result.done.append(path)
    return result


def remove(stash_dir: str, paths: list[str]) -> StashResult:
    """Delete the stash links among *paths*; anything that is not a link in the stash is kept."""
    result = StashResult()
    stash_norm = os.path.normpath(stash_dir)
    for path in paths:
        norm = os.path.normpath(path) if path else ""
        if not norm or os.path.dirname(norm) != stash_norm or not os.path.islink(norm):
            result.skipped.append(path)
            continue
        try:
            os.unlink(norm)
        except OSError as exc:
            result.errors.append(f"{os.path.basename(norm)}: {exc.strerror or exc}")
            continue
        result.done.append(path)
    return result


def clear(stash_dir: str) -> StashResult:
    """Delete every link in *stash_dir*."""
    try:
        names = sorted(os.listdir(stash_dir))
    except FileNotFoundError:
        return StashResult()
    except OSError as exc:
        return StashResult(errors=[str(exc)])
    return remove(stash_dir, [os.path.join(stash_dir, name) for name in names])
