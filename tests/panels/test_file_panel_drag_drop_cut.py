import pytest
from unittest.mock import Mock, patch
from PySide6.QtCore import Qt, QMimeData, QUrl, QPoint
from PySide6.QtGui import QPixmap, QPainter
from atbcmder.ui.file_panel import FileTableView, FilePanel, FilePanelTab
from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.core.config import Config
from atbcmder.core.clipboard_service import ClipboardService
from atbcmder.platform.stub_finder import StubFinder


def test_config_clipboard_service_singleton():
    cfg = Config()
    cs1 = cfg.clipboard_service
    cs2 = cfg.clipboard_service
    assert cs1 is cs2
    assert isinstance(cs1, ClipboardService)


def test_file_table_view_drop_requested_signal(qtbot):
    model = FileSystemModel()
    model._path = "/tmp/testdir"
    view = FileTableView(model)
    qtbot.addWidget(view)

    emitted_drop_req = []
    view.drop_requested.connect(lambda p, d, a: emitted_drop_req.append((p, d, a)))

    event = Mock()
    mime_data = QMimeData()
    mime_data.setUrls([QUrl.fromLocalFile("/tmp/file1.txt")])
    event.mimeData.return_value = mime_data
    event.modifiers.return_value = Qt.KeyboardModifier.NoModifier
    event.dropAction.return_value = Qt.DropAction.CopyAction
    event.position.return_value.toPoint.return_value = QPoint(0, 0)

    try:
        view.dropEvent(event)

        assert len(emitted_drop_req) == 1
        paths, dest, action = emitted_drop_req[0]
        assert paths == ["/tmp/file1.txt"]
        assert dest == "/tmp/testdir"
        assert action == Qt.DropAction.CopyAction
    finally:
        model.shutdown()


def test_file_panel_drop_requested_signal_bubble(qtbot):
    panel = FilePanel("/tmp/testdir")
    qtbot.addWidget(panel)

    emitted_panel_drop = []
    panel.drop_requested.connect(lambda p, d, a: emitted_panel_drop.append((p, d, a)))

    tab = panel.current_tab()
    view = tab.view

    try:
        view.drop_requested.emit(["/tmp/file1.txt"], "/tmp/testdir", Qt.DropAction.MoveAction)

        assert len(emitted_panel_drop) == 1
        assert emitted_panel_drop[0] == (["/tmp/file1.txt"], "/tmp/testdir", Qt.DropAction.MoveAction)
    finally:
        for tab in panel.tabs:
            tab.model.shutdown()


def test_spring_loaded_folder(qtbot):
    model = FileSystemModel()
    model._path = "/tmp"
    
    # Create fake directory entry
    entry_dir = FileEntry.virtual("folder1", is_dir=True, path="/tmp/folder1")
    model._entries = [entry_dir]

    view = FileTableView(model)
    qtbot.addWidget(view)

    navigate_calls = []
    model.navigate_to = lambda p: navigate_calls.append(p)

    event = Mock()
    mime_data = QMimeData()
    mime_data.setUrls([QUrl.fromLocalFile("/tmp/file1.txt")])
    event.mimeData.return_value = mime_data
    event.modifiers.return_value = Qt.KeyboardModifier.NoModifier
    event.position.return_value.toPoint.return_value = QPoint(0, 0)

    try:
        with patch.object(view, "indexAt", return_value=model.index(0, 0)):
            view.dragMoveEvent(event)
            assert view._spring_timer.isActive()
            # Trigger spring timer
            view._spring_timer.timeout.emit()
            assert navigate_calls == ["/tmp/folder1"]
    finally:
        model.shutdown()


def test_cut_file_delegate_opacity(qtbot):
    cfg = Config()
    cs = cfg.clipboard_service
    cs.cut(["/tmp/cut_file.txt"])

    model = FileSystemModel()
    entry = FileEntry.virtual("cut_file.txt", is_dir=False, path="/tmp/cut_file.txt")
    model._entries = [entry]
    view = FileTableView(model)
    qtbot.addWidget(view)

    delegate = view.itemDelegate()
    assert delegate is not None

    from PySide6.QtWidgets import QStyleOptionViewItem
    pix = QPixmap(100, 100)
    painter = QPainter(pix)
    option = QStyleOptionViewItem()
    index = model.index(0, 0)

    try:
        delegate.paint(painter, option, index)
        assert painter.opacity() == 1.0
    finally:
        painter.end()
        model.shutdown()

    # Clean up clipboard cut state
    cs.clear()
