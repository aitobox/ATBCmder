import os
import shutil
import tempfile
import zipfile
from unittest.mock import MagicMock
import pytest
from PySide6.QtCore import Qt, QUrl, QAbstractTableModel, QModelIndex
from PySide6.QtWidgets import QApplication, QTableView, QMessageBox

from atbcmder.core.fs_model import FileEntry
from atbcmder.ui.drag_helper import DragPayloadHelper


def test_create_mime_data(qapp, tmp_path):
    file1 = tmp_path / "test1.txt"
    file1.write_text("hello world text content")
    file2 = tmp_path / "test2.png"
    file2.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

    paths = [str(file1), str(file2)]
    mime = DragPayloadHelper.create_mime_data(paths)

    assert mime.hasUrls()
    urls = mime.urls()
    assert len(urls) == 2
    assert urls[0].toLocalFile() == str(file1)
    assert urls[1].toLocalFile() == str(file2)


def test_resolve_local_paths_with_local_files(qapp, tmp_path):
    file1 = tmp_path / "local1.txt"
    file1.write_text("abc")
    e1 = FileEntry(filepath=str(file1))

    paths = DragPayloadHelper.resolve_local_paths([e1])
    assert paths == [str(file1)]


def test_resolve_local_paths_with_small_vfs_archive(qapp, tmp_path):
    # Create a test zip file
    zip_path = tmp_path / "sample.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("inner_doc.txt", "inside zip content")

    vfs_path = f"vfs://{zip_path}/inner_doc.txt"
    entry = FileEntry.virtual(
        name="inner_doc.txt",
        is_dir=False,
        size=18,
        mtime=0.0,
        path=vfs_path,
    )

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    assert os.path.exists(paths[0])
    with open(paths[0], "r", encoding="utf-8") as f:
        assert f.read() == "inside zip content"


def test_resolve_local_paths_with_nested_vfs_archive(qapp, tmp_path):
    # Create a test zip file with nested folder structure
    zip_path = tmp_path / "nested_sample.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("sub/inner.txt", "nested inside zip content")

    vfs_path = f"vfs://{zip_path}/sub/inner.txt"
    entry = FileEntry.virtual(
        name="inner.txt",
        is_dir=False,
        size=25,
        mtime=0.0,
        path=vfs_path,
    )

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    assert os.path.exists(paths[0])
    assert os.path.normpath(paths[0]).endswith(os.path.normpath("sub/inner.txt")) or paths[0].endswith("inner.txt")
    with open(paths[0], "r", encoding="utf-8") as f:
        assert f.read() == "nested inside zip content"


def test_resolve_local_paths_large_vfs_confirmation_cancel(qapp, tmp_path, monkeypatch):
    # Create large entry
    zip_path = tmp_path / "large.zip"
    vfs_path = f"vfs://{zip_path}/large.bin"
    entry = FileEntry.virtual(
        name="large.bin",
        is_dir=False,
        size=120 * 1024 * 1024,  # 120MB
        mtime=0.0,
        path=vfs_path,
    )

    # Mock QMessageBox.question to return No/Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No)

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert paths == []


def test_resolve_local_paths_large_vfs_confirmation_accept(qapp, tmp_path, monkeypatch):
    # Create zip with real content
    zip_path = tmp_path / "large.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("large.bin", "large content payload")

    vfs_path = f"vfs://{zip_path}/large.bin"
    entry = FileEntry.virtual(
        name="large.bin",
        is_dir=False,
        size=120 * 1024 * 1024,  # Simulated 120MB
        mtime=0.0,
        path=vfs_path,
    )

    # Mock QMessageBox.question to return Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    assert os.path.exists(paths[0])
    with open(paths[0], "r", encoding="utf-8") as f:
        assert f.read() == "large content payload"


def test_drag_pixmap_creation(qapp, tmp_path):
    file1 = tmp_path / "test.txt"
    file1.write_text("hi")
    view = QTableView()

    pixmap, hot_spot = DragPayloadHelper.create_drag_pixmap([str(file1)], view)
    assert not pixmap.isNull()
    # Logical size is 128x128
    dpr = pixmap.devicePixelRatio() if hasattr(pixmap, "devicePixelRatio") and pixmap.devicePixelRatio() > 0 else 1.0
    assert (pixmap.width() / dpr) <= 128
    assert (pixmap.height() / dpr) <= 128
    assert hot_spot.x() == 64 and hot_spot.y() == 64

    # Multi-file badge (2 files)
    pixmap_multi, hot_spot_multi = DragPayloadHelper.create_drag_pixmap([str(file1), str(tmp_path)], view)
    assert not pixmap_multi.isNull()
    assert hot_spot_multi.x() == 64 and hot_spot_multi.y() == 72

    # Multi-file badge (105 files - 99+ test)
    dummy_paths = [str(file1)] * 105
    pixmap_many, _ = DragPayloadHelper.create_drag_pixmap(dummy_paths, view)
    assert not pixmap_many.isNull()


