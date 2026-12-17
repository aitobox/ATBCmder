"""A watcher refresh updates only the entries that changed, and re-reads the folder when it must.

FSEvents names the children that changed. The model stats just those and
merges them through the same rules as a full re-read (selection, cursor, new
and updated file positions, calculated folder sizes, filters). It re-reads the
whole folder when the change set is unknown or too big, when FSEvents dropped
events, when the folder itself changed, under the QFileSystemWatcher fallback,
and when changes may have gone unreported.
"""
from __future__ import annotations

import os
import subprocess
import unicodedata
from pathlib import Path

import pytest

from atbcmder.core import dir_watcher, fs_model
from atbcmder.core.config import Config
from atbcmder.core.fs_model import FileEntry, FileSystemModel
from tests._platform import macos_only

# Long enough for late events from the setup to arrive and their refresh to run.
SETTLE_MS = 800
TIMEOUT_MS = 5000


def _listing(model: FileSystemModel) -> dict[str, tuple]:
    return {e.name: (e.is_dir, e.size, e.mtime, e.mode) for e in model._all_entries if e.name != ".."}


def _disk(folder: Path) -> dict[str, tuple]:
    entries = (FileEntry(entry=e) for e in os.scandir(folder) if not e.name.startswith("."))
    return {e.name: (e.is_dir, e.size, e.mtime, e.mode) for e in entries}


def _names(model: FileSystemModel) -> list[str]:
    return [e.name for e in model.entries]


def _reread_order(qtbot, folder: Path) -> list[str]:
    """The visible order a fresh full read of *folder* produces."""
    other = FileSystemModel()
    other.navigate_to(str(folder))
    qtbot.waitUntil(lambda: not other.is_loading and other.current_path == str(folder), timeout=TIMEOUT_MS)
    order = _names(other)
    other.shutdown()
    return order


class Watched:
    """A model listing a folder under a live watch, counting full re-reads."""

    def __init__(self, qtbot, folder: Path, monkeypatch) -> None:
        self.qtbot = qtbot
        self.folder = folder
        self.model = FileSystemModel()
        self.model.navigate_to(str(folder))
        qtbot.waitUntil(lambda: not self.model.is_loading and self.model.current_path == str(folder),
                        timeout=TIMEOUT_MS)
        qtbot.wait(SETTLE_MS)
        qtbot.waitUntil(
            lambda: not self.model.is_loading and not self.model._refresh_timer.isActive(),
            timeout=TIMEOUT_MS,
        )
        # Clear any stray setup-time watcher reports (e.g. a coalesced FSEvents None during initial load).
        self.model._changed_children = set()
        self.reads = 0
        load = self.model._load_directory

        def counting_load() -> None:
            self.reads += 1
            load()

        monkeypatch.setattr(self.model, "_load_directory", counting_load)

    def report(self, *names: str | None) -> None:
        """Deliver a watcher report directly and run the debounced refresh now."""
        reported = None if names == (None,) else frozenset(n for n in names if n is not None)
        self.model._on_dir_changed(str(self.folder), reported)
        assert self.model._refresh_timer.isActive()
        self.model._refresh_timer.stop()
        self.model._on_refresh_timer()
        self.qtbot.waitUntil(lambda: not self.model.is_loading, timeout=TIMEOUT_MS)

    def matches_disk(self) -> bool:
        return not self.model.is_loading and _listing(self.model) == _disk(self.folder)


@pytest.fixture
def folder(tmp_path) -> Path:
    # tmp_path also holds the test's config files: keep their writes out of the listing.
    folder = tmp_path / "listing"
    (folder / "sub").mkdir(parents=True)
    for name, size in (("a.txt", 1), ("b.txt", 2), ("c.txt", 3)):
        (folder / name).write_text("x" * size)
    return folder


@pytest.fixture
def watched(qtbot, folder, monkeypatch):
    w = Watched(qtbot, folder, monkeypatch)
    yield w
    w.model.shutdown()


@pytest.fixture
def quiet(qtbot, watched):
    """A watched model whose real watcher reports are muted, so a test delivers its own."""
    watched.model._watcher.blockSignals(True)
    watched.model._refresh_timer.stop()
    qtbot.waitUntil(lambda: not watched.model.is_loading, timeout=TIMEOUT_MS)
    watched.model._changed_children = set()
    watched.reads = 0
    return watched


