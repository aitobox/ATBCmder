"""Regression tests for issue #114: failed navigation must not leave a stale
listing under the new path, and history must only move on a successful load."""
from __future__ import annotations

import os
import sys
import zipfile

import pytest

from atbcmder.core import fs_loaders
from atbcmder.core import fs_model as fsm
from atbcmder.core.fs_model import FileSystemModel, split_archive_vfs_path
from atbcmder.core.navigation_history import NavigationHistory


def _names(model: FileSystemModel) -> set[str]:
    return {e.name for e in model.entries if e.name != ".."}


def _open(qtbot, model: FileSystemModel, path: str) -> None:
    model.navigate_to(str(path))
    qtbot.waitUntil(lambda: model.current_path == os.path.normpath(str(path)) and not model.is_loading,
                    timeout=5000)


@pytest.fixture
def tree(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    (a / "in_a.txt").write_text("a")
    b = tmp_path / "b"
    b.mkdir()
    (b / "in_b.txt").write_text("b")
    return a, b


def _wait_error(qtbot, model: FileSystemModel, trigger) -> list[str]:
    errors: list[str] = []
    model.load_error.connect(errors.append)
    trigger()
    qtbot.waitUntil(lambda: bool(errors) and not model.is_loading, timeout=5000)
    return errors


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs POSIX permissions and a non-root user")
def test_permission_denied_reverts_to_previous_path(qtbot, tree, tmp_path) -> None:
    a, _ = tree
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "secret.txt").write_text("x")
    os.chmod(locked, 0)
    try:
        model = FileSystemModel()
        _open(qtbot, model, a)
        paths: list[str] = []
        model.path_changed.connect(paths.append)
        _wait_error(qtbot, model, lambda: model.navigate_to(str(locked)))
        assert model.current_path == str(a)
        assert _names(model) == {"in_a.txt"}
        assert model._nav_history.current == str(a)
        assert not model._nav_history.can_go_back()
        assert paths and paths[-1] == str(a)
        assert model.last_failed_path == str(locked)
    finally:
        os.chmod(locked, 0o755)


def test_deleted_dir_between_check_and_load_reverts(qtbot, tree, tmp_path, monkeypatch) -> None:
    a, _ = tree
    ghost = str(tmp_path / "ghost")
    model = FileSystemModel()
    _open(qtbot, model, a)
    # Simulate the race: the is-dir check succeeds, the directory vanishes before scandir.
    real = fs_loaders.do_isdir
    monkeypatch.setattr(fs_loaders, "do_isdir", lambda p: True if p == ghost else real(p))
    _wait_error(qtbot, model, lambda: model.navigate_to(ghost))
    assert model.current_path == str(a)
    assert _names(model) == {"in_a.txt"}
    assert model._nav_history.current == str(a)


def test_successful_navigation_still_commits(qtbot, tree) -> None:
    a, b = tree
    model = FileSystemModel()
    _open(qtbot, model, a)
    _open(qtbot, model, b)
    assert _names(model) == {"in_b.txt"}
    assert model._nav_history.current == str(b)
    assert model._nav_history.can_go_back()
    assert model._nav_rollback is None


def test_history_back_to_deleted_dir_keeps_history_consistent(qtbot, tree, tmp_path) -> None:
    a, b = tree
    gone = tmp_path / "gone"
    gone.mkdir()
    model = FileSystemModel()
    _open(qtbot, model, a)
    _open(qtbot, model, gone)
    _open(qtbot, model, b)
    gone.rmdir()

    _wait_error(qtbot, model, model.history_back)
    assert model.current_path == str(b)
    assert _names(model) == {"in_b.txt"}
    assert model._nav_history.current == str(b)
    assert not model._nav_history.can_go_forward()
    # The dead entry is dropped so the next "back" reaches the live directory.
    assert model.history_back()
    qtbot.waitUntil(lambda: model.current_path == str(a) and not model.is_loading, timeout=5000)
    assert _names(model) == {"in_a.txt"}
    assert model._nav_history.current == str(a)


