"""DirWatcher reports the folder changes QFileSystemWatcher reports, through FSEvents streams."""
from __future__ import annotations

import os
import shutil
import time
import unicodedata
from pathlib import Path
from typing import Callable

import pytest
from PySide6.QtCore import QFileSystemWatcher

from atbcmder.core import dir_watcher
from atbcmder.core.dir_watcher import DirWatcher
from atbcmder.core.fs_model import FileSystemModel
from tests._platform import macos_only

# Lets a new watch go live before the test changes the folder.
SETTLE_MS = 200
# How long a watcher gets to report a change before the test calls it unreported.
VERDICT_MS = 1000


def _set_mtime(path: Path, mtime: float) -> None:
    os.utime(path, (mtime, mtime))


CHANGES: dict[str, Callable[[Path], object]] = {
    "create file": lambda d: (d / "b.txt").write_text("b"),
    "append to file": lambda d: (d / "a.txt").open("a").write("more"),
    "rewrite file, same size": lambda d: (d / "a.txt").write_text("y"),
    "chmod file": lambda d: os.chmod(d / "a.txt", 0o600),
    "set file mtime": lambda d: _set_mtime(d / "a.txt", time.time() + 100),
    "rename file": lambda d: (d / "a.txt").rename(d / "b.txt"),
    "delete file": lambda d: (d / "a.txt").unlink(),
    "make subdirectory": lambda d: (d / "new_sub").mkdir(),
    "create file inside subdirectory": lambda d: (d / "sub" / "n.txt").write_text("n"),
    "no change": lambda d: None,
    "delete watched folder": shutil.rmtree,
}
MOVES: dict[str, Callable[[Path], object]] = {
    "rename folder": lambda d: d.rename(d.with_name("moved")),
    "rename parent": lambda d: d.parent.rename(d.parent.with_name("moved")),
}
SPELLINGS = ("symlink", "other case", "decomposed name")


@pytest.fixture(scope="module")
def settled(tmp_path_factory) -> dict[str, tuple[Path, Path]]:
    """Folders made before any watch starts, by case: (folder to change, path to watch)."""
    made: dict[str, tuple[Path, Path]] = {}
    for case in [*CHANGES, *MOVES]:
        folder = tmp_path_factory.mktemp("change") / "watched"
        (folder / "sub").mkdir(parents=True)
        (folder / "a.txt").write_text("x")
        made[case] = (folder, folder)
    root = tmp_path_factory.mktemp("spelling")
    made["symlink"] = (root / "target", root / "alias")
    made["other case"] = (root / "Watched", root / "WATCHED")
    made["decomposed name"] = (root / unicodedata.normalize("NFD", "café"), root / unicodedata.normalize("NFC", "café"))
    for spelling in SPELLINGS:
        made[spelling][0].mkdir()
    (root / "alias").symlink_to(root / "target")
    # FSEvents delivers writes made just before a stream starts, and QFileSystemWatcher
    # answers such a late event by comparing the whole folder with its snapshot. Waiting
    # once here keeps the setup out of every watch, so each test sees only its own change.
    time.sleep(1)
    return made


def _watch(watcher: QFileSystemWatcher | DirWatcher, path: Path) -> list[str]:
    seen: list[str] = []
    watcher.directoryChanged.connect(seen.append)
    assert watcher.addPath(str(path))
    return seen


@pytest.mark.parametrize("case", CHANGES)
def test_reports_what_qfilesystemwatcher_reports(qtbot, settled, case):
    folder, _ = settled[case]
    qt_watcher, watcher = QFileSystemWatcher(), DirWatcher()
    qt_seen, seen = _watch(qt_watcher, folder), _watch(watcher, folder)
    qtbot.wait(SETTLE_MS)

    CHANGES[case](folder)

    try:
        qtbot.waitUntil(lambda: bool(qt_seen) and bool(seen), timeout=VERDICT_MS)
    except qtbot.TimeoutError:
        pass
    assert bool(seen) == bool(qt_seen), f"QFileSystemWatcher saw {qt_seen}, DirWatcher saw {seen}"
    assert set(seen) <= {str(folder)}


# QFileSystemWatcher reports only the deletion of a watched folder, so a panel whose
# folder was moved away keeps listing a path that no longer exists. DirWatcher reports
# the move too, and the panel handles it as it handles a deleted folder.
@macos_only("Qt's inotify watcher does not report a watched folder being moved")
@pytest.mark.parametrize("case", MOVES)
def test_reports_the_folder_moving_away(qtbot, settled, case):
    folder, _ = settled[case]
    watcher = DirWatcher()
    seen = _watch(watcher, folder)
    qtbot.wait(SETTLE_MS)

    MOVES[case](folder)

    qtbot.waitUntil(lambda: str(folder) in seen, timeout=VERDICT_MS)


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_reports_the_folder_as_the_caller_spelled_it(qtbot, settled, spelling):
    folder, alias = settled[spelling]
    if not alias.is_dir():
        pytest.skip(f"this volume does not resolve the {spelling} spelling")
    watcher = DirWatcher()
    seen = _watch(watcher, alias)
    qtbot.wait(SETTLE_MS)
    assert seen == []

    (folder / "b.txt").write_text("b")

    qtbot.waitUntil(lambda: str(alias) in seen, timeout=VERDICT_MS)


