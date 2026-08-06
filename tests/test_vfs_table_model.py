"""
Unit tests for DirectoryFetchWorker and VfsTableModel using PySide6 and MemoryFileSystem.
"""

import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from fsspec.implementations.memory import MemoryFileSystem

from atbcmder.core.vfs_table_model import DirectoryFetchWorker, VfsTableModel


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_directory_fetch_worker(qapp):
    MemoryFileSystem.store.clear()
    MemoryFileSystem.clear_instance_cache()
    fs = MemoryFileSystem()
    fs.mkdir("test_dir1")
    fs.pipe("test_dir1/file1.txt", b"content 1")
    fs.pipe("test_dir1/file2.txt", b"content 2")

    worker = DirectoryFetchWorker(fs, "test_dir1", fetch_id=42)

    started_ids = []
    finished_results = []
    failed_results = []

    worker.fetch_started.connect(lambda fid: started_ids.append(fid))
    worker.fetch_finished.connect(lambda fid, path, entries: finished_results.append((fid, path, entries)))
    worker.fetch_failed.connect(lambda fid, err: failed_results.append((fid, err)))

    worker.start()
    success = worker.wait(5000)
    assert success
    qapp.processEvents()

    assert len(finished_results) == 1
    fetch_id, path, entries = finished_results[0]
    assert fetch_id == 42
    assert path == "test_dir1"
    assert len(entries) == 2
    assert entries[0].name in ("file1.txt", "file2.txt")


def test_directory_fetch_worker_failure(qapp):
    MemoryFileSystem.store.clear()
    MemoryFileSystem.clear_instance_cache()
    class FailingFS(MemoryFileSystem):
        def ls(self, path, detail=True, **kwargs):
            raise RuntimeError("Connection lost")

    fs = FailingFS()
    worker = DirectoryFetchWorker(fs, "invalid_path", fetch_id=100)

    failed_results = []
    worker.fetch_failed.connect(lambda fid, err: failed_results.append((fid, err)))

    worker.start()
    worker.wait(5000)
    qapp.processEvents()

    assert len(failed_results) == 1
    assert failed_results[0][0] == 100
    assert "Connection lost" in failed_results[0][1]


def test_vfs_table_model_navigate_and_refresh(qapp):
    MemoryFileSystem.store.clear()
    MemoryFileSystem.clear_instance_cache()
    fs = MemoryFileSystem()
    fs.mkdir("test_nav_dir")
    fs.mkdir("test_nav_dir/folder1")
    fs.pipe("test_nav_dir/file1.txt", b"hello world")

    model = VfsTableModel(fs)

    loading_states = []
    model.loading_changed.connect(lambda is_loading: loading_states.append(is_loading))

    model_errors = []
    model.model_error.connect(lambda err: model_errors.append(err))

    # Test navigate_to()
    model.navigate_to("test_nav_dir")
    if model._worker:
        model._worker.wait(5000)
        qapp.processEvents()

    assert model.rowCount() == 2
    assert model.columnCount() >= 4

    file_names = [model.data(model.index(r, 0)) for r in range(model.rowCount())]
    assert "folder1" in file_names
    assert "file1.txt" in file_names

    assert len(loading_states) >= 2
    assert loading_states[0] is True   # Loading started
    assert loading_states[-1] is False  # Loading finished

    # Test data() for various columns and roles
    idx_file = None
    for r in range(model.rowCount()):
        if model.data(model.index(r, 0)) == "file1.txt":
            idx_file = model.index(r, 0)
            break
    assert idx_file is not None
    assert model.data(idx_file, Qt.ItemDataRole.DisplayRole) == "file1.txt"

    # Test refresh()
    fs.pipe("test_nav_dir/file2.txt", b"another file")
    model.refresh()
    if model._worker:
        model._worker.wait(5000)
        qapp.processEvents()

    assert model.rowCount() == 3
    file_names_after_refresh = [model.data(model.index(r, 0)) for r in range(model.rowCount())]
    assert "file2.txt" in file_names_after_refresh
    assert len(model_errors) == 0
