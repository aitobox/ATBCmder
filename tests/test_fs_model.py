import os
from PySide6.QtCore import QCoreApplication
from atbcmder.core.fs_model import FileSystemModel
from atbcmder.utils.qt_utils import is_thread_running

def test_parent_directory_entry_exists(qtbot, tmp_path):
    model = FileSystemModel()
    
    # Create a sub-directory inside tmp_path so there's a valid parent
    sub_dir = tmp_path / "subdir"
    sub_dir.mkdir()
    
    model.navigate_to(str(sub_dir))
    
    # Wait for the model to finish loading asynchronously
    def check_loaded():
        assert len(model.entries) > 0
    qtbot.waitUntil(check_loaded, timeout=5000)
    
    # The first entry should be the parent directory ".." if it's not root
    first_entry = model.entries[0]
    assert first_entry.name == ".."
    assert first_entry.is_dir is True
    
    # Explicitly wait for the thread to finish to prevent QThread destroyed warning
    if is_thread_running(model._loader):
        model._loader.wait()


def test_flat_view_config_defaults():
    from atbcmder.core.config import Config, _DEFAULTS
    fv = _DEFAULTS["flat_view"]
    assert fv["soft_cap"] == 50000
    assert fv["batch_size"] == 400
    assert fv["exclude_dirs"] == []


def test_file_entry_rel_dir_with_root(tmp_path):
    from atbcmder.core.fs_model import FileEntry
    sub = tmp_path / "a" / "b"
    sub.mkdir(parents=True)
    f = sub / "d.txt"
    f.write_text("x")
    fe = FileEntry(filepath=str(f), root=str(tmp_path))
    assert fe.name == "d.txt"           # bare filename, not "a/b/d.txt"
    assert fe.rel_dir == os.path.join("a", "b")
    assert fe.ext == "txt"              # regression: ext no longer corrupted


def test_file_entry_rel_dir_default_empty():
    from atbcmder.core.fs_model import FileEntry
    fe = FileEntry.virtual("x.txt")
    assert fe.rel_dir == ""


def test_path_column_metadata():
    from atbcmder.core.fs_model import COLUMNS, COL_IDX, NUM_COLS, _col_names
    from atbcmder.core.i18n import tr
    assert COLUMNS["path"] == (6, "Path")
    assert COL_IDX["path"] == 6
    # NUM_COLS is 8: name(0) ext(1) size(2) modified(3) permissions(4) owner(5) path(6) color_tag(7)
    assert NUM_COLS == 8
    assert "Path" in _col_names() or tr("Path") in _col_names()


def test_cell_text_path_returns_rel_dir(tmp_path):
    from atbcmder.core.fs_model import FileSystemModel, FileEntry, COL_IDX
    from PySide6.QtCore import Qt
    sub = tmp_path / "src" / "core"
    sub.mkdir(parents=True)
    f = sub / "x.py"
    f.write_text("")
    fe = FileEntry(filepath=str(f), root=str(tmp_path))
    model = FileSystemModel()
    model._entries = [fe]
    idx = model.index(0, COL_IDX["path"])
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "src/core/x.py"


def _make_tree(tmp_path, n_files=1200):
    sub = tmp_path / "deep" / "nest"
    sub.mkdir(parents=True)
    for i in range(n_files):
        (sub / f"f{i:04d}.txt").write_text("")
    # node_modules must be excluded by default excludes
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "excluded.js").write_text("")


def test_flat_loader_excludes_node_modules(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    _make_tree(tmp_path)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True)
    received = []
    loader.loaded.connect(lambda entries, p: received.extend(entries))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=10000)
    paths = {e.path for e in received}
    assert not any("node_modules" in p for p in paths)
    loader.wait()


def test_flat_loader_emits_batch(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    from atbcmder.core.config import _DEFAULTS
    _make_tree(tmp_path)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True,
                             batch_size=_DEFAULTS["flat_view"]["batch_size"])
    batches = []
    loader.batch.connect(lambda entries, p: batches.append(len(entries)))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=15000)
    assert len(batches) >= 1
    loader.wait()


def test_flat_loader_progress_emits(qtbot, tmp_path):
    from atbcmder.core.fs_model import DirectoryLoader
    _make_tree(tmp_path, n_files=10)
    loader = DirectoryLoader(str(tmp_path), show_hidden=True, flat_view=True)
    progs = []
    loader.progress.connect(lambda d, f, cur: progs.append((d, f)))
    loader.start()
    qtbot.waitUntil(lambda: not loader.isRunning(), timeout=10000)
    assert len(progs) >= 1
    loader.wait()