# ---------------------------------------------------------------------------
# Changes made by another program, reported by the real watcher
# ---------------------------------------------------------------------------

OTHER_PROGRAM = {
    "create": ["touch", "new.txt"],
    "modify": ["sh", "-c", "printf more >> a.txt"],
    "delete": ["rm", "b.txt"],
    "rename": ["mv", "c.txt", "d.txt"],
    "make folder": ["mkdir", "newdir"],
}


@macos_only("FSEvents names the changed children, so no full re-read is needed")
@pytest.mark.parametrize("change", OTHER_PROGRAM)
def test_change_by_another_program_updates_only_that_entry(qtbot, watched, change):
    before = _listing(watched.model)

    subprocess.run(OTHER_PROGRAM[change], cwd=watched.folder, check=True)

    qtbot.waitUntil(lambda: _listing(watched.model) != before and watched.matches_disk(), timeout=TIMEOUT_MS)
    assert watched.reads == 0
    assert _names(watched.model) == _reread_order(qtbot, watched.folder)


@macos_only("FSEvents names the changed children, so no full re-read is needed")
def test_burst_of_changes_by_another_program(qtbot, watched):
    script = "touch n1 n2 n3 && rm a.txt && mv b.txt b2.txt && printf zz >> c.txt"

    subprocess.run(["sh", "-c", script], cwd=watched.folder, check=True)

    qtbot.waitUntil(lambda: "b2.txt" in _listing(watched.model) and watched.matches_disk(), timeout=TIMEOUT_MS)
    assert watched.reads == 0
    assert _names(watched.model) == _reread_order(qtbot, watched.folder)


# ---------------------------------------------------------------------------
# The merge follows the rules of a full re-read
# ---------------------------------------------------------------------------

def test_keeps_selection_and_cursor(quiet):
    model = quiet.model
    model.select_indices([model.index_of_name("b.txt")])
    model.set_active_row(model.index_of_name("c.txt"))

    (quiet.folder / "aa.txt").write_text("new")
    (quiet.folder / "b.txt").write_text("changed")
    quiet.report("aa.txt", "b.txt")

    assert quiet.reads == 0
    assert quiet.matches_disk()
    assert [e.name for e in model.selected_entries()] == ["b.txt"]
    assert model.active_entry_name() == "c.txt"


def test_deleting_the_cursor_entry_keeps_the_row(quiet):
    model = quiet.model
    row = model.index_of_name("b.txt")
    model.set_active_row(row)

    (quiet.folder / "b.txt").unlink()
    quiet.report("b.txt")

    assert quiet.reads == 0
    assert "b.txt" not in _names(model)
    assert model.active_row == row


def test_keeps_a_calculated_folder_size(quiet):
    model = quiet.model
    model._entries[model.index_of_name("sub")].size = 12345

    (quiet.folder / "sub" / "inner.txt").write_text("x")
    os.utime(quiet.folder / "sub", (2_000_000, 2_000_000))
    quiet.report("sub")

    sub = model.entry_at(model.index_of_name("sub"))
    assert quiet.reads == 0
    assert sub.mtime == 2_000_000
    assert sub.size == 12345


@pytest.mark.parametrize(("setting", "value"), [("new_files_position", "top"), ("new_files_position", "bottom")])
def test_new_files_position(quiet, setting, value):
    Config().set("view", setting, value)

    (quiet.folder / "0_first.txt").write_text("x")
    quiet.report("0_first.txt")

    names = [n for n in _names(quiet.model) if n != ".."]
    assert quiet.reads == 0
    assert names[0 if value == "top" else -1] == "0_first.txt"


def test_updated_files_position_top(quiet):
    Config().set("view", "updated_files_position", "top")

    os.utime(quiet.folder / "c.txt", (2_000_000, 2_000_000))
    quiet.report("c.txt")

    assert quiet.reads == 0
    assert _names(quiet.model)[:2] == ["..", "c.txt"]


def test_quick_filter_applies_to_new_entries(quiet):
    model = quiet.model
    model.set_filter("b")

    (quiet.folder / "bb.txt").write_text("x")
    (quiet.folder / "zz.txt").write_text("x")
    quiet.report("bb.txt", "zz.txt")

    assert quiet.reads == 0
    assert quiet.matches_disk()
    assert [n for n in _names(model) if n != ".."] == ["b.txt", "bb.txt"]


