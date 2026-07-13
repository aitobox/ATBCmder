import os
from PySide6.QtCore import QCoreApplication
from atbcmder.core.fs_model import FileSystemModel

def test_parent_directory_entry_exists(qtbot):
    model = FileSystemModel()
    temp_dir = os.path.expanduser("~")
    model.navigate_to(temp_dir)
    
    # Wait for the model to finish loading asynchronously
    def check_loaded():
        assert len(model.entries) > 0
    qtbot.waitUntil(check_loaded, timeout=5000)
    
    # The first entry should be the parent directory ".." if it's not root
    first_entry = model.entries[0]
    assert first_entry.name == ".."
    assert first_entry.is_dir is True
    
    # Explicitly wait for the thread to finish to prevent QThread destroyed warning
    if model._loader:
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
    assert COLUMNS["path"] == (6, "Path")
    assert COL_IDX["path"] == 6
    assert NUM_COLS == 7
    assert "Path" in _col_names()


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
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == os.path.join("src", "core")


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