def test_cache_cleanup(qapp):
    cache_root = DragPayloadHelper.get_cache_root()
    os.makedirs(cache_root, exist_ok=True)
    test_sub = os.path.join(cache_root, "test_session")
    os.makedirs(test_sub, exist_ok=True)
    with open(os.path.join(test_sub, "temp.txt"), "w") as f:
        f.write("test")

    assert os.path.exists(cache_root)
    DragPayloadHelper.cleanup_cache()
    assert not os.path.exists(cache_root) or len(os.listdir(cache_root)) == 0


def test_resolve_drag_entries(qapp, tmp_path):
    class DummyModel(QAbstractTableModel):
        def __init__(self, entries, current=None):
            super().__init__()
            self._entries = entries
            self._current = current

        def rowCount(self, parent=QModelIndex()):
            return len(self._entries) or (1 if self._current else 0)

        def columnCount(self, parent=QModelIndex()):
            return 1

        def data(self, index, role=Qt.ItemDataRole.DisplayRole):
            return None

        def selected_entries(self):
            return self._entries

        def entry_at(self, row):
            return self._current

    view = QTableView()
    # No model
    assert DragPayloadHelper.resolve_drag_entries(view) == []

    # Model with selected entries including ".."
    e_parent = FileEntry.virtual(name="..", is_dir=True, size=0, mtime=0.0, path="/parent")
    e1 = FileEntry.virtual(name="file1.txt", is_dir=False, size=10, mtime=0.0, path="/file1.txt")
    model = DummyModel(entries=[e_parent, e1])
    view.setModel(model)
    entries = DragPayloadHelper.resolve_drag_entries(view)
    assert entries == [e1]

    # Model without selected entries fallback to current
    model_empty_sel = DummyModel(entries=[], current=e1)
    view.setModel(model_empty_sel)
    view.setCurrentIndex(model_empty_sel.index(0, 0))
    assert DragPayloadHelper.resolve_drag_entries(view) == [e1]


def test_start_drag_empty(qapp):
    view = QTableView()
    res = DragPayloadHelper.start_drag(view)
    assert res == Qt.DropAction.IgnoreAction