def test_flat_model_streams_batches(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.core.config import _DEFAULTS
    _make_tree(tmp_path, n_files=max(_DEFAULTS["flat_view"]["batch_size"] * 3, 1500))
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)
    model.set_flat_view(True)
    # Wait until loader finished AND _on_loaded has replaced entries
    # (old non-flat entries include a node_modules dir entry that only
    # disappears once the authoritative flat entries land).
    qtbot.waitUntil(
        lambda: not is_thread_running(model._loader)
        and not any("node_modules" in os.path.relpath(e.path, str(tmp_path))
                    for e in model.entries),
        timeout=15000,
    )
    rels = [os.path.relpath(e.path, str(tmp_path)) for e in model.entries]
    assert any("deep" in r for r in rels)
    assert not any("node_modules" in r for r in rels)
    model.shutdown()


def test_flat_model_soft_cap(qtbot, tmp_path, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    _make_tree(tmp_path, n_files=60)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)
    model.set_flat_view(True)
    # Override the soft cap AFTER _load_directory has read config (which
    # may have soft_cap=50000 from the on-disk config file) but before
    # the loader's batch/loaded signals are processed.
    model._flat_soft_cap = 50
    qtbot.waitUntil(lambda: not is_thread_running(model._loader) or model._flat_capped, timeout=8000)
    # Ensure _on_loaded has processed so entries reflect the cap.
    qtbot.waitUntil(lambda: not is_thread_running(model._loader), timeout=8000)
    qtbot.wait(200)
    # cap means at most 50 entries streamed before we stop appending
    assert len(model.entries) <= 50
    model.shutdown()


def test_flat_view_entries_have_absolute_path(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    _make_tree(tmp_path, n_files=20)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: not model.is_loading, timeout=10000)
    model.set_flat_view(True)
    qtbot.waitUntil(lambda: not model.is_loading, timeout=10000)
    for e in model.entries:
        assert os.path.isabs(e.path)
        assert e.path.startswith(str(tmp_path))
    model.shutdown()
    model.select_all()
    for e in model.selected_entries():
        assert os.path.isabs(e.path)
    model.shutdown()


def test_set_flat_view_sets_is_navigation_after_watcher_refresh(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    _make_tree(tmp_path, n_files=10)
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)
    # Simulate a watcher refresh setting _is_navigation = False
    model._is_navigation = False
    model.set_flat_view(True)
    model.shutdown()