@pytest.mark.parametrize("removed", [False, True], ids=["still watched", "removed"])
def test_a_change_reported_after_removal_is_dropped(qtbot, tmp_path, removed):
    watcher = DirWatcher()
    seen = _watch(watcher, tmp_path)
    qtbot.wait(SETTLE_MS)
    seen.clear()

    (tmp_path / "b.txt").write_text("b")
    # The GUI thread is busy while the change is reported, so the report waits in its queue.
    time.sleep(0.3)
    if removed:
        watcher.removePaths([str(tmp_path)])
    qtbot.wait(SETTLE_MS)

    assert (str(tmp_path) in seen) is not removed


def test_tracks_its_paths_like_qfilesystemwatcher(qtbot, tmp_path):
    watcher = DirWatcher()
    path = str(tmp_path)

    assert watcher.addPath(path)
    assert not watcher.addPath(path)
    assert watcher.directories() == [path]
    assert watcher.removePaths([path, str(tmp_path / "never")]) == [str(tmp_path / "never")]
    assert watcher.directories() == []


def test_falls_back_to_qfilesystemwatcher_without_fsevents(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(dir_watcher, "FSEvents", None)
    watcher = DirWatcher()
    seen = _watch(watcher, tmp_path)
    assert watcher.directories() == [str(tmp_path)]

    (tmp_path / "b.txt").write_text("b")

    qtbot.waitUntil(lambda: str(tmp_path) in seen, timeout=VERDICT_MS)
    assert watcher.removePaths([str(tmp_path)]) == []
    assert watcher.directories() == []


def test_model_lists_a_file_created_in_the_open_folder(qtbot, tmp_path):
    folder = tmp_path / "open"
    folder.mkdir()
    (folder / "a.txt").write_text("a")
    model = FileSystemModel()
    model.navigate_to(str(folder))
    names = lambda: {e.name for e in model.entries if e.name != ".."}
    qtbot.waitUntil(lambda: not model.is_loading and names() == {"a.txt"}, timeout=5000)

    (folder / "b.txt").write_text("b")

    qtbot.waitUntil(lambda: "b.txt" in names(), timeout=5000)
    model.shutdown()


@pytest.mark.parametrize(
    ("event_path", "flags", "expected"),
    [
        (b"/vol/a", 0x1, True),         # rescan requested above the folder: events may be lost
        (b"/", 0x4, True),              # kernel dropped events for the whole volume
        (b"/vol/a/b", 0x2, True),       # client queue overflowed at the folder itself
        (b"/vol/a", 0x0, False),        # ordinary change to the parent: not this listing
        (b"/vol/a/b/c/d", 0x1, False),  # rescan below a child: not a direct child change
        (b"/vol/a/bc", 0x1, False),     # sibling sharing a name prefix is not an ancestor
    ],
)
def test_rescan_requests_count_as_a_change(event_path: bytes, flags: int, expected: bool) -> None:
    """When FSEvents drops events it asks for a rescan; the listing must reload like Qt's would."""
    from atbcmder.core.dir_watcher import _changed_children

    assert _changed_children("/vol/a/b", [event_path], [flags]) == (expected, None)


@pytest.mark.parametrize(
    ("paths", "flags", "expected"),
    [
        ([b"/vol/a/b/x.txt"], [0x100], (True, frozenset({"x.txt"}))),
        ([b"/vol/a/b/x", b"/vol/a/b/y/"], [0x800, 0x800], (True, frozenset({"x", "y"}))),
        ([b"/vol/a/b/x", b"/vol/a/b/c/deep"], [0x100, 0x100], (True, frozenset({"x"}))),
        ([b"/vol/a/b/c/deep"], [0x100], (False, None)),  # below a child: not this listing
        ([b"/vol/a/b/x", b"/vol/a/b"], [0x100, 0x20], (True, None)),  # the folder itself moved
        ([b"/vol/a/b/x", b"/vol/a"], [0x100, 0x1], (True, None)),  # events lost above it
        ([b"/vol/a/b/x", b"/vol/a/b/c"], [0x100, 0x1], (True, frozenset({"x", "c"}))),  # rescan of a child
    ],
)
def test_names_the_changed_children(paths, flags, expected) -> None:
    """A batch names the direct children it changed, or none when only a re-read is safe."""
    from atbcmder.core.dir_watcher import _changed_children

    assert _changed_children("/vol/a/b", paths, flags) == expected


def test_names_keep_the_spelling_fsevents_reports() -> None:
    """The root is matched in NFC, but a child keeps the bytes FSEvents sent."""
    from atbcmder.core.dir_watcher import _changed_children

    decomposed = unicodedata.normalize("NFD", "café.txt")
    root = unicodedata.normalize("NFC", "/vol/café")
    raw = os.fsencode(unicodedata.normalize("NFD", "/vol/café") + "/" + decomposed)

    assert _changed_children(root, [raw], [0x100]) == (True, frozenset({decomposed}))


@macos_only("FSEvents names the changed children")
def test_reports_the_changed_names(qtbot, tmp_path):
    watcher = DirWatcher()
    seen: list[tuple[str, frozenset[str] | None]] = []
    watcher.childrenChanged.connect(lambda path, names: seen.append((path, names)))
    assert watcher.addPath(str(tmp_path))
    qtbot.wait(SETTLE_MS)

    (tmp_path / "b.txt").write_text("b")

    qtbot.waitUntil(lambda: any(names and "b.txt" in names for _, names in seen), timeout=VERDICT_MS)
    assert {path for path, _ in seen} == {str(tmp_path)}


def test_fallback_reports_no_names(qtbot, tmp_path, monkeypatch):
    """QFileSystemWatcher does not say what changed, so the listing is re-read."""
    monkeypatch.setattr(dir_watcher, "FSEvents", None)
    watcher = DirWatcher()
    seen: list[tuple[str, frozenset[str] | None]] = []
    watcher.childrenChanged.connect(lambda path, names: seen.append((path, names)))
    assert watcher.addPath(str(tmp_path))

    (tmp_path / "b.txt").write_text("b")

    qtbot.waitUntil(lambda: bool(seen), timeout=VERDICT_MS)
    assert seen[0] == (str(tmp_path), None)


def test_refused_watch_logs_once_without_keeping_the_path(tmp_path: Path, monkeypatch, caplog) -> None:
    """Linux inotify exhaustion: addPath fails, the watcher logs once and stays usable."""
    monkeypatch.setattr(dir_watcher, "FSEvents", None)
    monkeypatch.setattr(dir_watcher, "_watch_limit_warned", False)
    monkeypatch.setattr(QFileSystemWatcher, "addPath", lambda self, path: False)
    watcher = DirWatcher()
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    assert watcher.addPath(str(first)) is False
    assert watcher.addPath(str(second)) is False
    assert watcher.directories() == []
    assert len([r for r in caplog.records if "Could not watch" in r.getMessage()]) == 1


@macos_only("FSEvents stream teardown is macOS-specific")
def test_blocking_fsevents_invalidate_does_not_stall_remove_or_stop(tmp_path: Path, monkeypatch) -> None:
    """removePaths and stop_shared_loop must not block while FSEventStreamInvalidate is stuck."""
    import threading

    real_fsevents = dir_watcher.FSEvents
    invalidate_started = threading.Event()
    release_invalidate = threading.Event()
    released = threading.Event()

    class _SlowInvalidateFSEvents:
        def __getattr__(self, name: str):
            return getattr(real_fsevents, name)

        def FSEventStreamInvalidate(self, ref) -> None:
            invalidate_started.set()
            release_invalidate.wait(timeout=5.0)
            real_fsevents.FSEventStreamInvalidate(ref)

        def FSEventStreamRelease(self, ref) -> None:
            real_fsevents.FSEventStreamRelease(ref)
            released.set()

    dir_watcher.stop_shared_loop()
    monkeypatch.setattr(dir_watcher, "FSEvents", _SlowInvalidateFSEvents())
    watcher = DirWatcher()
    try:
        assert watcher.addPath(str(tmp_path))

        t0 = time.perf_counter()
        assert watcher.removePaths([str(tmp_path)]) == []
        assert time.perf_counter() - t0 < 0.2
        assert invalidate_started.wait(timeout=2.0)

        t1 = time.perf_counter()
        dir_watcher.stop_shared_loop()
        assert time.perf_counter() - t1 < 0.5
    finally:
        release_invalidate.set()
        assert released.wait(timeout=5.0)
        monkeypatch.setattr(dir_watcher, "FSEvents", real_fsevents)
        dir_watcher.stop_shared_loop()


def test_shutdown_model_does_not_restart_watcher(qtbot, tmp_path: Path) -> None:
    """Once shut down, app-state changes and watcher updates must not re-add watched paths."""
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    model.shutdown()
    assert model._watcher.directories() == []

    model.set_app_active(False)
    model.set_app_active(True)
    model._update_watcher_path()
    assert model._watcher.directories() == []