def test_fs_model_flags_drag_enabled(qapp, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel
    model = FileSystemModel()
    e_parent = FileEntry.virtual(name="..", is_dir=True, size=0, mtime=0.0, path=str(tmp_path))
    e_file = FileEntry(filepath=str(tmp_path / "file1.txt"))
    model._entries = [e_parent, e_file]

    # Check flags for items
    idx_invalid = model.index(-1, -1)
    flags_invalid = model.flags(idx_invalid)
    assert not (flags_invalid & Qt.ItemFlag.ItemIsDragEnabled)

    idx_parent = model.index(0, 0)
    flags_parent = model.flags(idx_parent)
    assert not (flags_parent & Qt.ItemFlag.ItemIsDragEnabled)

    idx_file = model.index(1, 0)
    flags_file = model.flags(idx_file)
    assert bool(flags_file & Qt.ItemFlag.ItemIsDragEnabled)



def test_vfs_model_flags_drag_enabled(qapp):
    from atbcmder.core.vfs_table_model import VfsTableModel
    model = VfsTableModel()
    e_parent = FileEntry.virtual(name="..", is_dir=True, size=0, mtime=0.0, path="vfs://root/..")
    e_file = FileEntry.virtual(name="file.txt", is_dir=False, size=100, mtime=0.0, path="vfs://root/file.txt")
    model._entries = [e_parent, e_file]

    # Test invalid index
    invalid_flags = model.flags(QModelIndex())
    assert not (invalid_flags & Qt.ItemFlag.ItemIsDragEnabled)

    # Test ".." entry
    idx_parent = model.index(0, 0)
    flags_parent = model.flags(idx_parent)
    assert not (flags_parent & Qt.ItemFlag.ItemIsDragEnabled)

    # Test regular file entry
    idx_file = model.index(1, 0)
    flags_file = model.flags(idx_file)
    assert bool(flags_file & Qt.ItemFlag.ItemIsDragEnabled)


def test_file_table_view_start_drag_delegates(qapp, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_panel import FileTableView

    model = FileSystemModel()
    view = FileTableView(model)

    mock_start_drag = MagicMock()
    monkeypatch.setattr(DragPayloadHelper, "start_drag", mock_start_drag)

    view.startDrag(Qt.DropAction.CopyAction)
    mock_start_drag.assert_called_once_with(view, Qt.DropAction.CopyAction)


def test_thumbnail_view_start_drag_delegates(qapp, monkeypatch):
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    model = FileSystemModel()
    view = ThumbnailView(model)

    mock_start_drag = MagicMock()
    monkeypatch.setattr(DragPayloadHelper, "start_drag", mock_start_drag)

    view.startDrag(Qt.DropAction.CopyAction)
    mock_start_drag.assert_called_once_with(view, Qt.DropAction.CopyAction)


def test_resolve_local_paths_with_archive_folder(qapp, tmp_path):
    zip_path = tmp_path / "folder_sample.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("my_folder/file_a.txt", "content A")
        zf.writestr("my_folder/sub/file_b.txt", "content B")

    vfs_folder = f"vfs://{zip_path}/my_folder"
    entry = FileEntry.virtual(
        name="my_folder",
        is_dir=True,
        size=0,
        mtime=0.0,
        path=vfs_folder,
    )

    paths = DragPayloadHelper.resolve_local_paths([entry])
    assert len(paths) == 1
    extracted_folder = paths[0]
    assert os.path.isdir(extracted_folder)
    assert os.path.exists(os.path.join(extracted_folder, "file_a.txt"))
    assert os.path.exists(os.path.join(extracted_folder, "sub", "file_b.txt"))


def test_cleanup_stale_caches(qtbot):
    tmp_dir = tempfile.gettempdir()
    stale_dir = os.path.join(tmp_dir, "atbcmder_drag_cache_99999999")
    os.makedirs(stale_dir, exist_ok=True)
    with open(os.path.join(stale_dir, "old.txt"), "w") as f:
        f.write("old")

    DragPayloadHelper.cleanup_stale_caches()
    # Stale caches are purged on a background thread, off the startup path.
    qtbot.waitUntil(lambda: not os.path.exists(stale_dir), timeout=5000)


def test_stale_cache_cleanup_does_not_block_the_caller(qtbot, monkeypatch):
    import threading

    from atbcmder.ui import drag_helper

    stale_dir = os.path.join(tempfile.gettempdir(), "atbcmder_drag_cache_99999998")
    os.makedirs(stale_dir, exist_ok=True)
    release = threading.Event()
    real_rmtree = drag_helper.shutil.rmtree

    def slow_rmtree(path, *args, **kwargs):
        if path == stale_dir:
            release.wait(5)
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(drag_helper.shutil, "rmtree", slow_rmtree)
    DragPayloadHelper.cleanup_stale_caches()  # returns while the delete is still blocked
    assert os.path.exists(stale_dir)
    release.set()
    qtbot.waitUntil(lambda: not os.path.exists(stale_dir), timeout=5000)


def test_file_table_view_mouse_move_triggers_drag(qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.file_panel import FileTableView

    test_dir = tmp_path / "drag_test"
    test_dir.mkdir()
    (test_dir / "file1.txt").write_text("test")

    model = FileSystemModel()
    model.navigate_to(str(test_dir), push_history=False)
    qtbot.waitUntil(lambda: model.rowCount() > 0, timeout=5000)

    view = FileTableView(model)
    view.resize(400, 300)
    view.show()
    qtbot.waitExposed(view)

    mock_start_drag = MagicMock()
    monkeypatch.setattr(view, "startDrag", mock_start_drag)

    rect = view.visualRect(model.index(0, 0))
    press_pos = QPointF(rect.center())
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        press_pos,
        press_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mousePressEvent(press_event)

    # Simulate mouse move beyond drag threshold
    move_pos = press_pos + QPointF(50, 50)
    move_event = QMouseEvent(
        QEvent.Type.MouseMove,
        move_pos,
        move_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(move_event)

    mock_start_drag.assert_called_once()
    model.shutdown()


def test_thumbnail_view_mouse_move_triggers_drag(qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from atbcmder.core.fs_model import FileSystemModel
    from atbcmder.ui.thumbnail_view import ThumbnailView

    test_dir = tmp_path / "thumb_drag_test"
    test_dir.mkdir()
    (test_dir / "file1.txt").write_text("test")

    model = FileSystemModel()
    model.navigate_to(str(test_dir), push_history=False)
    qtbot.waitUntil(lambda: model.rowCount() > 0, timeout=5000)

    view = ThumbnailView(model)
    view.resize(400, 300)
    view.show()
    qtbot.waitExposed(view)

    mock_start_drag = MagicMock()
    monkeypatch.setattr(view, "startDrag", mock_start_drag)

    rect = view.visualRect(model.index(0, 0))
    press_pos = QPointF(rect.center())
    press_event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        press_pos,
        press_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mousePressEvent(press_event)

    # Simulate mouse move beyond drag threshold
    move_pos = press_pos + QPointF(50, 50)
    move_event = QMouseEvent(
        QEvent.Type.MouseMove,
        move_pos,
        move_pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    view.mouseMoveEvent(move_event)

    mock_start_drag.assert_called_once()
    model.shutdown()