def test_hidden_files_stay_hidden(quiet):
    (quiet.folder / ".secret").write_text("x")
    quiet.report(".secret")

    assert quiet.reads == 0
    assert ".secret" not in _listing(quiet.model)


def test_flat_view_ignores_reports(qtbot, watched):
    model = watched.model
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model.is_loading, timeout=TIMEOUT_MS)
    reads = watched.reads
    names = _names(model)

    (watched.folder / "late.txt").write_text("x")
    model._on_dir_changed(str(watched.folder), frozenset({"late.txt"}))

    assert not model._refresh_timer.isActive()
    qtbot.wait(SETTLE_MS)
    assert watched.reads == reads
    assert _names(model) == names


def test_reports_ignored_while_editing_are_applied_with_the_next_one(quiet):
    model = quiet.model
    model._is_editing = True
    (quiet.folder / "during.txt").write_text("x")
    model._on_dir_changed(str(quiet.folder), frozenset({"during.txt"}))
    assert not model._refresh_timer.isActive()
    model._is_editing = False

    (quiet.folder / "after.txt").write_text("x")
    quiet.report("after.txt")

    assert quiet.reads == 0
    assert quiet.matches_disk()


# ---------------------------------------------------------------------------
# Fallbacks to a full re-read
# ---------------------------------------------------------------------------

def test_too_many_changes_reread_the_folder(qtbot, quiet):
    names = [f"bulk{i:04d}" for i in range(fs_model._CHANGED_CHILDREN_LIMIT + 1)]
    for name in names:
        (quiet.folder / name).write_text("x")

    quiet.report(*names)

    assert quiet.reads == 1
    qtbot.waitUntil(quiet.matches_disk, timeout=TIMEOUT_MS)


def test_rescan_request_or_folder_change_rereads_the_folder(qtbot, quiet):
    """The watcher reports no names when FSEvents dropped events or the folder itself changed."""
    (quiet.folder / "new.txt").write_text("x")

    quiet.report(None)

    assert quiet.reads == 1
    qtbot.waitUntil(quiet.matches_disk, timeout=TIMEOUT_MS)


def test_case_only_rename_rereads_on_a_case_insensitive_volume(qtbot, quiet):
    (quiet.folder / "c.txt").rename(quiet.folder / "C.txt")
    case_insensitive = (quiet.folder / "c.txt").exists()

    quiet.report("c.txt", "C.txt")

    qtbot.waitUntil(quiet.matches_disk, timeout=TIMEOUT_MS)
    assert "C.txt" in _listing(quiet.model)
    assert quiet.reads == (1 if case_insensitive else 0)


def test_a_name_unicode_normalization_changes_rereads_the_folder(qtbot, quiet):
    name = unicodedata.normalize("NFD", "café.txt")
    (quiet.folder / name).write_text("x")

    quiet.report(name)

    assert quiet.reads == 1
    qtbot.waitUntil(quiet.matches_disk, timeout=TIMEOUT_MS)


def test_changes_while_unwatched_are_caught_up_by_a_reread(qtbot, quiet):
    """A file operation stops the watch; what changed meanwhile was never reported."""
    model = quiet.model
    model.set_file_op_in_progress(True)
    (quiet.folder / "unreported.txt").write_text("x")
    model.set_file_op_in_progress(False)
    model._watcher.blockSignals(True)

    (quiet.folder / "reported.txt").write_text("x")
    quiet.report("reported.txt")

    assert quiet.reads == 1
    qtbot.waitUntil(lambda: "unreported.txt" in _listing(model) and quiet.matches_disk(), timeout=TIMEOUT_MS)
    # The re-read happened under the live watch: the next change is incremental again.
    (quiet.folder / "next.txt").write_text("x")
    quiet.report("next.txt")
    assert quiet.reads == 1
    assert quiet.matches_disk()


def test_qfilesystemwatcher_fallback_rereads_the_folder(qtbot, folder, monkeypatch):
    monkeypatch.setattr(dir_watcher, "FSEvents", None)
    w = Watched(qtbot, folder, monkeypatch)
    try:
        subprocess.run(["touch", "new.txt"], cwd=folder, check=True)

        qtbot.waitUntil(lambda: "new.txt" in _listing(w.model) and w.matches_disk(), timeout=TIMEOUT_MS)
        assert w.reads >= 1
    finally:
        w.model.shutdown()