def test_failed_first_load_clears_listing(qtbot, tmp_path, monkeypatch) -> None:
    ghost = str(tmp_path / "ghost")
    real = fs_loaders.do_isdir
    monkeypatch.setattr(fs_loaders, "do_isdir", lambda p: True if p == ghost else real(p))
    model = FileSystemModel()
    _wait_error(qtbot, model, lambda: model.navigate_to(ghost))
    assert model.entries == []


def test_navigation_history_snapshot_restore_discard() -> None:
    h = NavigationHistory()
    for p in ("/x", "/y", "/z"):
        h.push(p)
    snap = h.snapshot()
    assert h.back() == "/y"
    h.restore(snap)
    assert h.current == "/z" and h.get_back_list() == ["/y", "/x"]
    h.discard("/y")
    assert h.get_back_list() == ["/x"]
    assert h.current == "/z"


@pytest.fixture
def archive(tmp_path):
    zpath = tmp_path / "arc.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("top.txt", "t")
        zf.writestr("sub/inner.txt", "i")
    return str(zpath)


@pytest.mark.parametrize("suffix", ["", "/"])
def test_split_archive_vfs_path_with_and_without_slash(archive, suffix) -> None:
    assert split_archive_vfs_path(f"vfs://{archive}{suffix}") == (archive, "")
    assert split_archive_vfs_path(f"vfs://{archive}/sub{suffix}") == (archive, "sub" + suffix)
    assert split_archive_vfs_path("vfs:///no/such/archive.zip") == ("", "")


@pytest.mark.parametrize("suffix", ["", "/"])
def test_archive_root_loads_and_navigates_up(qtbot, archive, suffix) -> None:
    model = FileSystemModel()
    uri = f"vfs://{archive}{suffix}"
    model.navigate_to(uri)
    qtbot.waitUntil(lambda: model.current_path == uri and not model.is_loading, timeout=5000)
    assert _names(model) == {"top.txt", "sub"}
    model.navigate_parent()
    parent = os.path.dirname(archive)
    qtbot.waitUntil(lambda: model.current_path == parent and not model.is_loading, timeout=5000)


@pytest.mark.parametrize("suffix", ["", "/"])
def test_archive_subdir_navigates_up_to_root(qtbot, archive, suffix) -> None:
    model = FileSystemModel()
    uri = f"vfs://{archive}/sub{suffix}"
    model.navigate_to(uri)
    qtbot.waitUntil(lambda: model.current_path == uri and not model.is_loading, timeout=5000)
    assert _names(model) == {"inner.txt"}
    model.navigate_parent()
    qtbot.waitUntil(lambda: model.current_path == f"vfs://{archive}/" and not model.is_loading,
                    timeout=5000)
    assert _names(model) == {"top.txt", "sub"}


def test_navigate_parent_on_unknown_archive_does_not_jump_to_cwd(qtbot, tmp_path) -> None:
    model = FileSystemModel()
    bogus = f"vfs://{tmp_path}/missing.zip/"
    model._path = bogus
    model.navigate_parent()
    assert model.current_path == bogus


def test_failed_flat_view_toggle_restores_listing(qtbot, tree, monkeypatch) -> None:
    a, _ = tree
    (a / "sub").mkdir()
    model = FileSystemModel()
    _open(qtbot, model, a)

    def _boom(self, path, entries):
        raise PermissionError(13, "Permission denied", path)

    monkeypatch.setattr(fsm.DirectoryLoader, "_scan_flat", _boom)
    _wait_error(qtbot, model, lambda: model.navigate_to(str(a), flat_view=True))
    qtbot.waitUntil(lambda: not model.is_loading and _names(model) == {"in_a.txt", "sub"},
                    timeout=5000)
    assert model.flat_view is False
    assert model.current_path == str(a)