def test_select_all_excludes_parent_dir_entry(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    sub_dir = tmp_path / "subdir"
    sub_dir.mkdir()
    (sub_dir / "file1.txt").write_text("hello")
    (sub_dir / "file2.txt").write_text("world")

    model = FileSystemModel()
    model.navigate_to(str(sub_dir))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

    # First entry should be ".."
    assert model.entries[0].name == ".."

    # Test select_all
    model.select_all()
    selected_names = [e.name for e in model.selected_entries()]
    assert ".." not in selected_names
    assert "file1.txt" in selected_names
    assert "file2.txt" in selected_names

    # Test toggle_selection on ".."
    model.toggle_selection(0)
    assert 0 not in model._selected

    # Test invert_selection
    model.deselect_all()
    model.invert_selection()
    selected_names = [e.name for e in model.selected_entries()]
    assert ".." not in selected_names
    assert "file1.txt" in selected_names
    assert "file2.txt" in selected_names

    model.shutdown()


def test_is_dir_checker_valid_and_invalid(qtbot, tmp_path):
    from atbcmder.core.fs_model import IsDirChecker

    sub_dir = tmp_path / "valid_dir"
    sub_dir.mkdir()
    non_existent = tmp_path / "no_such_dir"

    results = []

    checker1 = IsDirChecker(str(sub_dir))
    checker1.result_ready.connect(lambda p, is_d: results.append((p, is_d)))
    checker1.start()
    qtbot.waitUntil(lambda: len(results) == 1, timeout=5000)
    assert results[0] == (str(sub_dir), True)
    checker1.wait()

    results.clear()
    checker2 = IsDirChecker(str(non_existent))
    checker2.result_ready.connect(lambda p, is_d: results.append((p, is_d)))
    checker2.start()
    qtbot.waitUntil(lambda: len(results) == 1, timeout=5000)
    assert results[0] == (str(non_existent), False)
    checker2.wait()


def test_navigate_to_invalid_directory_emits_load_error(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel

    model = FileSystemModel()
    errors = []
    model.load_error.connect(lambda msg: errors.append(msg))

    invalid_path = str(tmp_path / "invalid_path_12345")
    model.navigate_to(invalid_path)

    qtbot.waitUntil(lambda: len(errors) > 0, timeout=5000)
    assert invalid_path in errors[0]
    model.shutdown()


def test_is_path_excluded_normalization(monkeypatch, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.core.config import Config

    model = FileSystemModel()

    def mock_get(self, *keys, default=None):
        if keys == ("auto_refresh", "watch_exclude_dirs"):
            return True
        if keys == ("auto_refresh", "exclude_dirs_list"):
            return "/Volumes/NASPool/\n/tmp/excluded"
        return default

    monkeypatch.setattr(Config, "get", mock_get)

    assert model._is_path_excluded("/Volumes/NASPool") is True
    assert model._is_path_excluded("/Volumes/NASPool/soft") is True
    assert model._is_path_excluded("/Volumes/NASPool/soft/nested") is True
    assert model._is_path_excluded("/Volumes/Other") is False
    model.shutdown()


def test_file_op_in_progress_suppresses_auto_refresh(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel

    sub_dir = tmp_path / "op_dir"
    sub_dir.mkdir()
    (sub_dir / "f1.txt").write_text("hello")

    model = FileSystemModel()
    model.navigate_to(str(sub_dir))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

    # Enable file operation in progress mode
    model.set_file_op_in_progress(True)
    assert model._file_op_in_progress is True
    assert not model._attr_poll_timer.isActive()
    assert len(model._watcher.directories()) == 0

    # Simulate watcher directoryChanged event during file operation
    refresh_called = []
    model._refresh_timer.timeout.connect(lambda: refresh_called.append(True))
    model._on_dir_changed(str(sub_dir))

    qtbot.wait(500)
    assert len(refresh_called) == 0

    model.set_file_op_in_progress(False)
    assert model._file_op_in_progress is False
    model.shutdown()


def test_toggle_range_selection(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel

    sub_dir = tmp_path / "subdir"
    sub_dir.mkdir()
    for i in range(5):
        (sub_dir / f"file{i}.txt").write_text("hello")

    model = FileSystemModel()
    model.navigate_to(str(sub_dir))
    qtbot.waitUntil(lambda: len(model.entries) > 0, timeout=5000)

    # First entry should be ".."
    assert model.entries[0].name == ".."

    # Test valid range (1 to 3 inclusive)
    model.toggle_range_selection(1, 3)
    assert 1 in model._selected
    assert 2 in model._selected
    assert 3 in model._selected
    assert 0 not in model._selected
    assert 4 not in model._selected

    # Test ".." skipped
    model.deselect_all()
    model.toggle_range_selection(0, 2)
    assert 0 not in model._selected
    assert 1 in model._selected
    assert 2 in model._selected

    # Test reverse order range and clamping
    model.deselect_all()
    model.toggle_range_selection(4, 1)
    assert 1 in model._selected
    assert 2 in model._selected
    assert 3 in model._selected
    assert 4 in model._selected

    # Test out of bounds clamping
    model.deselect_all()
    model.toggle_range_selection(-5, 100)
    assert 0 not in model._selected
    for i in range(1, 6):
        assert i in model._selected

    # Test re-toggling deselects
    model.toggle_range_selection(1, 3)
    assert 1 not in model._selected
    assert 2 not in model._selected
    assert 3 not in model._selected
    assert 4 in model._selected
    assert 5 in model._selected

    model.shutdown()


def test_set_search_results(tmp_path):
    f1 = tmp_path / "file1.txt"
    f2 = tmp_path / "file2.py"
    f1.write_text("hello")
    f2.write_text("world")

    model = FileSystemModel()
    model.set_search_results([str(f1), str(f2)], search_name="My Search")
    assert model.current_path == "search://My Search"
    assert model.rowCount() == 2
    assert model.entry_at(0).name == "file1.txt"
    assert model.entry_at(0).path == str(f1)
    assert model.entry_at(1).name == "file2.py"
    assert model.entry_at(1).path == str(f2)
    idx_path = model.index(0, 6)
    assert model.data(idx_path) == str(f1)
    model.shutdown()


def test_delete_or_refresh_preserves_cursor(qtbot, tmp_path):
    """Verify that deleting a focused file and refreshing retains cursor position rather than resetting to 0."""
    sub = tmp_path / "test_dir"
    sub.mkdir()
    for i in range(10):
        (sub / f"item_{i:02d}.txt").write_text(f"content {i}")

    model = FileSystemModel()
    model.navigate_to(str(sub))
    qtbot.waitUntil(lambda: len(model.entries) >= 11, timeout=5000)

    # Focus on item_05 (index 6, since index 0 is "..")
    focus_idx = 6
    assert model.entries[focus_idx].name == "item_05.txt"
    model._active_row = focus_idx

    restored_rows = []
    model.cursor_restored.connect(lambda r: restored_rows.append(r))

    # Delete item_05.txt from disk
    (sub / "item_05.txt").unlink()

    # Trigger refresh
    model.refresh()
    qtbot.waitUntil(lambda: len(model.entries) == 10, timeout=5000)

    # Focus should NOT reset to 0! It should stay at 6 (now item_06.txt)
    assert model._active_row == 6
    assert model.entries[model._active_row].name == "item_06.txt"
    assert restored_rows and restored_rows[-1] == 6

    # Now test deleting the last item: item_09 (currently at index 9)
    model._active_row = 9
    assert model.entries[9].name == "item_09.txt"
    (sub / "item_09.txt").unlink()

    restored_rows.clear()
    model.refresh()
    qtbot.waitUntil(lambda: len(model.entries) == 9, timeout=5000)

    # Focus should clamp to index 8 (now item_08.txt), NOT reset to 0!
    assert model._active_row == 8
    assert model.entries[model._active_row].name == "item_08.txt"
    assert restored_rows and restored_rows[-1] == 8

    model.shutdown()

