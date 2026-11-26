"""Cmd/Ctrl+Left/Right opens the focused item in the opposite panel (issue #261)."""
import os
import zipfile
from types import SimpleNamespace

import pytest

from atbcmder.core.config import Config, _DEFAULTS
from atbcmder.core.fs_loaders import archive_vfs_uri
from atbcmder.core.fs_model import FileEntry, FileSystemModel
from atbcmder.ui.main_window_file_commands import transfer_target

KEY = "open_focused_in_opposite_panel"


def _entry(name: str, path: str, is_dir: bool) -> FileEntry:
    return FileEntry.virtual(name, is_dir=is_dir, path=path)


def _model(path: str, parent=None, search: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        current_path=path,
        is_search_results=search,
        is_semantic_results=False,
        parent_target=lambda: parent,
    )


@pytest.fixture
def zip_path(tmp_path):
    path = tmp_path / "pack.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("a.txt", "a")
    return str(path)


def test_config_default_is_off():
    assert _DEFAULTS["view"][KEY] is False


# --- transfer_target -----------------------------------------------------------

def test_directory_opens_one_level_deeper():
    model = _model("/data")
    assert transfer_target(model, _entry("sub", "/data/sub", True)) == ("/data/sub", "")


def test_parent_entry_opens_parent_directory():
    model = _model("/data/sub", parent=("/data", "sub"))
    assert transfer_target(model, _entry("..", "", True)) == ("/data", "")


def test_parent_entry_at_root_falls_back_to_current_path():
    model = _model("/", parent=None)
    assert transfer_target(model, _entry("..", "", True)) == ("/", "")


def test_local_archive_opens_vfs_listing(tmp_path, zip_path):
    model = _model(str(tmp_path))
    assert transfer_target(model, _entry("pack.zip", zip_path, False)) == (f"vfs://{zip_path}/", "")


def test_nested_vfs_archive_opens_chained_listing():
    inner = "vfs://sftp://host/home/pack.7z"
    model = _model("vfs://sftp://host/home/")
    assert transfer_target(model, _entry("pack.7z", inner, False)) == (
        "vfs://7zip://::sftp://host/home/pack.7z/", "")


def test_regular_file_falls_back_to_current_path_and_focuses_file(tmp_path):
    path = str(tmp_path / "notes.txt")
    model = _model(str(tmp_path))
    assert transfer_target(model, _entry("notes.txt", path, False)) == (str(tmp_path), "notes.txt")


def test_unsupported_archive_falls_back_to_current_path(tmp_path):
    path = str(tmp_path / "plain.gz")  # .gz without .tar is not a browsable archive
    model = _model(str(tmp_path))
    assert transfer_target(model, _entry("plain.gz", path, False)) == (str(tmp_path), "plain.gz")


def test_search_result_file_opens_its_parent_directory():
    model = _model("search://query", search=True)
    assert transfer_target(model, _entry("hit.txt", "/deep/dir/hit.txt", False)) == (
        "/deep/dir", "hit.txt")


def test_no_focused_entry_keeps_current_path():
    assert transfer_target(_model("/data"), None) == ("/data", "")


def test_archive_vfs_uri_rejects_non_archives(tmp_path):
    assert archive_vfs_uri(str(tmp_path / "a.txt")) is None


# --- FileSystemModel.parent_target ----------------------------------------------

@pytest.mark.parametrize("path, expected", [
    ("/data/sub", ("/data", "sub")),
    ("/", None),
    ("", None),
    ("vfs://zip://inner/dir::sftp://host/pack.zip/", ("vfs://zip://inner::sftp://host/pack.zip/", "dir")),
    ("vfs://zip://::sftp://host/pack.zip/", ("vfs://sftp://host/", "pack.zip")),
    ("search://query", None),
])
def test_parent_target(qapp, path, expected):
    model = FileSystemModel()
    model._path = path
    assert model.parent_target() == expected


def test_parent_target_archive_root(qapp, zip_path):
    model = FileSystemModel()
    model._path = f"vfs://{zip_path}/"
    assert model.parent_target() == (os.path.dirname(zip_path), "pack.zip")


# --- cmd_TargetEqualSource --------------------------------------------------------

class _Panel:
    def __init__(self, model, entry=None):
        self._model = model
        self._entry = entry

    def current_model(self):
        return self._model

    def current_view(self):
        return None


def _run_command(source_model, entry, enabled: bool):
    from atbcmder.ui.main_window_file_commands import FileCommandsMixin

    target = SimpleNamespace(current_path="/elsewhere", navigated=[], focus=[])
    target.navigate_to = target.navigated.append
    target.request_focus = target.focus.append
    source_model.entry_at = lambda row: None
    source_model.get_active_entry = lambda: entry
    window = SimpleNamespace(
        active_panel=_Panel(source_model),
        _opposite_panel=lambda: _Panel(target),
        _focused_entry=FileCommandsMixin._focused_entry,
    )
    cfg = Config()
    old = cfg.get("view", KEY, default=False)
    cfg.set("view", KEY, enabled)
    try:
        FileCommandsMixin.cmd_TargetEqualSource(window)
    finally:
        cfg.set("view", KEY, old)
    return target


def test_command_off_mirrors_current_path():
    target = _run_command(_model("/data"), _entry("sub", "/data/sub", True), enabled=False)
    assert target.navigated == ["/data"] and target.focus == []


def test_command_on_opens_focused_directory():
    target = _run_command(_model("/data"), _entry("sub", "/data/sub", True), enabled=True)
    assert target.navigated == ["/data/sub"]


def test_command_on_file_focuses_it_in_opposite_panel():
    target = _run_command(_model("/data"), _entry("a.txt", "/data/a.txt", False), enabled=True)
    assert target.navigated == ["/data"] and target.focus == ["a.txt"]


# --- Preferences page -------------------------------------------------------------

def test_fileview_page_load_save_retranslate(qapp):
    from atbcmder.ui.options.page_fileview import FileViewPage

    cfg = Config()
    old = cfg.get("view", KEY, default=False)
    try:
        cfg.set("view", KEY, False)
        page = FileViewPage()
        assert page._open_focused_check.isChecked() is False
        page.retranslate_ui()
        assert page._open_focused_check.text()
        assert ("Cmd+Left" in page._open_focused_hint.text()
                or "Ctrl+Left" in page._open_focused_hint.text())
        page._open_focused_check.setChecked(True)
        page.save_settings()
        assert cfg.get("view", KEY) is True
        assert FileViewPage()._open_focused_check.isChecked() is True
    finally:
        cfg.set("view", KEY, old)
