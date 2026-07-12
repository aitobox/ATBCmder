from unittest.mock import Mock
from PySide6.QtCore import Qt, QMimeData, QUrl
from atbcmder.ui.file_panel import FileTableView, FilePanel
from atbcmder.core.fs_model import FileSystemModel

def test_drag_drop_enabled(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    
    try:
        assert view.dragEnabled() is True
        assert view.acceptDrops() is True
    finally:
        if model._loader:
            model._loader.wait()

def test_drag_enter_move_accepts_uri_list(qtbot):
    model = FileSystemModel()
    view = FileTableView(model)
    qtbot.addWidget(view)
    
    try:
        # Mock event and mime data
        event = Mock()
        mime_data = Mock()
        mime_data.hasFormat.return_value = True
        event.mimeData.return_value = mime_data
        
        # Test dragEnterEvent
        view.dragEnterEvent(event)
        event.acceptProposedAction.assert_called_once()
        
        # Test dragMoveEvent
        event.reset_mock()
        view.dragMoveEvent(event)
        event.acceptProposedAction.assert_called_once()
    finally:
        if model._loader:
            model._loader.wait()

def test_drop_event_emits_signal(qtbot):
    model = FileSystemModel()
    model._path = "/tmp"
    view = FileTableView(model)
    qtbot.addWidget(view)
    
    try:
        emitted = []
        view.files_dropped.connect(lambda p, d, m: emitted.append((p, d, m)))
        
        event = Mock()
        mime_data = QMimeData()
        mime_data.setUrls([QUrl.fromLocalFile("/tmp/file1.txt"), QUrl.fromLocalFile("/tmp/file2.txt")])
        event.mimeData.return_value = mime_data
        event.modifiers.return_value = Qt.KeyboardModifier.NoModifier
        
        view.dropEvent(event)
        
        assert len(emitted) == 1
        paths, dest, move = emitted[0]
        assert paths == ["/tmp/file1.txt", "/tmp/file2.txt"]
        assert dest == "/tmp"
        assert move is False
        event.acceptProposedAction.assert_called_once()
    finally:
        if model._loader:
            model._loader.wait()

def test_drop_event_with_modifiers(qtbot):
    model = FileSystemModel()
    model._path = "/tmp"
    view = FileTableView(model)
    qtbot.addWidget(view)
    
    try:
        # Test Shift Modifier
        emitted = []
        view.files_dropped.connect(lambda p, d, m: emitted.append((p, d, m)))
        
        event_shift = Mock()
        mime_data_shift = QMimeData()
        mime_data_shift.setUrls([QUrl.fromLocalFile("/tmp/file1.txt")])
        event_shift.mimeData.return_value = mime_data_shift
        event_shift.modifiers.return_value = Qt.KeyboardModifier.ShiftModifier
        
        view.dropEvent(event_shift)
        assert len(emitted) == 1
        assert emitted[0][2] is True
        
        # Test Control Modifier
        emitted.clear()
        event_ctrl = Mock()
        mime_data_ctrl = QMimeData()
        mime_data_ctrl.setUrls([QUrl.fromLocalFile("/tmp/file1.txt")])
        event_ctrl.mimeData.return_value = mime_data_ctrl
        event_ctrl.modifiers.return_value = Qt.KeyboardModifier.ControlModifier
        
        view.dropEvent(event_ctrl)
        assert len(emitted) == 1
        assert emitted[0][2] is True
    finally:
        if model._loader:
            model._loader.wait()

def test_signal_bubble_up(qtbot):
    panel = FilePanel("/tmp")
    qtbot.addWidget(panel)
    
    try:
        tab = panel.current_tab()
        view = tab.view
        
        emitted = []
        panel.files_dropped.connect(lambda p, d, m: emitted.append((p, d, m)))
        
        view.files_dropped.emit(["/tmp/test.txt"], "/dest", True)
        
        assert len(emitted) == 1
        assert emitted[0] == (["/tmp/test.txt"], "/dest", True)
    finally:
        for tab in panel.tabs:
            if tab.model._loader:
                tab.model._loader.wait()
